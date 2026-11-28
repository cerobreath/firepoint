import uuid
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from conftest import CLIENT_ID, OPERATOR_OID, ORIGIN, REDIRECT_URI, STATIC_TOKEN, Harness, build_harness, entra_settings

from firepoint_ground import api
from firepoint_ground.auth_routes import safe_return_to
from firepoint_ground.schemas import ReviewOut
from firepoint_ground.settings import Settings

CANDIDATE = "8d1f6c2e-5a4b-4c3d-9e8f-7a6b5c4d3e2f"
SAME_ORIGIN = {"Origin": ORIGIN, "Sec-Fetch-Site": "same-origin", "X-Requested-With": "fetch"}
REVIEW = {"status": "confirmed", "expected_revision": 1}


def start_login(h: Harness, return_to: str = "/queue?id=7") -> tuple[object, dict[str, str]]:
    response = h.client.get("/api/v1/auth/login", params={"return_to": return_to})
    assert response.status_code == 302
    query = {k: v[0] for k, v in parse_qs(urlsplit(response.headers["location"]).query).items()}
    h.fake.nonce = query["nonce"]
    h.fake.code_challenge = query["code_challenge"]
    return response, query


def finish_login(h: Harness, query: dict[str, str], **claims):
    h.fake.claims = claims
    return h.client.get("/api/v1/auth/callback", params={"code": "authorization-code", "state": query["state"]})


def sign_in(h: Harness, **claims):
    _, query = start_login(h)
    return finish_login(h, query, **claims)


def set_cookies(response) -> dict[str, str]:
    return {line.split("=", 1)[0]: line for line in response.headers.get_list("set-cookie")}


def assert_failed(response, code: str) -> None:
    assert response.status_code == 302
    assert response.headers["location"] == f"/sign-in?error={code}"
    assert "__Host-fp_session" not in live_cookie_names(response)


def live_cookie_names(response) -> set[str]:
    return {name for name, line in set_cookies(response).items() if "Max-Age=0" not in line and "expires=Thu, 01 Jan 1970" not in line}


def test_config_reports_entra(harness):
    assert harness.client.get("/api/v1/auth/config").json() == {"entra": True}


def test_config_without_entra():
    h = build_harness(Settings(_env_file=None))
    assert h.client.get("/api/v1/auth/config").json() == {"entra": False}
    assert h.client.get("/api/v1/auth/login").status_code == 404
    assert h.client.post("/api/v1/auth/logout").json() == {"logout_url": "/sign-in"}


def test_login_redirects_with_pkce_state_nonce(harness):
    response, query = start_login(harness)
    location = urlsplit(response.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}".endswith("/oauth2/v2.0/authorize")
    assert query["client_id"] == CLIENT_ID
    assert query["response_type"] == "code"
    assert query["response_mode"] == "query"
    assert query["redirect_uri"] == REDIRECT_URI
    assert query["scope"] == "openid profile email offline_access"
    assert query["code_challenge_method"] == "S256"
    assert len(query["code_challenge"]) == 43
    assert len(query["state"]) >= 43 and len(query["nonce"]) >= 43 and query["state"] != query["nonce"]
    cookie = set_cookies(response)["__Host-fp_login"]
    for flag in ("HttpOnly", "Secure", "Path=/", "SameSite=lax", "Max-Age=600"):
        assert flag in cookie
    assert "Domain" not in cookie
    assert response.headers["cache-control"] == "no-store"


def test_each_login_gets_fresh_state(harness):
    _, first = start_login(harness)
    _, second = start_login(harness)
    assert first["state"] != second["state"] and first["nonce"] != second["nonce"] and first["code_challenge"] != second["code_challenge"]


def test_api_scope_is_appended():
    h = build_harness(entra_settings(entra_api_scope="api://firepoint/Operate"))
    _, query = start_login(h)
    assert query["scope"] == "openid profile email offline_access api://firepoint/Operate"


def test_callback_creates_session_and_returns_to_path(harness):
    response = sign_in(harness)
    assert response.status_code == 302
    assert response.headers["location"] == "/queue?id=7"
    cookies = set_cookies(response)
    session = cookies["__Host-fp_session"]
    for flag in ("HttpOnly", "Secure", "Path=/", "SameSite=lax", f"Max-Age={harness.settings.session_ttl_s}"):
        assert flag in session
    assert "Max-Age=0" in cookies["__Host-fp_login"] or "01 Jan 1970" in cookies["__Host-fp_login"]
    assert len(harness.store.sessions) == 1
    raw_sid = session.split("=", 1)[1].split(";", 1)[0]
    assert raw_sid.encode() not in b"".join(harness.store.sessions)
    form = harness.fake.token_forms[-1]
    assert form["client_secret"] and form["code_verifier"] and form["code"] == "authorization-code"


