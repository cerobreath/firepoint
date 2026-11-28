import pytest
from conftest import MemorySessionStore, _without_infrastructure
from fastapi.testclient import TestClient

from firepoint_ground.api import create_app
from firepoint_ground.settings import Settings

ORIGIN = "http://localhost:5173"


def mock_settings(**overrides) -> Settings:
    values = {"public_origin": ORIGIN, "dev_insecure_cookies": True, "entra_mock": True} | overrides
    return Settings(_env_file=None, **values)


@pytest.fixture
def client():
    app = create_app(mock_settings())
    app.router.lifespan_context = _without_infrastructure
    app.state.pool = None
    store = MemorySessionStore()
    app.state.session_store = store
    app.state.operator_auth.sessions = store
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as c:
        yield c


def test_mock_reports_sign_in_available(client):
    assert client.get("/api/v1/auth/config").json() == {"entra": True}


def test_mock_login_round_trip_lands_signed_in(client):
    login = client.get("/api/v1/auth/login", params={"return_to": "/queue"})
    assert login.status_code == 302 and login.headers["location"].startswith("/api/v1/auth/callback?code=mock&state=")
    callback = client.get(login.headers["location"])
    assert callback.status_code == 302 and callback.headers["location"] == "/queue"
    me = client.get("/api/v1/whoami").json()
    assert me["name"] == "Demo Operator" and me["via"] == "entra" and me["roles"] == ["reader", "writer"]


def test_mock_logout_returns_to_sign_in(client):
    client.get(client.get("/api/v1/auth/login").headers["location"])
    headers = {"Origin": ORIGIN, "Sec-Fetch-Site": "same-origin", "X-Requested-With": "fetch"}
    assert client.post("/api/v1/auth/logout", headers=headers).json() == {"logout_url": "/sign-in"}
    assert client.get("/api/v1/whoami").status_code == 401


def test_mock_is_refused_outside_plain_http_localhost():
    with pytest.raises(ValueError, match="FP_ENTRA_MOCK"):
        Settings(_env_file=None, entra_mock=True, public_origin="https://ops.example.org")


def test_mock_is_allowed_on_a_private_lan_ip():
    assert mock_settings(public_origin="http://10.20.30.253:5173").sign_in_enabled


@pytest.mark.parametrize("origin", ["http://fire.example:5173", "http://8.8.8.8:5173", "http://10.20.30.253.nip.io:5173"])
def test_mock_is_refused_on_public_or_named_hosts(origin):
    with pytest.raises(ValueError, match="FP_DEV_INSECURE_COOKIES"):
        mock_settings(public_origin=origin)


def test_mock_is_refused_next_to_a_real_tenant():
    with pytest.raises(ValueError, match="FP_ENTRA_MOCK"):
        mock_settings(
            entra_tenant_id="11111111-2222-4333-8444-555555555555",
            entra_client_id="client",
            entra_client_secret="placeholder",
            entra_redirect_uri=f"{ORIGIN}/api/v1/auth/callback",
        )
