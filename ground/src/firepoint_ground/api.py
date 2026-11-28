from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from . import __version__, audit, bus, feeds, heartbeat, service
from .auth import DeviceAuth, OperatorAuth, Principal, bearer
from .auth_routes import NO_STORE, build_auth_router
from .db import create_pool
from .entra import EntraClient
from .mock_entra import MockEntraClient
from .schemas import BatchReply, EvidenceBatch, Heartbeat, HeartbeatReply, ImportReply, ReviewIn, ReviewOut, ScreenImport
from .sessions import WRITER, CookieNames, PgSessionStore, SessionStore
from .settings import Settings, get_settings
from .storage import ObjectStore

log = logging.getLogger(__name__)

HTTP_REQS = Counter("fp_http_requests_total", "HTTP requests", ["method", "route", "code"])
HTTP_LAT = Histogram("fp_http_request_seconds", "HTTP latency", ["method", "route"], buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))
SSE_CLIENTS = Gauge("fp_sse_clients", "Connected SSE clients")
SSE_DROPPED = Counter("fp_sse_dropped_clients_total", "SSE clients dropped for being too slow")

STATIC_DIR = Path(__file__).resolve().parent / "static"
SESSION_PURGE_INTERVAL_S = 600.0


class SinglePageApp(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as e:
            client_route = e.status_code == 404 and not path.startswith("api/") and "." not in path.rsplit("/", 1)[-1]
            if not client_route:
                raise
            return await super().get_response("index.html", scope)


async def purge_expired_sessions(store: SessionStore, idle_ttl_s: int) -> None:
    while True:
        try:
            removed = await store.purge_expired(idle_ttl_s)
            if removed:
                log.info("expired auth rows purged", extra={"rows": removed})
        except Exception:
            log.exception("auth purge failed")
        await asyncio.sleep(SESSION_PURGE_INTERVAL_S)


class Broadcaster:
    def __init__(self, maxsize: int = 256):
        self._clients: set[asyncio.Queue] = set()
        self._maxsize = maxsize

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(self._maxsize)
        self._clients.add(q)
        SSE_CLIENTS.set(len(self._clients))
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._clients.discard(q)
        SSE_CLIENTS.set(len(self._clients))

    def publish(self, event: str, data: str) -> None:
        for q in list(self._clients):
            try:
                q.put_nowait((event, data))
            except asyncio.QueueFull:
                SSE_DROPPED.inc()
                self.unsubscribe(q)
                with contextlib.suppress(asyncio.QueueFull):
                    q.put_nowait(("__close__", ""))


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    s: Settings = app.state.settings
    app.state.pool = await create_pool(s.database_url, s.db_pool_min, s.db_pool_max)
    app.state.store = ObjectStore(s)
    app.state.nc, app.state.js = await bus.connect(s.nats_url, "firepoint-api")
    await bus.ensure_stream(app.state.js, s.nats_stream, s.nats_max_age_s)
    app.state.broadcaster = Broadcaster()
    async with app.state.pool.acquire() as conn:
        await audit.head(conn)

    async def on_msg(msg) -> None:
        app.state.broadcaster.publish(msg.subject.removeprefix("firepoint."), msg.data.decode())

    sub = await app.state.nc.subscribe(f"{bus.SUBJECT_ROOT}.>", cb=on_msg)
    relay = bus.OutboxRelay(app.state.pool, app.state.js, s.database_url)
    relay_task = asyncio.create_task(relay.run(), name="outbox-relay")
    purge_task: asyncio.Task | None = None
    if app.state.entra is not None:
        app.state.session_store = PgSessionStore(app.state.pool)
        app.state.operator_auth.sessions = app.state.session_store
        purge_task = asyncio.create_task(purge_expired_sessions(app.state.session_store, s.session_idle_ttl_s), name="auth-purge")
    if s.entra_mock:
        log.warning("mock sign-in is on: every visitor becomes Demo Operator", extra={"event": "auth.mock"})
    log.info("api ready", extra={"version": __version__, "entra": app.state.entra is not None})
    try:
        yield
    finally:
        if purge_task is not None:
            purge_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await purge_task
        if app.state.entra is not None:
            await app.state.entra.aclose()
        relay.stop()
        await relay_task
        await sub.unsubscribe()
        await app.state.nc.drain()
        await app.state.pool.close()


def _parse_bbox(bbox: str | None) -> tuple[float, float, float, float] | None:
    if not bbox:
        return None
    try:
        parts = tuple(float(x) for x in bbox.split(","))
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "bbox must be minLon,minLat,maxLon,maxLat") from e
    if len(parts) != 4 or parts[0] > parts[2] or parts[1] > parts[3]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "bbox must be minLon,minLat,maxLon,maxLat")
    return parts  # type: ignore[return-value]


