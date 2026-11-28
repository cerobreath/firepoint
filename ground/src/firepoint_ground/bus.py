from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid

import asyncpg
import nats
from nats.js import JetStreamContext
from nats.js.api import RetentionPolicy, StorageType, StreamConfig
from nats.js.errors import NotFoundError
from prometheus_client import Counter, Gauge

log = logging.getLogger(__name__)

SUBJECT_ROOT = "firepoint"
EVIDENCE_INGESTED = "firepoint.evidence.ingested"
CANDIDATE_UPDATED = "firepoint.candidate.updated"
CANDIDATE_REVIEWED = "firepoint.candidate.reviewed"
CANDIDATE_PASSABILITY = "firepoint.candidate.passability"
SURFACE_UPDATED = "firepoint.surface.updated"
MC_UPDATED = "firepoint.mc.updated"
EVENT_SUBJECTS = [f"{SUBJECT_ROOT}.{family}.>" for family in ("evidence", "candidate", "surface", "mc")]

RELAYED = Counter("fp_outbox_relayed_total", "Outbox events published to JetStream")
RELAY_ERRORS = Counter("fp_outbox_relay_errors_total", "Outbox relay failures")
OUTBOX_DEPTH = Gauge("fp_outbox_depth", "Events waiting in the outbox (sampled by the relay)")


async def connect(url: str, name: str) -> tuple[nats.NATS, JetStreamContext]:
    nc = await nats.connect(url, name=name, max_reconnect_attempts=-1, reconnect_time_wait=1)
    return nc, nc.jetstream()


async def ensure_stream(js: JetStreamContext, stream: str, max_age_s: int) -> None:
    cfg = StreamConfig(
        name=stream,
        subjects=EVENT_SUBJECTS,
        retention=RetentionPolicy.LIMITS,
        storage=StorageType.FILE,
        max_age=max_age_s,
        duplicate_window=120,
    )
    try:
        await js.stream_info(stream)
        await js.update_stream(cfg)
    except NotFoundError:
        await js.add_stream(cfg)


async def enqueue(conn: asyncpg.Connection, subject: str, payload: dict, msg_id: str | None = None) -> None:
    await conn.execute(
        "INSERT INTO event_outbox(subject, msg_id, payload) VALUES ($1, $2, $3)",
        subject,
        msg_id or str(uuid.uuid4()),
        payload,
    )


async def enqueue_many(conn: asyncpg.Connection, rows: list[tuple[str, str, dict]]) -> None:
    if rows:
        await conn.executemany("INSERT INTO event_outbox(subject, msg_id, payload) VALUES ($1, $2, $3)", rows)


class OutboxRelay:
    def __init__(self, pool: asyncpg.Pool, js: JetStreamContext, dsn: str, batch: int = 200, idle_s: float = 2.0):
        self.pool, self.js, self.dsn, self.batch, self.idle_s = pool, js, dsn, batch, idle_s
        self._wake = asyncio.Event()
        self._stop = asyncio.Event()
        self._listener: asyncpg.Connection | None = None

    async def relay_once(self) -> int:
        async with self.pool.acquire() as conn, conn.transaction():
            rows = await conn.fetch(
                "SELECT id, subject, msg_id, payload FROM event_outbox ORDER BY id LIMIT $1 FOR UPDATE SKIP LOCKED",
                self.batch,
            )
            for r in rows:
                await self.js.publish(r["subject"], json.dumps(r["payload"]).encode(), headers={"Nats-Msg-Id": r["msg_id"]}, timeout=5)
            if rows:
                await conn.execute("DELETE FROM event_outbox WHERE id = ANY($1::bigint[])", [r["id"] for r in rows])
        RELAYED.inc(len(rows))
        return len(rows)

    async def run(self) -> None:
        self._listener = await asyncpg.connect(self.dsn)
        await self._listener.add_listener("event_outbox", lambda *_: self._wake.set())
        try:
            while not self._stop.is_set():
                try:
                    n = await self.relay_once()
                    if n >= self.batch:
                        continue
                    async with self.pool.acquire() as c:
                        OUTBOX_DEPTH.set(await c.fetchval("SELECT count(*) FROM event_outbox"))
                except Exception:
                    RELAY_ERRORS.inc()
                    log.exception("outbox relay failed")
                    await asyncio.sleep(1.0)
                self._wake.clear()
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), timeout=self.idle_s)
        finally:
            await self._listener.close()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
