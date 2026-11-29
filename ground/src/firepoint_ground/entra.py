from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import quote, urlencode, urlsplit

import httpx
import jwt

from .sessions import READER, WRITER, OperatorIdentity
from .settings import Settings

log = logging.getLogger(__name__)

BASE_SCOPES = ("openid", "profile", "email", "offline_access")
ID_TOKEN_ALGORITHM = "RS256"
ID_TOKEN_LEEWAY_S = 60
ID_TOKEN_REQUIRED_CLAIMS = ["exp", "iat", "nbf", "iss", "aud", "sub", "oid", "tid", "nonce"]
SIGN_OUT_PATH = "/sign-in"
TENANT_PLACEHOLDER = "{tenantid}"
MULTI_TENANT_SEGMENT = "organizations"

DOCUMENT_TIMEOUT = httpx.Timeout(2.0)
TOKEN_TIMEOUT = httpx.Timeout(5.0, connect=2.0)
DOCUMENT_MAX_BYTES = 64 * 1024
TOKEN_MAX_BYTES = 256 * 1024
MISSING_KID_REFETCH_INTERVAL_S = 30.0
FAILED_REFRESH_BACKOFF_S = 30.0


class SignInError(Exception):
    code: Literal["server_error", "not_assigned", "state_mismatch"] = "server_error"


class ProviderUnavailableError(SignInError):
    pass


class TokenRejectedError(SignInError):
    pass


class InvalidIdTokenError(SignInError):
    pass


class TenantNotAllowedError(InvalidIdTokenError):
    code = "not_assigned"


class NonceMismatchError(SignInError):
    code = "state_mismatch"


@dataclass(frozen=True)
class SigningKey:
    jwk: jwt.PyJWK
    issuer: str | None


@dataclass(frozen=True)
class ProviderMetadata:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    end_session_endpoint: str | None
    jwks_uri: str


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def map_roles(app_roles: object, *, writer_role: str, reader_role: str) -> frozenset[str]:
    names = {r for r in app_roles if isinstance(r, str)} if isinstance(app_roles, list) else set()
    if writer_role in names:
        return frozenset({READER, WRITER})
    if reader_role in names:
        return frozenset({READER})
    return frozenset()


def roles_for(claims: dict[str, Any], settings: Settings) -> frozenset[str]:
    if uuid.UUID(str(claims["tid"])) == uuid.UUID(settings.entra_tenant_id):
        return map_roles(claims.get("roles"), writer_role=settings.entra_writer_role, reader_role=settings.entra_reader_role)
    return frozenset({READER, WRITER}) if settings.entra_external_role == WRITER else frozenset({READER})


def identity_from_claims(claims: dict[str, Any], settings: Settings) -> OperatorIdentity:
    oid = uuid.UUID(str(claims["oid"]))
    email = claims.get("email")
    name = next((v.strip() for v in (claims.get("name"), claims.get("preferred_username")) if isinstance(v, str) and v.strip()), None)
    return OperatorIdentity(
        oid=oid,
        tenant_id=uuid.UUID(str(claims["tid"])),
        name=(name or f"operator-{str(oid)[-4:]}")[:200],
        email=email[:320] if isinstance(email, str) and email else None,
        roles=roles_for(claims, settings),
    )


async def _read_capped(response: httpx.Response, max_bytes: int) -> bytes:
    declared = response.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise ProviderUnavailableError(f"response larger than {max_bytes} bytes")
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > max_bytes:
            raise ProviderUnavailableError(f"response larger than {max_bytes} bytes")
    return bytes(body)


def _json_object(body: bytes) -> dict[str, Any]:
    try:
        doc = json.loads(body)
    except (ValueError, RecursionError) as e:
        raise ProviderUnavailableError("response is not JSON") from e
    if not isinstance(doc, dict):
        raise ProviderUnavailableError("response is not a JSON object")
    return doc


