from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import Literal

import asyncpg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, Request, status
from prometheus_client import Counter

from .sessions import READER, SAFE_METHODS, WRITER, CookieNames, SessionStore, digest

log = logging.getLogger(__name__)
CSRF_REJECTED = Counter("fp_auth_csrf_rejected_total", "Cookie-authenticated unsafe requests refused", ["reason"])
STATIC_TOKEN_ROLES = frozenset({READER, WRITER})

_ph = PasswordHasher()
_CACHE_TTL_S = 300.0
_CACHE_MAX = 10_000


def new_token() -> str:
    return "fpd_" + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return _ph.hash(token)


def _bearer(request: Request) -> str | None:
    h = request.headers.get("authorization", "")
    scheme, _, tok = h.partition(" ")
    return tok.strip() if scheme.lower() == "bearer" and tok.strip() else None


@dataclass(frozen=True)
class Principal:
    kind: Literal["device", "operator", "anonymous"]
    name: str
    via: Literal["entra", "token"] | None = None
    email: str | None = None
    roles: frozenset[str] = field(default_factory=frozenset)


def csrf_violation(request: Request, public_origin: str) -> str | None:
    if request.headers.get("x-requested-with") != "fetch":
        return "missing_x_requested_with"
    origin = request.headers.get("origin")
    fetch_site = request.headers.get("sec-fetch-site")
    if origin is None and fetch_site is None:
        return "no_origin"
    if origin is not None and (not public_origin or origin.lower() != public_origin):
        return "origin_mismatch"
    if fetch_site is not None and fetch_site != "same-origin":
        return "cross_site"
    return None


class DeviceAuth:
    def __init__(self) -> None:
        self._ok: dict[str, float] = {}

    def _ck(self, device_id: str, token: str) -> str:
        return hashlib.sha256(f"{device_id}\0{token}".encode()).hexdigest()

    async def verify(self, conn: asyncpg.Connection, device_id: str, token: str | None) -> Principal:
        if not token:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token", headers={"WWW-Authenticate": "Bearer"})
        row = await conn.fetchrow("SELECT token_hash, revoked_at FROM devices WHERE device_id = $1", device_id)
        if row is None or row["revoked_at"] is not None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "unknown or revoked device")
        ck = self._ck(device_id, token)
        exp = self._ok.get(ck)
        if exp is None or exp < time.monotonic():
            try:
                await asyncio.to_thread(_ph.verify, row["token_hash"], token)
            except (VerificationError, InvalidHashError) as e:
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token") from e
            if len(self._ok) >= _CACHE_MAX:
                self._ok.clear()
            self._ok[ck] = time.monotonic() + _CACHE_TTL_S
        return Principal("device", device_id)


class OperatorAuth:
    def __init__(self, tokens: dict[str, str], public_read: bool, *, cookies: CookieNames, public_origin: str, idle_ttl_s: int):
        self._tokens = tokens
        self.public_read = public_read
        self.cookies = cookies
        self.public_origin = public_origin
        self.idle_ttl_s = idle_ttl_s
        self.sessions: SessionStore | None = None

    def _match(self, token: str | None) -> str | None:
        if not token:
            return None
        for known, name in self._tokens.items():
            if hmac.compare_digest(known.encode(), token.encode()):
                return name
        return None

    async def _session_principal(self, request: Request) -> Principal | None:
        sid = request.cookies.get(self.cookies.session)
        if self.sessions is None or not sid:
            return None
        record = await self.sessions.get_session(digest(sid), self.idle_ttl_s)
        if record is None:
            return None
        if request.method not in SAFE_METHODS:
            reason = csrf_violation(request, self.public_origin)
            if reason:
                CSRF_REJECTED.labels(reason).inc()
                log.warning("cross-site request refused", extra={"reason": reason, "path": request.url.path, "oid_tail": str(record.oid)[-4:]})
                raise HTTPException(status.HTTP_403_FORBIDDEN, "cross-site request refused")
        return Principal("operator", record.name, via="entra", email=record.email, roles=record.roles)

    async def require(self, request: Request, *, write: bool) -> Principal:
        token = _bearer(request) or request.query_params.get("access_token")
        name = self._match(token)
        if name:
            return Principal("operator", name, via="token", roles=STATIC_TOKEN_ROLES)
        who = await self._session_principal(request)
        if who is not None:
            if write and WRITER not in who.roles:
                raise HTTPException(status.HTTP_403_FORBIDDEN, "operator role required")
            return who
        if not write and self.public_read:
            return Principal("anonymous", "public")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "operator sign-in required", headers={"WWW-Authenticate": "Bearer"})


bearer = _bearer
