from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass

import asyncpg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, Request, status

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
    kind: str
    name: str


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
    def __init__(self, tokens: dict[str, str], public_read: bool):
        self._tokens = tokens
        self.public_read = public_read

    def _match(self, token: str | None) -> str | None:
        if not token:
            return None
        for known, name in self._tokens.items():
            if hmac.compare_digest(known.encode(), token.encode()):
                return name
        return None

    def require(self, request: Request, *, write: bool) -> Principal:
        token = _bearer(request) or request.query_params.get("access_token")
        name = self._match(token)
        if name:
            return Principal("operator", name)
        if not write and self.public_read:
            return Principal("anonymous", "public")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "operator token required", headers={"WWW-Authenticate": "Bearer"})


bearer = _bearer
