from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import UTC, datetime

import asyncpg
from nats.errors import TimeoutError as NatsTimeoutError
from prometheus_client import Counter, Gauge, Histogram

from firepoint_eo.contract import Evidence, InspectionCandidate
from firepoint_eo.fusion import FusionParams, fuse
from firepoint_eo.sites import Site

from . import audit, bus
from .evidence import parse_evidence
from .identity import Persisted, assign
from .mc import MCParams, simulate
from .surface import SurfaceParams, cell_area_m2, cell_polygon_wkt
from .surface import compute as compute_surface

log = logging.getLogger(__name__)

FUSION_SECONDS = Histogram("fp_fusion_seconds", "Re-fusion wall time", buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10))
FUSION_RUNS = Counter("fp_fusion_runs_total", "Re-fusion runs", ["outcome"])
CANDIDATE_CHANGES = Counter("fp_candidate_changes_total", "Candidate changes written by fusion", ["change"])
WINDOW_EVIDENCE = Gauge("fp_fusion_window_evidence", "Evidence items in the active fusion window")
ACTIVE_CANDIDATES = Gauge("fp_active_candidates", "Active candidates after the last fusion")
SURFACE_SECONDS = Histogram("fp_surface_seconds", "Probability surface compute time", buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10))
SURFACE_CELLS = Gauge("fp_surface_cells", "Cells in the probability surface")
MC_SECONDS = Histogram("fp_mc_seconds", "Monte Carlo robustness run time", buckets=(0.5, 1, 2.5, 5, 10, 20, 40, 80, 160))
MC_RUNS = Counter("fp_mc_runs_total", "Monte Carlo runs", ["outcome"])

_FUSION_LOCK = 0x46504655
REOPEN_NOTE = "reopened: new evidence observed after the rejection"


def should_reopen(status: str, status_changed_at: datetime, fresh_observations: list[datetime]) -> bool:
    return status == "rejected" and bool(fresh_observations) and max(fresh_observations) > status_changed_at


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)


async def _load(conn: asyncpg.Connection, window_days: int) -> tuple[list[Evidence], dict[str, datetime], list[Site]]:
    rows = await conn.fetch(
        "SELECT payload, observed_at FROM evidence WHERE observed_at >= now() - make_interval(days => $1) ORDER BY evidence_id",
        window_days,
    )
    evs = [parse_evidence(r["payload"]) for r in rows]
    observed = {e.evidence_id: r["observed_at"] for e, r in zip(evs, rows, strict=True)}
    srows = await conn.fetch("SELECT name, kind, ST_X(geom) AS lon, ST_Y(geom) AS lat, weight, source FROM sites")
    sites = [Site(r["name"], r["kind"], r["lon"], r["lat"], r["weight"], r["source"]) for r in srows]
    return evs, observed, sites