def test_whoami_for_entra_operator(harness):
    sign_in(harness)
    body = harness.client.get("/api/v1/whoami").json()
    assert body["name"] == "Olena Operator"
    assert body["email"] == "olena@example.test"
    assert body["roles"] == ["reader", "writer"]
    assert body["via"] == "entra"
    assert body["can_review"] is True


def test_viewer_role_reads_but_cannot_review(harness):
    sign_in(harness, roles=["Viewer"])
    body = harness.client.get("/api/v1/whoami").json()
    assert body["roles"] == ["reader"] and body["can_review"] is False
    response = harness.client.post(f"/api/v1/candidates/{CANDIDATE}/review", json=REVIEW, headers=SAME_ORIGIN)
    assert response.status_code == 403


def test_user_without_app_role_is_not_assigned(harness):
    assert_failed(sign_in(harness, roles=[]), "not_assigned")
    assert_failed(sign_in(harness, roles=["SomethingElse"]), "not_assigned")
    assert harness.store.sessions == {}


def test_entra_error_is_access_denied_without_leaking_text(harness):
    _, query = start_login(harness)
    response = harness.client.get(
        "/api/v1/auth/callback", params={"error": "access_denied", "error_description": "AADSTS65004: User declined to consent", "state": query["state"]}
    )
    assert_failed(response, "access_denied")
    assert "AADSTS" not in response.headers["location"]
    assert harness.store.pending == {}


def test_wrong_state_is_rejected_without_aborting_the_real_login(harness):
    _, query = start_login(harness)
    response = harness.client.get("/api/v1/auth/callback", params={"code": "authorization-code", "state": query["state"] + "x"})
    assert_failed(response, "state_mismatch")
    forged_error = harness.client.get("/api/v1/auth/callback", params={"error": "access_denied", "state": "forged"})
    assert_failed(forged_error, "access_denied")
    assert harness.fake.token_forms == []
    assert finish_login(harness, query).headers["location"] == "/queue?id=7"


def test_replayed_callback_is_rejected(harness):
    _, query = start_login(harness)
    assert finish_login(harness, query).headers["location"] == "/queue?id=7"
    assert_failed(finish_login(harness, query), "state_mismatch")


def test_callback_without_login_cookie_is_rejected(harness):
    _, query = start_login(harness)
    harness.client.cookies.clear()
    assert_failed(finish_login(harness, query), "state_mismatch")
    assert harness.fake.token_forms == []


def test_nonce_mismatch_is_state_mismatch(harness):
    assert_failed(sign_in(harness, nonce="replayed-nonce"), "state_mismatch")


@pytest.mark.parametrize(
    "claims",
    [{"aud": "someone-else"}, {"iss": "https://login.microsoftonline.com/common/v2.0"}],
)
def test_foreign_token_is_server_error(harness, claims):
    assert_failed(sign_in(harness, **claims), "server_error")


def test_token_from_a_tenant_that_is_not_allowed_is_not_assigned(harness):
    assert_failed(sign_in(harness, tid="9f8e7d6c-5b4a-4321-8fed-cba987654321"), "not_assigned")


def test_token_endpoint_failure_is_server_error(harness):
    harness.fake.token_status = 400
    assert_failed(sign_in(harness), "server_error")


def test_undecodable_provider_response_is_server_error(harness):
    harness.fake.jwks_error = httpx.DecodingError("broken content-encoding")
    assert_failed(sign_in(harness), "server_error")


def test_jwks_outage_on_first_use_is_server_error(harness):
    harness.fake.jwks_error = httpx.ConnectTimeout("timed out")
    assert_failed(sign_in(harness), "server_error")


def test_disabled_operator_is_denied(harness):
    harness.store.disabled.add(uuid.UUID(OPERATOR_OID))
    assert_failed(sign_in(harness), "access_denied")


def test_login_rotates_session_id(harness):
    sign_in(harness)
    first = set(harness.store.sessions)
    sign_in(harness)
    assert len(harness.store.sessions) == 1 and set(harness.store.sessions) != first


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "https://evil.example",
        "//evil.example",
        "/\\evil.example",
        "\\\\evil",
        "javascript:alert(1)",
        "/\t/evil.example",
        "/a b",
        "/ok\r\nSet-Cookie: x",
        "/é",
        "/" + "a" * 2048,
    ],
)
def test_return_to_rejects_foreign_targets(value):
    assert safe_return_to(value) == "/"


@pytest.mark.parametrize("value", ["/", "/queue", "/queue?id=7&tab=map#ev", "/candidates/8d1f6c2e"])
def test_return_to_keeps_relative_paths(value):
    assert safe_return_to(value) == value


def test_open_redirect_is_neutralised_end_to_end(harness):
    _, query = start_login(harness, return_to="//evil.example/steal")
    assert finish_login(harness, query).headers["location"] == "/"


