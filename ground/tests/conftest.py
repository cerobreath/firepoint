from __future__ import annotations

import json
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from urllib.parse import parse_qs

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from firepoint_ground.api import create_app
from firepoint_ground.entra import EntraClient, pkce_challenge
from firepoint_ground.sessions import OperatorIdentity, PendingLogin, SessionRecord
from firepoint_ground.settings import Settings

TENANT = "0b9e6a5c-1d2e-4f30-8a41-5b6c7d8e9f01"
OTHER_TENANT = "9f8e7d6c-5b4a-4321-8fed-cba987654321"
CLIENT_ID = "3c2b1a09-8f7e-4d6c-9b5a-4e3d2c1b0a99"
OPERATOR_OID = "7a6b5c4d-3e2f-4a1b-9c8d-7e6f5a4b3c2d"
ISSUER = f"https://login.microsoftonline.com/{TENANT}/v2.0"
TEMPLATE_ISSUER = "https://login.microsoftonline.com/{tenantid}/v2.0"
ORIGIN = "https://testserver"
REDIRECT_URI = f"{ORIGIN}/api/v1/auth/callback"
CLIENT_SECRET_PLACEHOLDER = "test-client-secret-placeholder"
STATIC_TOKEN = "static-operator-token-0123456789"


def entra_settings(**overrides) -> Settings:
    values = {
        "entra_tenant_id": TENANT,
        "entra_client_id": CLIENT_ID,
        "entra_client_secret": CLIENT_SECRET_PLACEHOLDER,
        "entra_redirect_uri": REDIRECT_URI,
        "public_origin": ORIGIN,
        "operator_tokens": f"ops:{STATIC_TOKEN}",
        "public_read": True,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def new_rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def public_jwk(key: rsa.RSAPrivateKey, kid: str, issuer: str | None = None) -> dict:
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    return {**jwk, "kid": kid, "use": "sig"} | ({"issuer": issuer} if issuer else {})


@dataclass
class FakeEntra:
    key: rsa.RSAPrivateKey = field(default_factory=new_rsa_key)
    kid: str = "kid-1"
    nonce: str = ""
    code_challenge: str = ""
    claims: dict = field(default_factory=dict)
    jwks_override: dict | None = None
    token_status: int = 200
    jwks_error: Exception | None = None
    jwks_chunked: bool = False
    calls: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    multi_tenant: bool = False
    token_forms: list[dict] = field(default_factory=list)

    def discovery(self) -> dict:
        segment = "organizations" if self.multi_tenant else TENANT
        base = f"https://login.microsoftonline.com/{segment}"
        return {
            "issuer": TEMPLATE_ISSUER if self.multi_tenant else ISSUER,
            "authorization_endpoint": f"{base}/oauth2/v2.0/authorize",
            "token_endpoint": f"{base}/oauth2/v2.0/token",
            "end_session_endpoint": f"{base}/oauth2/v2.0/logout",
            "jwks_uri": f"{base}/discovery/v2.0/keys",
        }

    def id_token_claims(self, **overrides) -> dict:
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "sub": "pairwise-subject",
            "oid": OPERATOR_OID,
            "tid": TENANT,
            "nonce": self.nonce,
            "iat": now,
            "nbf": now,
            "exp": now + 3600,
            "name": "Olena Operator",
            "email": "olena@example.test",
            "roles": ["Operator"],
            "ver": "2.0",
        }
        claims.update(self.claims)
        claims.update(overrides)
        return {k: v for k, v in claims.items() if v is not None}

    def mint(self, claims: dict | None = None, *, key: rsa.RSAPrivateKey | None = None, kid: str | None = None, algorithm: str = "RS256") -> str:
        signing_key = key or self.key
        return jwt.encode(claims if claims is not None else self.id_token_claims(), signing_key, algorithm=algorithm, headers={"kid": kid or self.kid})

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.paths.append(path)
        if path.endswith("/.well-known/openid-configuration"):
            self.calls.append("discovery")
            return httpx.Response(200, json=self.discovery())
        if path.endswith("/discovery/v2.0/keys"):
            self.calls.append("jwks")
            if self.jwks_error is not None:
                raise self.jwks_error
            default_keys = {"keys": [public_jwk(self.key, self.kid, TEMPLATE_ISSUER if self.multi_tenant else None)]}
            body = json.dumps(self.jwks_override or default_keys).encode()
            if self.jwks_chunked:
                return httpx.Response(200, content=_chunks(body), headers={"content-type": "application/json"})
            return httpx.Response(200, content=body, headers={"content-type": "application/json"})
        if path.endswith("/oauth2/v2.0/token"):
            self.calls.append("token")
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            self.token_forms.append(form)
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_grant", "error_codes": [70008], "error_description": "AADSTS70008: expired"})
            pkce_ok = pkce_challenge(form.get("code_verifier", "")) == self.code_challenge
            secret_ok = form.get("client_secret") == CLIENT_SECRET_PLACEHOLDER
            if not (pkce_ok and secret_ok and form.get("redirect_uri") == REDIRECT_URI and form.get("grant_type") == "authorization_code"):
                return httpx.Response(400, json={"error": "invalid_grant", "error_codes": [50148]})
            tokens = {"id_token": self.mint(), "access_token": "opaque", "refresh_token": "opaque", "token_type": "Bearer", "expires_in": 3600}
            return httpx.Response(200, json=tokens)
        return httpx.Response(404)

    def client(self, settings: Settings, clock=time.monotonic) -> EntraClient:
        return EntraClient(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(self.handler)), clock=clock)