async def refuse(pool: asyncpg.Pool, window_days: int, params: FusionParams, surface: SurfaceParams = SurfaceParams()) -> dict:
    t0 = time.perf_counter()
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock($1)", _FUSION_LOCK)
        evs, observed, sites = await _load(conn, window_days)
        WINDOW_EVIDENCE.set(len(evs))
        fused: list[InspectionCandidate] = await asyncio.to_thread(fuse, evs, sites, params)

        prow = await conn.fetch(
            """SELECT c.candidate_key::text AS key, c.status, c.status_changed_at, c.created_at, c.fusion_id::text AS fusion_id,
                      c.rank, c.score, c.confidence, c.position_uncertainty_m,
                      coalesce(array_agg(ce.evidence_id::text) FILTER (WHERE ce.evidence_id IS NOT NULL), '{}') AS ev
               FROM candidates c LEFT JOIN candidate_evidence ce USING (candidate_key)
               WHERE c.active GROUP BY c.candidate_key"""
        )
        persisted = [Persisted(r["key"], frozenset(r["ev"]), r["status"], r["created_at"]) for r in prow]
        prev = {r["key"]: r for r in prow}
        plan = assign([frozenset(e.evidence_id for e in c.evidence) for c in fused], persisted)

        events: list[tuple[str, str, dict]] = []
        keys: list[str] = []
        reopened_from: list[tuple[str, str]] = []
        counts = {"created": 0, "updated": 0, "unchanged": 0, "retired": 0, "reopened": 0}
        for cand, key in zip(fused, plan.keys, strict=True):
            members = [e.evidence_id for e in cand.evidence]
            common = (
                cand.candidate_id,
                cand.rank,
                cand.score,
                cand.confidence,
                cand.sensors,
                _ts(cand.first_observed),
                _ts(cand.last_observed),
                _geojson(cand.geometry),
                cand.centroid[0],
                cand.centroid[1],
                cand.position_uncertainty_m,
                cand.nearest_site,
                cand.rationale,
            )
            if key is None:
                key = await conn.fetchval(
                    """INSERT INTO candidates (fusion_id, rank, score, confidence, sensors, first_observed, last_observed, geom, centroid,
                                               position_uncertainty_m, nearest_site, rationale)
                       VALUES ($1::uuid,$2,$3,$4,$5,$6,$7, ST_SetSRID(ST_GeomFromGeoJSON($8),4326), ST_SetSRID(ST_MakePoint($9,$10),4326),$11,$12,$13)
                       RETURNING candidate_key::text""",
                    *common,
                )
                change = "created"
            else:
                p = prev[key]
                same = (
                    p["fusion_id"] == cand.candidate_id
                    and p["rank"] == cand.rank
                    and abs(p["score"] - cand.score) < 1e-9
                    and p["position_uncertainty_m"] == cand.position_uncertainty_m
                )
                fresh = [observed[e] for e in members if e not in p["ev"]]
                if same and not should_reopen(p["status"], p["status_changed_at"], fresh):
                    keys.append(key)
                    counts["unchanged"] += 1
                    continue
                current = await conn.fetchrow("SELECT status, status_changed_at FROM candidates WHERE candidate_key = $1::uuid FOR UPDATE", key)
                reopened = should_reopen(current["status"], current["status_changed_at"], fresh)
                if same and not reopened:
                    keys.append(key)
                    counts["unchanged"] += 1
                    continue
                new_status = "pending_review" if reopened else current["status"]
                await conn.execute(
                    """UPDATE candidates SET fusion_id=$1::uuid, rank=$2, score=$3, confidence=$4, sensors=$5, first_observed=$6, last_observed=$7,
                              geom=ST_SetSRID(ST_GeomFromGeoJSON($8),4326), centroid=ST_SetSRID(ST_MakePoint($9,$10),4326),
                              position_uncertainty_m=$11, nearest_site=$12, rationale=$13, status=$15,
                              status_changed_at = CASE WHEN status <> $15 THEN now() ELSE status_changed_at END,
                              revision = revision + 1, updated_at = now()
                       WHERE candidate_key = $14::uuid""",
                    *common,
                    key,
                    new_status,
                )
                if reopened:
                    reopened_from.append((key, current["status"]))
                    counts["reopened"] += 1
                change = "updated"
            await conn.execute("DELETE FROM candidate_evidence WHERE candidate_key = $1::uuid", key)
            await conn.executemany("INSERT INTO candidate_evidence(candidate_key, evidence_id) VALUES ($1::uuid, $2::uuid)", [(key, e) for e in members])
            keys.append(key)
            counts[change] += 1
            payload = {"candidate_key": key, "change": change, "rank": cand.rank, "score": cand.score}
            events.append((bus.CANDIDATE_UPDATED, f"cu:{key}:{cand.candidate_id}:{cand.rank}", payload))

        for old, idx in plan.retired.items():
            survivor = keys[idx] if idx is not None else None
            await conn.execute(
                "UPDATE candidates SET active=false, superseded_by=$2::uuid, revision=revision+1, updated_at=now() WHERE candidate_key=$1::uuid",
                old,
                survivor,
            )
            counts["retired"] += 1
            events.append((bus.CANDIDATE_UPDATED, f"cr:{old}", {"candidate_key": old, "change": "retired", "superseded_by": survivor}))

        n_cells = await _write_surface(conn, evs, surface)
        events.append((bus.SURFACE_UPDATED, f"su:{time.time_ns()}", {"cells": n_cells, "res": surface.res}))

        audit_head = None
        for key, replaced_status in reopened_from:
            audit_head = await audit.append_review(
                conn, candidate_key=key, from_status=replaced_status, to_status="pending_review", actor="system", note=REOPEN_NOTE
            )
        await bus.enqueue_many(conn, events)

    if audit_head is not None:
        audit.announce_head(audit_head)
    for k, v in counts.items():
        if v:
            CANDIDATE_CHANGES.labels(k).inc(v)
    ACTIVE_CANDIDATES.set(len(fused))
    dt = time.perf_counter() - t0
    FUSION_SECONDS.observe(dt)
    log.info("fusion done", extra={"evidence": len(evs), "candidates": len(fused), "seconds": round(dt, 3), "changes": counts})
    return {"evidence": len(evs), "candidates": len(fused), "seconds": dt, **counts}


async def run_mc(pool: asyncpg.Pool, window_days: int, fparams: FusionParams, params: MCParams, executor) -> int:
    t0 = time.perf_counter()
    async with pool.acquire() as conn, conn.transaction(isolation="repeatable_read", readonly=True):
        evs, _, sites = await _load(conn, window_days)
        rows = await conn.fetch(
            """SELECT c.candidate_key::text AS key, c.fusion_id::text AS fusion_id, c.status, c.created_at,
                      coalesce(array_agg(ce.evidence_id::text) FILTER (WHERE ce.evidence_id IS NOT NULL), '{}') AS ev
               FROM candidates c LEFT JOIN candidate_evidence ce USING (candidate_key)
               WHERE c.active GROUP BY c.candidate_key"""
        )
    persisted = [Persisted(r["key"], frozenset(r["ev"]), r["status"], r["created_at"]) for r in rows]
    fusion_ids = {r["key"]: r["fusion_id"] for r in rows}
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(None, lambda: simulate(evs, sites, persisted, fparams, params, executor))
    async with pool.acquire() as conn, conn.transaction():
        written = 0
        for key, stats in result.items():
            tag = await conn.execute(
                "UPDATE candidates SET mc = $2, mc_at = now() WHERE candidate_key = $1::uuid AND fusion_id = $3::uuid AND active",
                key,
                stats,
                fusion_ids[key],
            )
            written += int(tag.split()[-1])
        await bus.enqueue(conn, bus.MC_UPDATED, {"candidates": written, "draws": params.draws})
    dt = time.perf_counter() - t0
    MC_SECONDS.observe(dt)
    log.info("monte carlo done", extra={"candidates": len(result), "written": written, "draws": params.draws, "seconds": round(dt, 2)})
    return written