async def _read_heartbeat(request: Request) -> Heartbeat:
    too_large = HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"heartbeat body is limited to {heartbeat.MAX_HEARTBEAT_BYTES} bytes")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > heartbeat.MAX_HEARTBEAT_BYTES:
        raise too_large
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > heartbeat.MAX_HEARTBEAT_BYTES:
            raise too_large
    try:
        return Heartbeat.model_validate_json(bytes(body))
    except ValidationError as e:
        raise RequestValidationError(e.errors(include_url=False, include_input=False)) from e


def create_app(settings: Settings | None = None) -> FastAPI:
    s = settings or get_settings()
    app = FastAPI(title="Fire Point ground station", version=__version__, lifespan=lifespan)
    app.state.settings = s
    app.state.device_auth = DeviceAuth()
    app.state.operator_auth = OperatorAuth(
        s.operators(), s.public_read, cookies=CookieNames.for_settings(s.dev_insecure_cookies), public_origin=s.public_origin, idle_ttl_s=s.session_idle_ttl_s
    )
    app.state.entra = EntraClient(s) if s.entra_enabled else MockEntraClient() if s.entra_mock else None
    app.state.session_store = None

    @app.middleware("http")
    async def observe(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > s.max_body_bytes:
            return JSONResponse({"detail": "request body too large"}, status_code=413)
        t0 = time.perf_counter()
        response = await call_next(request)
        route = request.scope.get("route")
        path = getattr(route, "path", "unmatched")
        if not path.endswith("/stream"):
            HTTP_LAT.labels(request.method, path).observe(time.perf_counter() - t0)
        HTTP_REQS.labels(request.method, path, str(response.status_code)).inc()
        response.headers["x-request-id"] = rid
        return response

    async def reader(request: Request) -> Principal:
        return await request.app.state.operator_auth.require(request, write=False)

    async def writer(request: Request) -> Principal:
        return await request.app.state.operator_auth.require(request, write=True)

    async def signed_in(who: Principal = Depends(reader)) -> Principal:
        if who.kind != "operator":
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "operator sign-in required", headers={"WWW-Authenticate": "Bearer"})
        return who


    @app.get("/healthz", include_in_schema=False)
    async def healthz():
        return {"ok": True}

    @app.get("/readyz", include_in_schema=False)
    async def readyz(request: Request):
        checks = {}
        try:
            async with request.app.state.pool.acquire() as c:
                await c.fetchval("SELECT 1")
            checks["postgres"] = "ok"
        except Exception as e:
            checks["postgres"] = f"error: {type(e).__name__}"
        try:
            await request.app.state.store.ping()
            checks["s3"] = "ok"
        except Exception as e:
            checks["s3"] = f"error: {type(e).__name__}"
        checks["nats"] = "ok" if request.app.state.nc.is_connected else "disconnected"
        ok = all(v == "ok" for v in checks.values())
        return JSONResponse({"ok": ok, "checks": checks}, status_code=200 if ok else 503)

    @app.get("/metrics", include_in_schema=False)
    async def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


    @app.post("/api/v1/evidence:batch", response_model=BatchReply)
    async def evidence_batch(body: EvidenceBatch, request: Request):
        st = request.app.state
        header_id = request.headers.get("x-device-id")
        if header_id and header_id != body.device_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "X-Device-Id does not match body.device_id")
        if len(body.items) > s.max_batch_items:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"at most {s.max_batch_items} items per batch")
        async with st.pool.acquire() as conn:
            await st.device_auth.verify(conn, body.device_id, bearer(request))
        ip = request.client.host if request.client else None
        return await service.ingest_batch(st.pool, st.store, body.items, device_id=body.device_id, client_ip=ip, max_crop_bytes=s.max_crop_bytes)

    @app.post("/api/v1/devices/heartbeat", response_model=HeartbeatReply)
    async def device_heartbeat(request: Request):
        beat = await _read_heartbeat(request)
        header_id = request.headers.get("x-device-id")
        if header_id and header_id != beat.device_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "X-Device-Id does not match body.device_id")
        ip = request.client.host if request.client else None
        async with request.app.state.pool.acquire() as conn:
            await request.app.state.device_auth.verify(conn, beat.device_id, bearer(request))
            return await heartbeat.record_heartbeat(conn, beat, ip)

    @app.post("/api/v1/screens:import", response_model=ImportReply)
    async def screens_import(body: ScreenImport, request: Request, who: Principal = Depends(writer)):
        st = request.app.state
        try:
            return await service.import_screen(st.pool, st.store, body.run_name, body.candidates, body.manifest, body.sites, who.name, s.max_crop_bytes)
        except ValueError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e


    @app.get("/api/v1/candidates")
    async def candidates(
        request: Request,
        status_: str | None = Query(None, alias="status", pattern="^(pending_review|confirmed|rejected)$"),
        bbox: str | None = Query(None, description="minLon,minLat,maxLon,maxLat"),
        limit: int = Query(200, ge=1, le=2000),
        _: Principal = Depends(reader),
    ):
        return await service.list_candidates(request.app.state.pool, request.app.state.store, status_, _parse_bbox(bbox), limit)

    @app.get("/api/v1/candidates/{key}")
    async def candidate(key: uuid.UUID, request: Request, _: Principal = Depends(reader)):
        try:
            return await service.get_candidate(request.app.state.pool, request.app.state.store, str(key))
        except service.NotFoundError as e:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "candidate not found") from e

    @app.post("/api/v1/candidates/{key}/review", response_model=ReviewOut)
    async def review(key: uuid.UUID, body: ReviewIn, request: Request, who: Principal = Depends(writer)):
        try:
            return await service.review(request.app.state.pool, str(key), body.status, body.note, body.expected_revision, who.name)
        except service.NotFoundError as e:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "candidate not found") from e
        except service.ConflictError as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e

    @app.get("/api/v1/surface")
    async def surface(
        request: Request,
        bbox: str | None = Query(None, description="minLon,minLat,maxLon,maxLat"),
        min_p: float = Query(0.01, ge=0, le=1),
        limit: int = Query(20000, ge=1, le=100_000),
        _: Principal = Depends(reader),
    ):
        return await service.surface(request.app.state.pool, _parse_bbox(bbox), min_p, limit)

    @app.get("/api/v1/devices")
    async def devices(request: Request, who: Principal = Depends(reader)):
        return await service.list_devices(request.app.state.pool, include_diagnostics=who.kind == "operator")

    @app.get("/api/v1/stats")
    async def stats(request: Request, _: Principal = Depends(reader)):
        return await service.stats(request.app.state.pool)

    @app.get("/api/v1/feeds")
    async def satellite_feeds(request: Request, _: Principal = Depends(reader)):
        return await feeds.list_feeds(request.app.state.pool, feeds.expectations_from(s), s.fusion_window_days)

    @app.get("/api/v1/reviews")
    async def reviews(
        request: Request,
        before: int | None = Query(None, ge=1),
        limit: int = Query(100, ge=1, le=500),
        actor: str | None = Query(None, max_length=200),
        candidate: uuid.UUID | None = Query(None),
        to_status: str | None = Query(None, pattern="^(pending_review|confirmed|rejected)$"),
        _: Principal = Depends(reader),
    ):
        filters = audit.ReviewFilter(before=before, actor=actor, candidate=str(candidate) if candidate else None, to_status=to_status)
        return await audit.list_reviews(request.app.state.pool, filters, limit)

    @app.get("/api/v1/reviews/head")
    async def reviews_head(request: Request, _: Principal = Depends(reader)):
        async with request.app.state.pool.acquire() as conn:
            return await audit.head(conn)

    @app.get("/api/v1/reviews/verify")
    async def reviews_verify(
        request: Request,
        anchor_seq: int | None = Query(None, ge=1, description="seq of a head recorded outside the database"),
        anchor_hash: str | None = Query(None, pattern="^[0-9a-f]{64}$", description="hash recorded with anchor_seq"),
        _: Principal = Depends(writer),
    ):
        if (anchor_seq is None) != (anchor_hash is None):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "anchor_seq and anchor_hash go together")
        anchor = audit.Anchor(anchor_seq, bytes.fromhex(anchor_hash)) if anchor_seq is not None and anchor_hash is not None else None
        verdict = await audit.verify(request.app.state.pool, anchor)
        return {"ok": verdict.ok, "checked": verdict.checked, "first_bad_seq": verdict.first_bad_seq, "anchored": anchor is not None}

    @app.get("/api/v1/whoami")
    async def whoami(who: Principal = Depends(signed_in)):
        body = {"name": who.name, "email": who.email, "roles": sorted(who.roles), "via": who.via, "kind": who.kind, "can_review": WRITER in who.roles}
        return JSONResponse(body, headers=NO_STORE)

    app.include_router(build_auth_router(s))


    @app.get("/api/v1/stream")
    async def stream(request: Request, _: Principal = Depends(reader)):
        b: Broadcaster = request.app.state.broadcaster
        q = b.subscribe()

        async def gen():
            try:
                yield "retry: 3000\n\n"
                yield f"event: hello\ndata: {json.dumps({'version': __version__})}\n\n"
                while True:
                    try:
                        event, data = await asyncio.wait_for(q.get(), timeout=15)
                    except TimeoutError:
                        yield ": keep-alive\n\n"
                        if await request.is_disconnected():
                            return
                        continue
                    if event == "__close__":
                        return
                    yield f"event: {event}\ndata: {data}\n\n"
            finally:
                b.unsubscribe(q)

        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    app.mount("/", SinglePageApp(directory=STATIC_DIR, html=True, check_dir=False), name="dashboard")
    return app
