import asyncio
import base64
import hashlib
import hmac
import json
import time

import httpx
import jwt
import pytest
from conftest import CLIENT_ID, ISSUER, OTHER_TENANT, FakeEntra, entra_settings, new_rsa_key, public_jwk

from firepoint_ground.entra import (
    FAILED_REFRESH_BACKOFF_S,
    InvalidIdTokenError,
    NonceMismatchError,
    ProviderUnavailableError,
    RefreshingDocument,
    identity_from_claims,
    map_roles,
    pkce_challenge,
)
from firepoint_ground.settings import Settings

NONCE = "expected-nonce-value"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def validate(fake: FakeEntra, token: str, nonce: str = NONCE, clock=time.monotonic):
    async def run():
        client = fake.client(entra_settings(), clock=clock)
        try:
            return await client.validate_id_token(token, nonce=nonce)
        finally:
            await client.aclose()

    return asyncio.run(run())


@pytest.fixture
def fake() -> FakeEntra:
    return FakeEntra(nonce=NONCE)


def test_pkce_challenge_is_rfc7636_s256():
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    assert pkce_challenge(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    assert pkce_challenge(verifier) == base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def test_valid_id_token(fake):
    claims = validate(fake, fake.mint())
    assert claims["oid"] and claims["aud"] == CLIENT_ID and claims["iss"] == ISSUER


def test_small_clock_skew_is_tolerated(fake):
    now = int(time.time())
    validate(fake, fake.mint(fake.id_token_claims(exp=now - 30, iat=now + 30, nbf=now + 30)))


@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": "another-client"},
        {"aud": [CLIENT_ID, "another-client"]},
        {"iss": "https://login.microsoftonline.com/common/v2.0"},
        {"iss": f"https://sts.windows.net/{OTHER_TENANT}/"},
        {"tid": OTHER_TENANT},
        {"tid": "not-a-guid"},
        {"oid": "not-a-guid"},
        {"exp": int(time.time()) - 600},
        {"nbf": int(time.time()) + 600},
        {"iat": int(time.time()) + 600},
        {"oid": None},
        {"tid": None},
        {"nonce": None},
        {"nbf": None},
        {"exp": None},
    ],
)
def test_invalid_claims_are_rejected(fake, overrides):
    with pytest.raises(InvalidIdTokenError):
        validate(fake, fake.mint(fake.id_token_claims(**overrides)))


def test_nonce_mismatch(fake):
    with pytest.raises(NonceMismatchError):
        validate(fake, fake.mint(), nonce="another-nonce")


def test_signature_from_another_key_is_rejected(fake):
    with pytest.raises(InvalidIdTokenError):
        validate(fake, fake.mint(key=new_rsa_key()))


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def hand_signed_hs256(claims: dict, kid: str, secret: bytes) -> str:
    signing_input = f"{b64url(json.dumps({'alg': 'HS256', 'typ': 'JWT', 'kid': kid}).encode())}.{b64url(json.dumps(claims).encode())}"
    return f"{signing_input}.{b64url(hmac.new(secret, signing_input.encode(), hashlib.sha256).digest())}"


def test_hs256_key_confusion_and_none_are_rejected(fake):
    public_jwk_as_secret = json.dumps(public_jwk(fake.key, fake.kid)).encode()
    hs = hand_signed_hs256(fake.id_token_claims(), fake.kid, public_jwk_as_secret)
    unsigned = jwt.encode(fake.id_token_claims(), None, algorithm="none", headers={"kid": fake.kid})
    for token in (hs, unsigned, "not-a-jwt"):
        with pytest.raises(InvalidIdTokenError):
            validate(fake, token)


def test_unknown_kid_refetches_once_then_rejects(fake):
    async def run():
        client = fake.client(entra_settings())
        await client.validate_id_token(fake.mint(), nonce=NONCE)
        for _ in range(3):
            with pytest.raises(InvalidIdTokenError):
                await client.validate_id_token(fake.mint(kid="rotated-kid"), nonce=NONCE)
        await client.aclose()

    asyncio.run(run())
    assert fake.calls.count("jwks") == 1