class RefreshingDocument[T]:
    def __init__(
        self,
        name: str,
        load: Callable[[], Awaitable[T]],
        *,
        ttl_s: float,
        refresh_ahead_s: float,
        max_stale_s: float,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._name = name
        self._load = load
        self._ttl_s = ttl_s
        self._refresh_ahead_s = refresh_ahead_s
        self._max_stale_s = max_stale_s
        self._clock = clock
        self._value: T | None = None
        self._fetched_at = 0.0
        self._failed_at: float | None = None
        self._lock = asyncio.Lock()
        self._background: asyncio.Task | None = None

    def _age(self) -> float:
        return self._clock() - self._fetched_at

    def _failed_recently(self) -> bool:
        return self._failed_at is not None and self._clock() - self._failed_at < FAILED_REFRESH_BACKOFF_S

    async def get(self) -> T:
        if self._value is None:
            return await self.refresh()
        age = self._age()
        if age >= self._ttl_s:
            return await self._refresh_or_stale(age)
        due = age >= self._ttl_s - self._refresh_ahead_s and not self._failed_recently()
        if due and (self._background is None or self._background.done()):
            self._background = asyncio.create_task(self._refresh_quietly(), name=f"refresh-{self._name}")
        return self._value

    async def refresh(self, *, unless_younger_than_s: float = 0.0) -> T:
        started = self._clock()
        async with self._lock:
            if self._value is not None and (self._fetched_at >= started or self._age() < unless_younger_than_s):
                return self._value
            if self._failed_at is not None and self._failed_at >= started:
                raise ProviderUnavailableError(f"{self._name} refresh failed moments ago")
            try:
                value = await self._load()
            except ProviderUnavailableError:
                self._failed_at = self._clock()
                raise
            self._value, self._fetched_at, self._failed_at = value, self._clock(), None
            return value

    async def _refresh_or_stale(self, age: float) -> T:
        stale = self._value
        if stale is None:
            return await self.refresh()
        if self._failed_recently() and age < self._max_stale_s:
            return stale
        try:
            return await self.refresh()
        except ProviderUnavailableError as e:
            if age >= self._max_stale_s:
                raise
            log.warning("serving last good document", extra={"document": self._name, "age_s": round(age), "error": str(e)})
            return stale

    async def _refresh_quietly(self) -> None:
        try:
            await self.refresh()
        except ProviderUnavailableError as e:
            log.warning("background refresh failed", extra={"document": self._name, "error": str(e)})
        except Exception:
            log.exception("background refresh crashed", extra={"document": self._name})


class EntraClient:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None, clock: Callable[[], float] = time.monotonic):
        self._s = settings
        self._http = http or httpx.AsyncClient(follow_redirects=False, headers={"accept": "application/json", "user-agent": "firepoint-ground"})
        segment = MULTI_TENANT_SEGMENT if settings.entra_multi_tenant else settings.entra_tenant_id
        self._discovery_url = f"{settings.entra_authority}/{segment}/v2.0/.well-known/openid-configuration"
        tenant = TENANT_PLACEHOLDER if settings.entra_multi_tenant else settings.entra_tenant_id
        self._expected_issuer = f"{settings.entra_authority}/{tenant}/v2.0"
        self._metadata = RefreshingDocument(
            "entra-metadata", self._load_metadata, ttl_s=24 * 3600, refresh_ahead_s=3600, max_stale_s=7 * 24 * 3600, clock=clock
        )
        self._jwks = RefreshingDocument("entra-jwks", self._load_jwks, ttl_s=3600, refresh_ahead_s=300, max_stale_s=24 * 3600, clock=clock)

    @property
    def scope(self) -> str:
        return " ".join((*BASE_SCOPES, self._s.entra_api_scope) if self._s.entra_api_scope else BASE_SCOPES)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _fetch_document(self, url: str) -> dict[str, Any]:
        async with self._http.stream("GET", url, timeout=DOCUMENT_TIMEOUT) as r:
            if r.status_code != 200:
                raise ProviderUnavailableError(f"HTTP {r.status_code} from {urlsplit(url).path}")
            return _json_object(await _read_capped(r, DOCUMENT_MAX_BYTES))

    async def _get_document(self, url: str) -> dict[str, Any]:
        try:
            try:
                return await self._fetch_document(url)
            except httpx.TransportError:
                return await self._fetch_document(url)
        except httpx.HTTPError as e:
            raise ProviderUnavailableError(f"{type(e).__name__} fetching {urlsplit(url).path}") from e

    async def _load_metadata(self) -> ProviderMetadata:
        doc = await self._get_document(self._discovery_url)
        if doc.get("issuer") != self._expected_issuer:
            raise ProviderUnavailableError("discovery issuer does not match the configured tenant")
        endpoints = {k: doc.get(k) for k in ("authorization_endpoint", "token_endpoint", "jwks_uri", "end_session_endpoint")}
        for key, value in endpoints.items():
            if value is None and key == "end_session_endpoint":
                continue
            if not isinstance(value, str) or not value.startswith("https://"):
                raise ProviderUnavailableError(f"discovery {key} is not an https URL")
        authorization, token, jwks, sign_out = (endpoints[k] for k in ("authorization_endpoint", "token_endpoint", "jwks_uri", "end_session_endpoint"))
        assert isinstance(authorization, str) and isinstance(token, str) and isinstance(jwks, str)
        assert sign_out is None or isinstance(sign_out, str)
        return ProviderMetadata(
            issuer=self._expected_issuer, authorization_endpoint=authorization, token_endpoint=token, jwks_uri=jwks, end_session_endpoint=sign_out
        )

    async def _load_jwks(self) -> dict[str, SigningKey]:
        metadata = await self._metadata.get()
        doc = await self._get_document(metadata.jwks_uri)
        keys: dict[str, SigningKey] = {}
        for raw in doc.get("keys") or []:
            if not isinstance(raw, dict) or raw.get("kty") != "RSA" or raw.get("use", "sig") != "sig" or not isinstance(raw.get("kid"), str):
                continue
            try:
                issuer = raw.get("issuer")
                keys[raw["kid"]] = SigningKey(jwt.PyJWK(raw, algorithm=ID_TOKEN_ALGORITHM), issuer if isinstance(issuer, str) else None)
            except jwt.PyJWTError:
                continue
        if not keys:
            raise ProviderUnavailableError("JWKS has no usable RS256 signing keys")
        return keys

    async def _signing_key(self, kid: str) -> SigningKey:
        keys = await self._jwks.get()
        if kid not in keys:
            keys = await self._jwks.refresh(unless_younger_than_s=MISSING_KID_REFETCH_INTERVAL_S)
        if kid not in keys:
            raise InvalidIdTokenError("unknown signing key")
        return keys[kid]

    async def authorize_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        metadata = await self._metadata.get()
        query = urlencode(
            {
                "client_id": self._s.entra_client_id,
                "response_type": "code",
                "redirect_uri": self._s.entra_redirect_uri,
                "response_mode": "query",
                "scope": self.scope,
                "state": state,
                "nonce": nonce,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            },
            quote_via=quote,
        )
        return f"{metadata.authorization_endpoint}?{query}"

    async def end_session_url(self) -> str:
        post_logout = f"{self._s.public_origin}{SIGN_OUT_PATH}"
        try:
            metadata = await self._metadata.get()
        except ProviderUnavailableError as e:
            log.warning("end_session_endpoint unavailable, local sign-out only", extra={"error": str(e)})
            return SIGN_OUT_PATH
        if not metadata.end_session_endpoint:
            return SIGN_OUT_PATH
        query = urlencode({"post_logout_redirect_uri": post_logout, "client_id": self._s.entra_client_id}, quote_via=quote)
        return f"{metadata.end_session_endpoint}?{query}"

    async def redeem_code(self, code: str, code_verifier: str) -> str:
        metadata = await self._metadata.get()
        form = {
            "grant_type": "authorization_code",
            "client_id": self._s.entra_client_id,
            "client_secret": self._s.entra_client_secret.get_secret_value(),
            "code": code,
            "redirect_uri": self._s.entra_redirect_uri,
            "code_verifier": code_verifier,
        }
        try:
            async with self._http.stream("POST", metadata.token_endpoint, data=form, timeout=TOKEN_TIMEOUT) as r:
                body = await _read_capped(r, TOKEN_MAX_BYTES)
                status_code = r.status_code
        except httpx.HTTPError as e:
            raise ProviderUnavailableError(f"{type(e).__name__} calling the token endpoint") from e
        if status_code != 200:
            raise TokenRejectedError(_token_error_summary(status_code, body))
        id_token = _json_object(body).get("id_token")
        if not isinstance(id_token, str) or not id_token:
            raise TokenRejectedError("token response has no id_token")
        return id_token

    async def validate_id_token(self, id_token: str, *, nonce: str) -> dict[str, Any]:
        try:
            header = jwt.get_unverified_header(id_token)
        except jwt.PyJWTError as e:
            raise InvalidIdTokenError(f"malformed header: {type(e).__name__}") from e
        if header.get("alg") != ID_TOKEN_ALGORITHM:
            raise InvalidIdTokenError("algorithm is not RS256")
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise InvalidIdTokenError("no kid in header")
        tid = _claimed_tenant(id_token)
        if not self._s.tenant_allowed(tid):
            raise TenantNotAllowedError("tid is not an allowed tenant")
        key = await self._signing_key(kid)
        metadata = await self._metadata.get()
        expected_issuer = metadata.issuer.replace(TENANT_PLACEHOLDER, str(tid))
        if key.issuer is not None and key.issuer.replace(TENANT_PLACEHOLDER, str(tid)) != expected_issuer:
            raise InvalidIdTokenError("signing key is not scoped to the token issuer")
        try:
            claims = jwt.decode(
                id_token,
                key.jwk,
                algorithms=[ID_TOKEN_ALGORITHM],
                audience=self._s.entra_client_id,
                issuer=expected_issuer,
                leeway=ID_TOKEN_LEEWAY_S,
                options={"require": ID_TOKEN_REQUIRED_CLAIMS, "strict_aud": True, "enforce_minimum_key_length": True},
            )
        except jwt.PyJWTError as e:
            raise InvalidIdTokenError(type(e).__name__) from e
        if not hmac.compare_digest(str(claims["nonce"]).encode(), nonce.encode()):
            raise NonceMismatchError("nonce mismatch")
        try:
            same_tenant = uuid.UUID(str(claims["tid"])) == tid
            uuid.UUID(str(claims["oid"]))
        except ValueError as e:
            raise InvalidIdTokenError("tid or oid is not a GUID") from e
        if not same_tenant:
            raise InvalidIdTokenError("tid changed during validation")
        return claims

    async def sign_in(self, *, code: str, code_verifier: str, nonce: str) -> OperatorIdentity:
        id_token = await self.redeem_code(code, code_verifier)
        claims = await self.validate_id_token(id_token, nonce=nonce)
        return identity_from_claims(claims, self._s)


def _claimed_tenant(id_token: str) -> uuid.UUID:
    try:
        unverified = jwt.decode(id_token, options={"verify_signature": False})
        return uuid.UUID(str(unverified["tid"]))
    except (jwt.PyJWTError, KeyError, ValueError) as e:
        raise InvalidIdTokenError("tid is missing or not a GUID") from e


def _token_error_summary(status_code: int, body: bytes) -> str:
    try:
        doc = json.loads(body)
    except (ValueError, RecursionError):
        return f"HTTP {status_code}"
    if not isinstance(doc, dict):
        return f"HTTP {status_code}"
    error = doc.get("error") if isinstance(doc.get("error"), str) else "unknown"
    raw_codes = doc.get("error_codes")
    codes = raw_codes if isinstance(raw_codes, list) else []
    aadsts = ",".join(f"AADSTS{c}" for c in codes[:3] if isinstance(c, int))
    return f"HTTP {status_code} {error} {aadsts}".strip()