async def _chunks(body: bytes, size: int = 4096):
    for start in range(0, len(body), size):
        yield body[start : start + size]


class MemorySessionStore:
    def __init__(self) -> None:
        self.pending: dict[bytes, PendingLogin] = {}
        self.sessions: dict[bytes, tuple[OperatorIdentity, float]] = {}
        self.disabled: set[uuid.UUID] = set()

    async def put_pending(self, flow_hash: bytes, pending: PendingLogin, ttl_s: int) -> None:
        self.pending[flow_hash] = pending

    async def take_pending(self, flow_hash: bytes, state_hash: bytes) -> PendingLogin | None:
        found = self.pending.get(flow_hash)
        if found is None or found.state_hash != state_hash:
            return None
        return self.pending.pop(flow_hash)

    async def create_session(self, sid_hash: bytes, who: OperatorIdentity, ttl_s: int) -> bool:
        if who.oid in self.disabled:
            return False
        self.sessions[sid_hash] = (who, time.time() + ttl_s)
        return True

    async def get_session(self, sid_hash: bytes, idle_ttl_s: int) -> SessionRecord | None:
        found = self.sessions.get(sid_hash)
        if found is None or found[1] <= time.time():
            return None
        who = found[0]
        return SessionRecord(who.oid, who.name, who.email, who.roles)

    async def delete_session(self, sid_hash: bytes) -> bool:
        return self.sessions.pop(sid_hash, None) is not None

    async def purge_expired(self, idle_ttl_s: int) -> int:
        return 0


@asynccontextmanager
async def _without_infrastructure(app):
    yield


@dataclass
class Harness:
    client: TestClient
    fake: FakeEntra
    store: MemorySessionStore
    settings: Settings


def build_harness(settings: Settings) -> Harness:
    fake = FakeEntra()
    store = MemorySessionStore()
    app = create_app(settings)
    app.router.lifespan_context = _without_infrastructure
    app.state.pool = None
    if settings.entra_enabled:
        app.state.entra = fake.client(settings)
        app.state.session_store = store
        app.state.operator_auth.sessions = store
    return Harness(TestClient(app, base_url=settings.public_origin or ORIGIN, follow_redirects=False), fake, store, settings)


@pytest.fixture
def harness():
    h = build_harness(entra_settings())
    with h.client:
        yield h