def test_rotated_key_is_picked_up_after_refetch_interval(fake):
    clock = Clock()
    rotated = new_rsa_key()

    async def run():
        client = fake.client(entra_settings(), clock=clock)
        await client.validate_id_token(fake.mint(), nonce=NONCE)
        fake.jwks_override = {"keys": [public_jwk(fake.key, fake.kid), public_jwk(rotated, "kid-2")]}
        clock.now += 31
        await client.validate_id_token(fake.mint(key=rotated, kid="kid-2"), nonce=NONCE)
        await client.aclose()

    asyncio.run(run())
    assert fake.calls.count("jwks") == 2


def test_jwks_without_rsa_signing_keys_is_unusable(fake):
    fake.jwks_override = {"keys": [{"kty": "oct", "k": "c2VjcmV0", "kid": fake.kid}, {**public_jwk(fake.key, fake.kid), "use": "enc"}]}
    with pytest.raises(ProviderUnavailableError):
        validate(fake, fake.mint())


def test_oversized_jwks_is_refused(fake):
    fake.jwks_override = {"keys": [public_jwk(fake.key, fake.kid)], "padding": "x" * (70 * 1024)}
    with pytest.raises(ProviderUnavailableError):
        validate(fake, fake.mint())


def test_oversized_chunked_jwks_without_length_is_refused(fake):
    fake.jwks_chunked = True
    fake.jwks_override = {"keys": [public_jwk(fake.key, fake.kid)], "padding": "x" * (70 * 1024)}
    with pytest.raises(ProviderUnavailableError):
        validate(fake, fake.mint())


def test_chunked_jwks_within_cap_is_accepted(fake):
    fake.jwks_chunked = True
    assert validate(fake, fake.mint())["tid"]


def test_jwks_timeout_is_retried_once_then_fails(fake):
    fake.jwks_error = httpx.ReadTimeout("slow")
    with pytest.raises(ProviderUnavailableError):
        validate(fake, fake.mint())
    assert fake.calls.count("jwks") == 2


def test_discovery_for_another_issuer_is_refused(fake):
    original = fake.discovery

    def foreign():
        return {**original(), "issuer": "https://login.microsoftonline.com/common/v2.0"}

    fake.discovery = foreign
    with pytest.raises(ProviderUnavailableError):
        validate(fake, fake.mint())


def test_document_refreshes_ahead_in_background():
    clock, loads = Clock(), []

    async def load():
        loads.append(clock.now)
        return len(loads)

    async def run():
        doc = RefreshingDocument("t", load, ttl_s=100, refresh_ahead_s=10, max_stale_s=1000, clock=clock)
        assert await doc.get() == 1
        clock.now += 95
        assert await doc.get() == 1
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert await doc.get() == 2

    asyncio.run(run())
    assert len(loads) == 2


def test_document_serves_last_good_value_during_outage():
    clock, state = Clock(), {"up": True, "attempts": 0}

    async def load():
        state["attempts"] += 1
        if not state["up"]:
            raise ProviderUnavailableError("down")
        return "keys-v1"

    async def run():
        doc = RefreshingDocument("t", load, ttl_s=100, refresh_ahead_s=10, max_stale_s=1000, clock=clock)
        assert await doc.get() == "keys-v1"
        state["up"] = False
        clock.now += 200
        assert await doc.get() == "keys-v1"
        assert await doc.get() == "keys-v1"
        assert state["attempts"] == 2
        clock.now += FAILED_REFRESH_BACKOFF_S + 1
        assert await doc.get() == "keys-v1"
        assert state["attempts"] == 3
        clock.now += 1000
        with pytest.raises(ProviderUnavailableError):
            await doc.get()

    asyncio.run(run())


def test_failed_background_refresh_backs_off():
    clock, state = Clock(), {"attempts": 0}

    async def load():
        state["attempts"] += 1
        if state["attempts"] > 1:
            raise ProviderUnavailableError("down")
        return "keys-v1"

    async def run():
        doc = RefreshingDocument("t", load, ttl_s=100, refresh_ahead_s=50, max_stale_s=1000, clock=clock)
        await doc.get()
        clock.now += 60
        for _ in range(5):
            assert await doc.get() == "keys-v1"
            await asyncio.sleep(0)
        assert state["attempts"] == 2

    asyncio.run(run())


