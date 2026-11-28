from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from typing import Protocol

import asyncpg

READER = "reader"
WRITER = "writer"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
PENDING_TTL_S = 600
SESSION_TOUCH_AFTER_S = 60


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


@dataclass(frozen=True)
class CookieNames:
    session: str
    login: str
    secure: bool

    @classmethod
    def for_settings(cls, dev_insecure: bool) -> CookieNames:
        if dev_insecure:
            return cls(session="fp_session", login="fp_login", secure=False)
        return cls(session="__Host-fp_session", login="__Host-fp_login", secure=True)


@dataclass(frozen=True)
class PendingLogin:
    state_hash: bytes
    nonce: str
    code_verifier: str
    return_to: str


@dataclass(frozen=True)
class OperatorIdentity:
    oid: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    email: str | None
    roles: frozenset[str]


@dataclass(frozen=True)
class SessionRecord:
    oid: uuid.UUID
    name: str
    email: str | None
    roles: frozenset[str]


class SessionStore(Protocol):
    async def put_pending(self, flow_hash: bytes, pending: PendingLogin, ttl_s: int) -> None: ...

    async def take_pending(self, flow_hash: bytes, state_hash: bytes) -> PendingLogin | None: ...

    async def create_session(self, sid_hash: bytes, who: OperatorIdentity, ttl_s: int) -> bool: ...

    async def get_session(self, sid_hash: bytes, idle_ttl_s: int) -> SessionRecord | None: ...

    async def delete_session(self, sid_hash: bytes) -> bool: ...

    async def purge_expired(self, idle_ttl_s: int) -> int: ...


class PgSessionStore:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    async def put_pending(self, flow_hash: bytes, pending: PendingLogin, ttl_s: int) -> None:
        await self._pool.execute(
            """INSERT INTO auth_pending(flow_hash, state_hash, nonce, code_verifier, return_to, expires_at)
               VALUES ($1, $2, $3, $4, $5, now() + make_interval(secs => $6))""",
            flow_hash,
            pending.state_hash,
            pending.nonce,
            pending.code_verifier,
            pending.return_to,
            ttl_s,
        )

    async def take_pending(self, flow_hash: bytes, state_hash: bytes) -> PendingLogin | None:
        row = await self._pool.fetchrow(
            """DELETE FROM auth_pending WHERE flow_hash = $1 AND state_hash = $2
               RETURNING state_hash, nonce, code_verifier, return_to, expires_at > now() AS live""",
            flow_hash,
            state_hash,
        )
        if row is None or not row["live"]:
            return None
        return PendingLogin(bytes(row["state_hash"]), row["nonce"], row["code_verifier"], row["return_to"])

    async def create_session(self, sid_hash: bytes, who: OperatorIdentity, ttl_s: int) -> bool:
        async with self._pool.acquire() as conn, conn.transaction():
            disabled = await conn.fetchval(
                """INSERT INTO operators(oid, tenant_id, name, email) VALUES ($1, $2, $3, $4)
                   ON CONFLICT (oid) DO UPDATE SET name = EXCLUDED.name, email = EXCLUDED.email, last_login_at = now()
                   WHERE operators.tenant_id = EXCLUDED.tenant_id
                   RETURNING disabled_at IS NOT NULL""",
                who.oid,
                who.tenant_id,
                who.name,
                who.email,
            )
            if disabled is not False:
                return False
            await conn.execute(
                "INSERT INTO auth_sessions(id_hash, oid, roles, expires_at) VALUES ($1, $2, $3, now() + make_interval(secs => $4))",
                sid_hash,
                who.oid,
                sorted(who.roles),
                ttl_s,
            )
        return True

    async def get_session(self, sid_hash: bytes, idle_ttl_s: int) -> SessionRecord | None:
        row = await self._pool.fetchrow(
            """SELECT o.oid, o.name, o.email, s.roles, s.last_seen_at < now() - make_interval(secs => $3) AS stale
                 FROM auth_sessions s JOIN operators o USING (oid)
                WHERE s.id_hash = $1 AND s.expires_at > now() AND s.last_seen_at > now() - make_interval(secs => $2)
                  AND o.disabled_at IS NULL""",
            sid_hash,
            idle_ttl_s,
            SESSION_TOUCH_AFTER_S,
        )
        if row is None:
            return None
        if row["stale"]:
            await self._pool.execute("UPDATE auth_sessions SET last_seen_at = now() WHERE id_hash = $1", sid_hash)
        return SessionRecord(row["oid"], row["name"], row["email"], frozenset(row["roles"]))

    async def delete_session(self, sid_hash: bytes) -> bool:
        return await self._pool.fetchval("WITH d AS (DELETE FROM auth_sessions WHERE id_hash = $1 RETURNING 1) SELECT count(*) FROM d", sid_hash) > 0

    async def purge_expired(self, idle_ttl_s: int) -> int:
        async with self._pool.acquire() as conn:
            pending = await conn.fetchval("WITH d AS (DELETE FROM auth_pending WHERE expires_at <= now() RETURNING 1) SELECT count(*) FROM d")
            sessions = await conn.fetchval(
                """WITH d AS (DELETE FROM auth_sessions
                               WHERE expires_at <= now() OR last_seen_at <= now() - make_interval(secs => $1) RETURNING 1)
                   SELECT count(*) FROM d""",
                idle_ttl_s,
            )
        return pending + sessions
