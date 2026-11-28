import asyncio
import uuid

import pytest
from conftest import CLIENT_ID, ISSUER, OTHER_TENANT, TENANT, FakeEntra, entra_settings, public_jwk

from firepoint_ground.entra import InvalidIdTokenError, ProviderUnavailableError, TenantNotAllowedError, identity_from_claims

NONCE = "expected-nonce-value"
PERSONAL_TENANT = "9188040d-6c67-4c5b-b112-36a304b66dad"
THIRD_TENANT = "5a4b3c2d-1e0f-4a9b-8c7d-6e5f4a3b2c1d"


def issuer_of(tenant: str) -> str:
    return f"https://login.microsoftonline.com/{tenant}/v2.0"


def validate(fake: FakeEntra, token: str, **settings):
    async def run():
        client = fake.client(entra_settings(**({"entra_external_tenants": "*"} | settings)))
        try:
            return await client.validate_id_token(token, nonce=NONCE)
        finally:
            await client.aclose()

    return asyncio.run(run())


@pytest.fixture
def fake() -> FakeEntra:
    return FakeEntra(nonce=NONCE, multi_tenant=True)


def external_claims(fake: FakeEntra, tenant: str = OTHER_TENANT, **overrides) -> dict:
    return fake.id_token_claims(tid=tenant, iss=issuer_of(tenant), **overrides)


def test_discovery_uses_the_organizations_endpoint(fake):
    validate(fake, fake.mint())
    assert fake.paths[0] == "/organizations/v2.0/.well-known/openid-configuration"
    assert "/organizations/discovery/v2.0/keys" in fake.paths


def test_home_tenant_token_keeps_its_app_roles(fake):
    claims = validate(fake, fake.mint())
    assert claims["iss"] == ISSUER
    assert identity_from_claims(claims, entra_settings(entra_external_tenants="*")).roles == {"reader", "writer"}


def test_external_tenant_token_is_accepted_with_the_configured_role(fake):
    claims = validate(fake, fake.mint(external_claims(fake)))
    assert claims["tid"] == OTHER_TENANT
    assert identity_from_claims(claims, entra_settings(entra_external_tenants="*")).roles == {"reader"}
    writer = entra_settings(entra_external_tenants="*", entra_external_role="writer")
    assert identity_from_claims(claims, writer).roles == {"reader", "writer"}


def test_external_tenant_admin_cannot_grant_operator_through_app_roles(fake):
    claims = validate(fake, fake.mint(external_claims(fake, roles=["Operator"])))
    assert identity_from_claims(claims, entra_settings(entra_external_tenants="*")).roles == {"reader"}


def test_issuer_must_name_the_token_tenant(fake):
    with pytest.raises(InvalidIdTokenError):
        validate(fake, fake.mint(fake.id_token_claims(tid=OTHER_TENANT, iss=ISSUER)))
    with pytest.raises(InvalidIdTokenError):
        validate(fake, fake.mint(fake.id_token_claims(tid=OTHER_TENANT, iss="https://login.microsoftonline.com/{tenantid}/v2.0")))


def test_tenant_outside_the_allow_list_is_not_assigned(fake):
    assert validate(fake, fake.mint(external_claims(fake)), entra_external_tenants=f"{THIRD_TENANT}, {OTHER_TENANT}")["tid"] == OTHER_TENANT
    with pytest.raises(TenantNotAllowedError):
        validate(fake, fake.mint(external_claims(fake)), entra_external_tenants=THIRD_TENANT)


def test_personal_microsoft_accounts_are_refused_even_with_any_tenant(fake):
    with pytest.raises(TenantNotAllowedError):
        validate(fake, fake.mint(external_claims(fake, tenant=PERSONAL_TENANT)))


def test_key_scoped_to_one_issuer_cannot_sign_for_another_tenant(fake):
    fake.jwks_override = {"keys": [public_jwk(fake.key, fake.kid, issuer_of(THIRD_TENANT))]}
    with pytest.raises(InvalidIdTokenError, match="signing key"):
        validate(fake, fake.mint(external_claims(fake)))


def test_multi_tenant_discovery_must_return_the_issuer_template(fake):
    fake.multi_tenant = False
    with pytest.raises(ProviderUnavailableError):
        validate(fake, fake.mint())


def test_audience_is_still_this_client(fake):
    with pytest.raises(InvalidIdTokenError):
        validate(fake, fake.mint(external_claims(fake, aud="another-client")))
    assert validate(fake, fake.mint(external_claims(fake)))["aud"] == CLIENT_ID


@pytest.mark.parametrize(
    "overrides",
    [
        {"entra_authority": "https://login.microsoftonline.com/organizations/v2.0"},
        {"entra_external_tenants": "contoso.onmicrosoft.com"},
        {"entra_external_tenants": PERSONAL_TENANT},
        {"entra_external_role": "admin"},
    ],
)
def test_settings_refuse_bad_multi_tenant_config(overrides):
    with pytest.raises(ValueError):
        entra_settings(**overrides)


def test_single_tenant_stays_the_default():
    s = entra_settings()
    assert not s.entra_multi_tenant
    assert s.tenant_allowed(uuid.UUID(TENANT)) and not s.tenant_allowed(uuid.UUID(OTHER_TENANT))