def test_concurrent_cold_load_failure_is_shared():
    attempts = []

    async def load():
        attempts.append(1)
        await asyncio.sleep(0.01)
        raise ProviderUnavailableError("down")

    async def run():
        doc = RefreshingDocument("t", load, ttl_s=100, refresh_ahead_s=10, max_stale_s=1000)
        results = await asyncio.gather(*(doc.get() for _ in range(10)), return_exceptions=True)
        assert all(isinstance(r, ProviderUnavailableError) for r in results)

    asyncio.run(run())
    assert len(attempts) == 1


def test_concurrent_cold_loads_are_coalesced():
    loads = []

    async def load():
        loads.append(1)
        await asyncio.sleep(0.01)
        return "value"

    async def run():
        doc = RefreshingDocument("t", load, ttl_s=100, refresh_ahead_s=10, max_stale_s=1000)
        assert await asyncio.gather(*(doc.get() for _ in range(20))) == ["value"] * 20

    asyncio.run(run())
    assert len(loads) == 1


@pytest.mark.parametrize(
    ("roles", "expected"),
    [
        (["Operator"], {"reader", "writer"}),
        (["Viewer"], {"reader"}),
        (["Viewer", "Operator"], {"reader", "writer"}),
        ([], set()),
        (None, set()),
        ("Operator", set()),
        (["operator"], set()),
        ([42, "Unrelated"], set()),
    ],
)
def test_role_mapping(roles, expected):
    assert map_roles(roles, writer_role="Operator", reader_role="Viewer") == expected


def test_role_names_are_configurable(fake):
    s = entra_settings(entra_writer_role="FireOps.Write", entra_reader_role="FireOps.Read")
    assert identity_from_claims(fake.id_token_claims(roles=["FireOps.Read"]), s).roles == {"reader"}
    assert identity_from_claims(fake.id_token_claims(roles=["Operator"]), s).roles == set()


def test_identity_is_keyed_by_oid_and_falls_back_on_names(fake):
    who = identity_from_claims(fake.id_token_claims(name=None, email=None, preferred_username="olena@contoso.test"), entra_settings())
    assert str(who.oid) == fake.id_token_claims()["oid"]
    assert who.name == "olena@contoso.test" and who.email is None
    anonymous = identity_from_claims(fake.id_token_claims(name=None, preferred_username=None), entra_settings())
    assert anonymous.name == f"operator-{str(who.oid)[-4:]}"


@pytest.mark.parametrize(
    "overrides",
    [
        {"entra_tenant_id": "contoso.onmicrosoft.com"},
        {"entra_client_secret": ""},
        {"public_origin": ""},
        {"public_origin": "http://fire.example"},
        {"public_origin": "https://fire.example/app"},
        {"public_origin": "https://testserver:443", "entra_redirect_uri": "https://testserver:443/api/v1/auth/callback"},
        {"entra_redirect_uri": "https://other.example/api/v1/auth/callback"},
        {"session_idle_ttl_s": 7200, "session_ttl_s": 3600},
        {"dev_insecure_cookies": True},
        {"entra_client_id": ""},
    ],
)
def test_settings_refuse_unsafe_entra_config(overrides):
    with pytest.raises(ValueError):
        entra_settings(**overrides)


def test_entra_is_off_without_tenant_and_client():
    s = Settings(_env_file=None)
    assert not s.entra_enabled and s.operators() == {}


def test_dev_flag_allows_plain_http_localhost_only():
    origin = "http://localhost:5173"
    assert entra_settings(public_origin=origin, entra_redirect_uri=f"{origin}/api/v1/auth/callback", dev_insecure_cookies=True).entra_enabled
    with pytest.raises(ValueError):
        entra_settings(public_origin=origin, entra_redirect_uri=f"{origin}/api/v1/auth/callback")
