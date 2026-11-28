import asyncio
import os
import shutil
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest

from firepoint_eo.contract import Evidence, EvidenceKind, Sensor
from firepoint_eo.fusion import FusionParams
from firepoint_ground import audit, service
from firepoint_ground.db import MIGRATIONS_DIR, create_pool, migrate
from firepoint_ground.fusion import refuse
from firepoint_ground.heartbeat import record_heartbeat
from firepoint_ground.schemas import Heartbeat

ADMIN_DSN = os.environ.get("FP_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not ADMIN_DSN, reason="set FP_TEST_DATABASE_URL to a throwaway PostGIS server to run database tests")

LON, LAT = 30.677, 49.742
BEAT = {
    "device_id": "fp-edge-01",
    "version": "0.1.0",
    "fps": 9.8,
    "latency_ms_p95": 17.2,
    "link": "up",
    "queue_pending": 0,
    "camera_moves": 1,
    "active_tracks": 2,
    "last_frame_age_s": 0.1,
    "sync_online": True,
    "site": {"lat": LAT, "lon": LON, "uncertainty_m": 150.0, "source": "fixed-site"},
    "platform": "fixed",
    "suppressed": {"repeats": 3, "residual_heat": 1, "reflection": 0, "weak": 4, "ground_repeats": 0},
}


def database_url(name: str) -> str:
    parts = urlsplit(ADMIN_DSN)
    return urlunsplit(parts._replace(path=f"/{name}"))


@contextmanager
def scratch_database():
    name = f"fp_test_{uuid.uuid4().hex[:12]}"

    async def admin(sql: str) -> None:
        conn = await asyncpg.connect(ADMIN_DSN)
        try:
            await conn.execute(sql)
        finally:
            await conn.close()

    asyncio.run(admin(f'CREATE DATABASE "{name}"'))
    try:
        yield database_url(name)
    finally:
        asyncio.run(admin(f'DROP DATABASE "{name}" WITH (FORCE)'))


@pytest.fixture
def dsn():
    with scratch_database() as url:
        asyncio.run(migrate(url))
        yield url


async def insert_candidate(conn: asyncpg.Connection) -> str:
    return await conn.fetchval(
        """INSERT INTO candidates(fusion_id, rank, score, confidence, sensors, first_observed, last_observed, geom, centroid, position_uncertainty_m)
           VALUES (gen_random_uuid(), 1, 1, 0.5, '{sentinel-2}', now(), now(), ST_SetSRID(ST_MakePoint($1, $2), 4326),
                   ST_SetSRID(ST_MakePoint($1, $2), 4326), 10)
           RETURNING candidate_key::text""",
        LON,
        LAT,
    )


async def append(pool: asyncpg.Pool, key: str, to_status: str, actor: str = "ivan") -> audit.ChainEntry:
    async with pool.acquire() as conn, conn.transaction():
        return await audit.append_review(conn, candidate_key=key, from_status="pending_review", to_status=to_status, actor=actor, note=None)


def test_concurrent_appends_form_one_gapless_chain(dsn):
    async def scenario():
        pool = await create_pool(dsn, 2, 20)
        try:
            async with pool.acquire() as conn:
                key = await insert_candidate(conn)
            await asyncio.gather(*(append(pool, key, "confirmed", actor=f"operator-{i}") for i in range(30)))
            seqs = [r["seq"] for r in await pool.fetch("SELECT seq FROM review_actions ORDER BY seq")]
            return seqs, await audit.verify(pool)
        finally:
            await pool.close()

    seqs, verdict = asyncio.run(scenario())
    assert seqs == list(range(1, 31))
    assert (verdict.ok, verdict.checked) == (True, 30)


def test_migration_005_backfills_legacy_review_rows(tmp_path):
    for f in sorted(MIGRATIONS_DIR.glob("00[123]_*.sql")):
        shutil.copy(f, Path(tmp_path) / f.name)

    async def scenario(url: str):
        await migrate(url, tmp_path)
        conn = await asyncpg.connect(url)
        try:
            key = await insert_candidate(conn)
            for to_status in ("rejected", "pending_review", "confirmed"):
                await conn.execute(
                    "INSERT INTO review_actions(candidate_key, from_status, to_status, actor) VALUES ($1::uuid, 'pending_review', $2, 'legacy')",
                    key,
                    to_status,
                )
        finally:
            await conn.close()
        applied = await migrate(url)
        pool = await create_pool(url, 1, 2)
        try:
            nullable = await pool.fetch(
                """SELECT column_name, is_nullable FROM information_schema.columns
                   WHERE table_name = 'review_actions' AND column_name IN ('seq', 'prev_hash', 'hash')"""
            )
            seqs = [r["seq"] for r in await pool.fetch("SELECT seq FROM review_actions ORDER BY id")]
            async with pool.acquire() as conn:
                head = await audit.head(conn)
            return applied, {r["column_name"]: r["is_nullable"] for r in nullable}, seqs, head, await audit.verify(pool)
        finally:
            await pool.close()

    with scratch_database() as url:
        applied, nullable, seqs, head, verdict = asyncio.run(scenario(url))
    assert "005_audit_chain.sql" in applied
    assert nullable == {"seq": "NO", "prev_hash": "NO", "hash": "NO"}
    assert seqs == [1, 2, 3] and head["seq"] == 3
    assert (verdict.ok, verdict.checked) == (True, 3)


def test_review_actions_cannot_be_truncated(dsn):
    async def scenario():
        conn = await asyncpg.connect(dsn)
        try:
            await conn.execute("TRUNCATE review_actions")
        finally:
            await conn.close()

    with pytest.raises(asyncpg.RaiseError, match="append-only"):
        asyncio.run(scenario())


def test_external_head_detects_a_dropped_tail(dsn):
    async def scenario():
        pool = await create_pool(dsn, 1, 4)
        try:
            async with pool.acquire() as conn:
                key = await insert_candidate(conn)
            for status in ("confirmed", "rejected", "confirmed"):
                await append(pool, key, status)
            async with pool.acquire() as conn:
                head = await audit.head(conn)
                anchor = audit.Anchor(head["seq"], bytes.fromhex(head["hash"]))
                before = await audit.verify(pool, anchor)
                await conn.execute("ALTER TABLE review_actions DISABLE TRIGGER review_actions_append_only")
                await conn.execute("DELETE FROM review_actions WHERE seq = 3")
                await conn.execute("ALTER TABLE review_actions ENABLE TRIGGER review_actions_append_only")
            return before, await audit.verify(pool), await audit.verify(pool, anchor)
        finally:
            await pool.close()

    before, unanchored, anchored = asyncio.run(scenario())
    assert (before.ok, before.checked) == (True, 3)
    assert unanchored.ok and unanchored.checked == 2
    assert (anchored.ok, anchored.checked, anchored.first_bad_seq) == (False, 2, 3)


def test_heartbeat_is_stored_and_redacted_for_anonymous_readers(dsn):
    async def scenario():
        pool = await create_pool(dsn, 1, 4)
        try:
            async with pool.acquire() as conn:
                await conn.execute("INSERT INTO devices(device_id, token_hash) VALUES ('fp-edge-01', 'x'), ('fp-edge-02', 'x')")
                reply = await record_heartbeat(conn, Heartbeat.model_validate(BEAT), "10.0.0.5")
            return reply, await service.list_devices(pool, include_diagnostics=True), await service.list_devices(pool, include_diagnostics=False)
        finally:
            await pool.close()

    reply, operator_view, public_view = asyncio.run(scenario())
    assert reply.device_id == "fp-edge-01" and reply.interval_s == 10.0
    edge01 = operator_view[0]
    assert edge01["state"] == "online" and edge01["heartbeat_age_s"] < 30
    assert edge01["status"]["site"] == BEAT["site"] and edge01["status"]["suppressed"]["weak"] == 4
    assert operator_view[1]["state"] == "offline" and operator_view[1]["status"] is None
    assert all("status" not in d for d in public_view)
    assert [d["state"] for d in public_view] == ["online", "offline"]


def evidence(observed_at: datetime, scene: str) -> Evidence:
    return Evidence(
        kind=EvidenceKind.ACTIVE_FIRE,
        sensor=Sensor.S2,
        observed_at=observed_at.isoformat().replace("+00:00", "Z"),
        geometry={"type": "Point", "coordinates": [LON, LAT]},
        centroid=(LON, LAT),
        position_uncertainty_m=20,
        confidence=0.9,
        magnitude=1.0,
        magnitude_unit="px",
        scene_ids=(scene,),
    )


async def store(pool: asyncpg.Pool, ev: Evidence) -> None:
    async with pool.acquire() as conn:
        await service._store_evidence(conn, ev, datetime.fromisoformat(ev.observed_at.replace("Z", "+00:00")), "screen:test", None, None)


async def rejected_candidate_with_fresh_evidence(pool: asyncpg.Pool) -> str:
    now = datetime.now(UTC)
    await store(pool, evidence(now - timedelta(hours=1), "scene-a"))
    await refuse(pool, 30, FusionParams())
    key, revision = await pool.fetchrow("SELECT candidate_key::text, revision FROM candidates WHERE active")
    await service.review(pool, key, "rejected", "no smoke on site", revision, "ivan")
    await store(pool, evidence(now + timedelta(minutes=5), "scene-b"))
    return key


async def reviews(pool: asyncpg.Pool) -> list[tuple[str, str, str]]:
    return [(r["actor"], r["from_status"], r["to_status"]) for r in await pool.fetch("SELECT actor, from_status, to_status FROM review_actions ORDER BY seq")]


def test_fresh_evidence_reopens_a_rejected_candidate(dsn):
    async def scenario():
        pool = await create_pool(dsn, 1, 4)
        try:
            key = await rejected_candidate_with_fresh_evidence(pool)
            await refuse(pool, 30, FusionParams())
            return await pool.fetchval("SELECT status FROM candidates WHERE candidate_key = $1::uuid", key), await reviews(pool), await audit.verify(pool)
        finally:
            await pool.close()

    status, history, verdict = asyncio.run(scenario())
    assert status == "pending_review"
    assert history[-1] == ("system", "rejected", "pending_review")
    assert verdict.ok


def test_fusion_does_not_revert_a_review_committed_while_it_runs(dsn):
    async def scenario():
        pool = await create_pool(dsn, 2, 6)
        try:
            key = await rejected_candidate_with_fresh_evidence(pool)
            operator = await pool.acquire()
            tx = operator.transaction()
            await tx.start()
            await operator.execute("SELECT 1 FROM candidates WHERE candidate_key = $1::uuid FOR UPDATE", key)
            await operator.execute(
                "UPDATE candidates SET status = 'confirmed', status_changed_at = now(), revision = revision + 1 WHERE candidate_key = $1::uuid", key
            )
            await audit.append_review(operator, candidate_key=key, from_status="rejected", to_status="confirmed", actor="olena", note=None)
            fusion = asyncio.create_task(refuse(pool, 30, FusionParams()))
            await asyncio.sleep(1.5)
            fusion_was_waiting = not fusion.done()
            await tx.commit()
            await pool.release(operator)
            await fusion
            status = await pool.fetchval("SELECT status FROM candidates WHERE candidate_key = $1::uuid", key)
            return fusion_was_waiting, status, await reviews(pool), await audit.verify(pool)
        finally:
            await pool.close()

    fusion_was_waiting, status, history, verdict = asyncio.run(scenario())
    assert fusion_was_waiting
    assert status == "confirmed"
    assert history == [("ivan", "pending_review", "rejected"), ("olena", "rejected", "confirmed")]
    assert verdict.ok
