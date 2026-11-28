import asyncio
import os
import uuid

import asyncpg
import pytest

from firepoint_ground.db import migrate
from firepoint_ground.sessions import OperatorIdentity, PendingLogin, PgSessionStore, digest, new_secret

DSN = os.environ.get("FP_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="FP_TEST_DATABASE_URL points at a disposable PostGIS database")
TENANT = uuid.UUID("0b9e6a5c-1d2e-4f30-8a41-5b6c7d8e9f01")


def operator(roles=frozenset({"reader", "writer"})) -> OperatorIdentity:
    return OperatorIdentity(oid=uuid.uuid4(), tenant_id=TENANT, name="Test Operator", email=None, roles=roles)


def run(scenario):
    async def wrapper():
        await migrate(DSN)
        pool = await asyncpg.create_pool(DSN, min_size=1, max_size=2)
        try:
            await scenario(PgSessionStore(pool), pool)
        finally:
            await pool.close()

    asyncio.run(wrapper())


def test_pending_login_is_single_use_and_expires():
    async def scenario(store, pool):
        live, expired = digest(new_secret()), digest(new_secret())
        pending = PendingLogin(digest("state"), "nonce", "verifier", "/queue")
        await store.put_pending(live, pending, 600)
        await store.put_pending(expired, pending, 0)
        assert await store.take_pending(live, digest("other-state")) is None
        assert await store.take_pending(live, digest("state")) == pending
        assert await store.take_pending(live, digest("state")) is None
        assert await store.take_pending(expired, digest("state")) is None
        assert await pool.fetchval("SELECT count(*) FROM auth_pending WHERE flow_hash = ANY($1)", [live, expired]) == 0

    run(scenario)


def test_session_lifecycle_idle_and_absolute_expiry():
    async def scenario(store, pool):
        who = operator()
        sid = digest(new_secret())
        assert await store.create_session(sid, who, 3600)
        record = await store.get_session(sid, 600)
        assert record.oid == who.oid and record.roles == {"reader", "writer"} and record.name == "Test Operator"

        await pool.execute("UPDATE auth_sessions SET last_seen_at = now() - interval '120 seconds' WHERE id_hash = $1", sid)
        assert await store.get_session(sid, 600) is not None
        assert await pool.fetchval("SELECT now() - last_seen_at < interval '5 seconds' FROM auth_sessions WHERE id_hash = $1", sid)

        await pool.execute("UPDATE auth_sessions SET last_seen_at = now() - interval '601 seconds' WHERE id_hash = $1", sid)
        assert await store.get_session(sid, 600) is None

        other = digest(new_secret())
        assert await store.create_session(other, who, 3600)
        await pool.execute("UPDATE auth_sessions SET expires_at = now() - interval '1 second' WHERE id_hash = $1", other)
        assert await store.get_session(other, 600) is None
        assert await store.purge_expired(600) >= 2
        assert await pool.fetchval("SELECT count(*) FROM auth_sessions WHERE id_hash = ANY($1)", [sid, other]) == 0

    run(scenario)


def test_logout_and_local_disable():
    async def scenario(store, pool):
        who = operator(frozenset({"reader"}))
        sid = digest(new_secret())
        assert await store.create_session(sid, who, 3600)
        assert await store.delete_session(sid)
        assert not await store.delete_session(sid)

        second = digest(new_secret())
        assert await store.create_session(second, who, 3600)
        await pool.execute("UPDATE operators SET disabled_at = now() WHERE oid = $1", who.oid)
        assert await store.get_session(second, 600) is None
        assert not await store.create_session(digest(new_secret()), who, 3600)

    run(scenario)


def test_operator_row_follows_entra_profile():
    async def scenario(store, pool):
        who = operator()
        await store.create_session(digest(new_secret()), who, 3600)
        renamed = OperatorIdentity(who.oid, who.tenant_id, "Renamed Operator", "renamed@example.test", who.roles)
        await store.create_session(digest(new_secret()), renamed, 3600)
        row = await pool.fetchrow("SELECT name, email FROM operators WHERE oid = $1", who.oid)
        assert dict(row) == {"name": "Renamed Operator", "email": "renamed@example.test"}

    run(scenario)


def test_same_oid_from_another_tenant_gets_no_session():
    async def scenario(store, pool):
        who = operator()
        assert await store.create_session(digest(new_secret()), who, 3600)
        impostor = OperatorIdentity(oid=who.oid, tenant_id=uuid.uuid4(), name="Impostor", email=None, roles=who.roles)
        assert not await store.create_session(digest(new_secret()), impostor, 3600)
        assert await pool.fetchval("SELECT name FROM operators WHERE oid = $1", who.oid) == "Test Operator"

    run(scenario)