def test_cookie_write_requires_csrf_header_and_origin(harness, monkeypatch):
    async def fake_review(pool, key, status, note, expected_revision, actor):
        return ReviewOut(candidate_key=key, status=status, revision=2, status_changed_at=datetime.now(UTC))

    monkeypatch.setattr(api.service, "review", fake_review)
    sign_in(harness)
    url = f"/api/v1/candidates/{CANDIDATE}/review"
    no_header = {"Origin": ORIGIN, "Sec-Fetch-Site": "same-origin"}
    assert harness.client.post(url, json=REVIEW, headers=no_header).status_code == 403
    assert harness.client.post(url, json=REVIEW, headers={**SAME_ORIGIN, "Origin": "https://evil.example"}).status_code == 403
    assert harness.client.post(url, json=REVIEW, headers={**SAME_ORIGIN, "Origin": "null"}).status_code == 403
    assert harness.client.post(url, json=REVIEW, headers={"X-Requested-With": "fetch", "Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert harness.client.post(url, json=REVIEW, headers={"X-Requested-With": "fetch"}).status_code == 403
    assert harness.client.post(url, json=REVIEW, headers=SAME_ORIGIN).status_code == 200
    assert harness.client.post(url, json=REVIEW, headers={"X-Requested-With": "fetch", "Sec-Fetch-Site": "same-origin"}).status_code == 200


def test_cookie_reads_need_no_csrf_header(harness):
    sign_in(harness)
    assert harness.client.get("/api/v1/whoami").status_code == 200


def test_bearer_write_is_not_subject_to_csrf(harness, monkeypatch):
    async def fake_review(pool, key, status, note, expected_revision, actor):
        assert actor == "ops"
        return ReviewOut(candidate_key=key, status=status, revision=2, status_changed_at=datetime.now(UTC))

    monkeypatch.setattr(api.service, "review", fake_review)
    response = harness.client.post(f"/api/v1/candidates/{CANDIDATE}/review", json=REVIEW, headers={"Authorization": f"Bearer {STATIC_TOKEN}"})
    assert response.status_code == 200


def test_static_token_still_works(harness):
    body = harness.client.get("/api/v1/whoami", headers={"Authorization": f"Bearer {STATIC_TOKEN}"}).json()
    assert body == {"name": "ops", "email": None, "roles": ["reader", "writer"], "via": "token", "kind": "operator", "can_review": True}
    assert harness.client.get("/api/v1/whoami", params={"access_token": STATIC_TOKEN}).json()["via"] == "token"


def test_whoami_is_401_when_anonymous_even_with_public_read(harness):
    assert harness.client.get("/api/v1/whoami").status_code == 401
    assert harness.client.get("/api/v1/whoami", headers={"Authorization": "Bearer wrong-token-0123456789"}).status_code == 401


def test_forged_session_cookie_is_ignored(harness):
    harness.client.cookies.set("__Host-fp_session", "forged-session-identifier")
    assert harness.client.get("/api/v1/whoami").status_code == 401


def test_logout_deletes_session_and_returns_end_session_url(harness):
    sign_in(harness)
    response = harness.client.post("/api/v1/auth/logout", headers=SAME_ORIGIN)
    assert response.status_code == 200
    logout = urlsplit(response.json()["logout_url"])
    assert logout.path.endswith("/oauth2/v2.0/logout")
    assert parse_qs(logout.query)["post_logout_redirect_uri"] == [f"{ORIGIN}/sign-in"]
    assert harness.store.sessions == {}
    cleared = set_cookies(response)["__Host-fp_session"]
    assert "Secure" in cleared and "Path=/" in cleared
    assert harness.client.get("/api/v1/whoami").status_code == 401


def test_logout_requires_csrf_defence(harness):
    sign_in(harness)
    assert harness.client.post("/api/v1/auth/logout").status_code == 403
    assert harness.client.post("/api/v1/auth/logout", headers={**SAME_ORIGIN, "Origin": "https://evil.example"}).status_code == 403
    assert len(harness.store.sessions) == 1


def test_dev_flag_uses_plain_cookie_names_on_localhost():
    origin = "http://localhost:5173"
    h = build_harness(entra_settings(public_origin=origin, entra_redirect_uri=f"{origin}/api/v1/auth/callback", dev_insecure_cookies=True))
    response = h.client.get("/api/v1/auth/login")
    cookie = set_cookies(response)["fp_login"]
    assert "Secure" not in cookie and "HttpOnly" in cookie


def test_spa_routes_fall_back_to_index(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "assets").mkdir()
    monkeypatch.setattr(api, "STATIC_DIR", tmp_path)
    h = build_harness(entra_settings())
    assert h.client.get("/sign-in?error=state_mismatch").text == "<html>app</html>"
    assert h.client.get("/assets/missing.js").status_code == 404
    assert h.client.get("/api/v1/nope").status_code == 404