async def _mc_loop(pool, settings, fparams: FusionParams, dirty: asyncio.Event, executor) -> None:
    params = MCParams(draws=settings.mc_draws, chunks=max(settings.mc_procs * 2, 1))
    while True:
        await dirty.wait()
        await asyncio.sleep(settings.mc_debounce_s)
        dirty.clear()
        try:
            await run_mc(pool, settings.fusion_window_days, fparams, params, executor)
            MC_RUNS.labels("ok").inc()
        except Exception:
            MC_RUNS.labels("error").inc()
            log.exception("monte carlo failed")
            dirty.set()
            await asyncio.sleep(10)


async def _write_surface(conn: asyncpg.Connection, evs: list[Evidence], params: SurfaceParams) -> int:
    t0 = time.perf_counter()
    cells = await asyncio.to_thread(compute_surface, evs, params)
    await conn.execute("DELETE FROM surface_cells")
    if cells:
        await conn.executemany(
            "INSERT INTO surface_cells(h3, p, per_sensor, geom) VALUES ($1, $2, $3, ST_GeomFromText($4, 4326))",
            [(c.h3, c.p, c.per_sensor, cell_polygon_wkt(c.h3)) for c in cells],
        )
    dt = time.perf_counter() - t0
    await conn.execute(
        """INSERT INTO surface_meta(id, version, res, cell_area_m2, cells, evidence, seconds, computed_at)
           VALUES (1, 1, $1, $2, $3, $4, $5, now())
           ON CONFLICT (id) DO UPDATE SET version = surface_meta.version + 1, res = EXCLUDED.res, cell_area_m2 = EXCLUDED.cell_area_m2,
               cells = EXCLUDED.cells, evidence = EXCLUDED.evidence, seconds = EXCLUDED.seconds, computed_at = now()""",
        params.res,
        cell_area_m2(params.res),
        len(cells),
        len(evs),
        dt,
    )
    SURFACE_SECONDS.observe(dt)
    SURFACE_CELLS.set(len(cells))
    return len(cells)


def _geojson(g: dict) -> str:
    return json.dumps(g)


async def run_worker(settings) -> None:
    from .db import create_pool

    pool = await create_pool(settings.database_url, settings.db_pool_min, settings.db_pool_max)
    nc, js = await bus.connect(settings.nats_url, "firepoint-fusion")
    await bus.ensure_stream(js, settings.nats_stream, settings.nats_max_age_s)
    params = FusionParams(site_radius_m=settings.fusion_site_radius_m)
    surface = SurfaceParams(res=settings.surface_res)
    relay = bus.OutboxRelay(pool, js, settings.database_url)
    relay_task = asyncio.create_task(relay.run(), name="outbox-relay")

    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor

    executor = ProcessPoolExecutor(max_workers=settings.mc_procs, mp_context=mp.get_context("forkserver"))
    mc_dirty = asyncio.Event()
    mc_task = asyncio.create_task(_mc_loop(pool, settings, params, mc_dirty, executor), name="monte-carlo")

    sub = await js.pull_subscribe(bus.EVIDENCE_INGESTED, durable="fusion", stream=settings.nats_stream)
    await refuse(pool, settings.fusion_window_days, params, surface)
    FUSION_RUNS.labels("ok").inc()
    mc_dirty.set()
    log.info("fusion worker ready")
    last_full = time.monotonic()
    try:
        while True:
            try:
                msgs = await sub.fetch(500, timeout=5)
            except (TimeoutError, NatsTimeoutError):
                msgs = []
            hourly = time.monotonic() - last_full > 3600
            if not msgs and not hourly:
                continue
            try:
                await refuse(pool, settings.fusion_window_days, params, surface)
                FUSION_RUNS.labels("ok").inc()
                mc_dirty.set()
                last_full = time.monotonic()
            except Exception:
                FUSION_RUNS.labels("error").inc()
                log.exception("fusion failed; messages will be redelivered")
                for m in msgs:
                    await m.nak(delay=5)
                await asyncio.sleep(1)
                continue
            for m in msgs:
                await m.ack()
    finally:
        mc_task.cancel()
        executor.shutdown(cancel_futures=True)
        relay.stop()
        await relay_task
        await nc.drain()
        await pool.close()
