from __future__ import annotations

import hmac
import logging
import re
import secrets
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import JSONResponse, RedirectResponse, Response
from prometheus_client import Counter

from .auth import CSRF_REJECTED, OperatorAuth, csrf_violation
from .entra import SIGN_OUT_PATH, EntraClient, SignInError, pkce_challenge
from .mock_entra import MockEntraClient
from .sessions import PENDING_TTL_S, CookieNames, PendingLogin, SessionStore, digest, new_secret
from .settings import Settings

log = logging.getLogger("firepoint_ground.audit")

SIGN_INS = Counter("fp_auth_sign_ins_total", "Entra sign-in attempts", ["outcome", "reason"])
SIGN_OUTS = Counter("fp_auth_sign_outs_total", "Operator sign-outs")

FailureCode = Literal["access_denied", "not_assigned", "state_mismatch", "server_error"]
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}
RETURN_TO_MAX_LEN = 2048
CODE_MAX_LEN = 8192
STATE_MAX_LEN = 512
_ENTRA_ERROR = re.compile(r"[a-z_]{1,64}")
_AADSTS = re.compile(r"AADSTS\d{4,6}")


def safe_return_to(value: str | None) -> str:
    if not value or len(value) > RETURN_TO_MAX_LEN or not value.startswith("/") or value.startswith("//"):
        return "/"
    if "\\" in value or not all("\x21" <= c <= "\x7e" for c in value):
        return "/"
    return value


def _entra_error_label(error: str, description: str | None) -> str:
    label = error if _ENTRA_ERROR.fullmatch(error) else "unrecognised"
    found = _AADSTS.search(description or "")
    return f"{label}:{found.group(0)}" if found else label


def _set_cookie(response: Response, cookies: CookieNames, name: str, value: str, max_age: int) -> None:
    response.set_cookie(name, value, max_age=max_age, path="/", secure=cookies.secure, httponly=True, samesite="lax")


def _clear_cookie(response: Response, cookies: CookieNames, name: str) -> None:
    response.delete_cookie(name, path="/", secure=cookies.secure, httponly=True, samesite="lax")


def build_auth_router(settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
    cookies = CookieNames.for_settings(settings.dev_insecure_cookies)

    def entra_of(request: Request) -> tuple[EntraClient | MockEntraClient, SessionStore]:
        entra: EntraClient | MockEntraClient | None = getattr(request.app.state, "entra", None)
        store: SessionStore | None = getattr(request.app.state, "session_store", None)
        if entra is None or store is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Entra sign-in is not configured")
        return entra, store

    def failed(code: FailureCode, reason: str, *, keep_login_cookie: bool = False, **details: str) -> RedirectResponse:
        SIGN_INS.labels("failure", reason).inc()
        log.warning("sign-in failed", extra={"event": "auth.sign_in", "outcome": "failure", "code": code, "reason": reason, **details})
        response = RedirectResponse(f"{SIGN_OUT_PATH}?error={code}", status.HTTP_302_FOUND, headers=NO_STORE)
        if not keep_login_cookie:
            _clear_cookie(response, cookies, cookies.login)
        return response

    @router.get("/config")
    async def auth_config() -> JSONResponse:
        return JSONResponse({"entra": settings.sign_in_enabled}, headers=NO_STORE)

    @router.get("/login")
    async def login(request: Request, return_to: str | None = None) -> RedirectResponse:
        entra, store = entra_of(request)
        state, nonce, flow = new_secret(), new_secret(), new_secret()
        code_verifier = secrets.token_urlsafe(64)
        try:
            url = await entra.authorize_url(state=state, nonce=nonce, code_challenge=pkce_challenge(code_verifier))
            await store.put_pending(digest(flow), PendingLogin(digest(state), nonce, code_verifier, safe_return_to(return_to)), PENDING_TTL_S)
        except SignInError as e:
            return failed("server_error", type(e).__name__, detail=str(e))
        except Exception:
            log.exception("sign-in could not start", extra={"event": "auth.sign_in"})
            return failed("server_error", "store_error")
        response = RedirectResponse(url, status.HTTP_302_FOUND, headers=NO_STORE)
        _set_cookie(response, cookies, cookies.login, flow, PENDING_TTL_S)
        return response

    @router.get("/callback")
    async def callback(
        request: Request,
        code: str | None = None,
        state: str | None = None,
        error: str | None = None,
        error_description: str | None = None,
    ) -> RedirectResponse:
        entra, store = entra_of(request)
        flow = request.cookies.get(cookies.login)
        state_ok = bool(flow and state and len(state) <= STATE_MAX_LEN)
        try:
            if state_ok:
                assert flow is not None and state is not None
                pending = await store.take_pending(digest(flow), digest(state))
            else:
                pending = None
        except Exception:
            log.exception("pending sign-in lookup failed", extra={"event": "auth.sign_in"})
            return failed("server_error", "store_error")
        unmatched = pending is None or not hmac.compare_digest(digest(state or ""), pending.state_hash)
        if error:
            label = _entra_error_label(error[:64], error_description)
            return failed("access_denied", "entra_error", keep_login_cookie=unmatched, entra_error=label)
        if unmatched:
            return failed("state_mismatch", "no_matching_pending_login", keep_login_cookie=True)
        assert pending is not None
        if not code or len(code) > CODE_MAX_LEN:
            return failed("state_mismatch", "missing_code")
        try:
            who = await entra.sign_in(code=code, code_verifier=pending.code_verifier, nonce=pending.nonce)
        except SignInError as e:
            return failed(e.code, type(e).__name__, detail=str(e))
        except Exception:
            log.exception("sign-in failed unexpectedly", extra={"event": "auth.sign_in"})
            return failed("server_error", "unexpected")
        if not who.roles:
            return failed("not_assigned", "no_app_role", oid_tail=str(who.oid)[-4:])
        sid = new_secret()
        try:
            previous = request.cookies.get(cookies.session)
            if previous:
                await store.delete_session(digest(previous))
            created = await store.create_session(digest(sid), who, settings.session_ttl_s)
        except Exception:
            log.exception("session could not be created", extra={"event": "auth.sign_in"})
            return failed("server_error", "store_error")
        if not created:
            return failed("access_denied", "operator_disabled", oid_tail=str(who.oid)[-4:])
        SIGN_INS.labels("success", "ok").inc()
        log.info(
            "sign-in",
            extra={"event": "auth.sign_in", "outcome": "success", "operator": who.name, "oid_tail": str(who.oid)[-4:], "roles": sorted(who.roles)},
        )
        response = RedirectResponse(pending.return_to, status.HTTP_302_FOUND, headers=NO_STORE)
        _clear_cookie(response, cookies, cookies.login)
        _set_cookie(response, cookies, cookies.session, sid, settings.session_ttl_s)
        return response

    @router.post("/logout")
    async def logout(request: Request) -> JSONResponse:
        entra: EntraClient | MockEntraClient | None = getattr(request.app.state, "entra", None)
        store: SessionStore | None = getattr(request.app.state, "session_store", None)
        if entra is None or store is None:
            return JSONResponse({"logout_url": SIGN_OUT_PATH}, headers=NO_STORE)
        reason = csrf_violation(request, settings.public_origin)
        if reason:
            CSRF_REJECTED.labels(reason).inc()
            log.warning("cross-site request refused", extra={"reason": reason, "path": request.url.path})
            raise HTTPException(status.HTTP_403_FORBIDDEN, "cross-site request refused")
        operator_auth: OperatorAuth = request.app.state.operator_auth
        sid = request.cookies.get(cookies.session)
        if sid:
            try:
                record = await store.get_session(digest(sid), operator_auth.idle_ttl_s)
                deleted = await store.delete_session(digest(sid))
            except Exception:
                log.exception("session could not be deleted, it lapses at idle expiry", extra={"event": "auth.sign_out"})
                record, deleted = None, False
            if deleted:
                SIGN_OUTS.inc()
                log.info(
                    "sign-out",
                    extra={
                        "event": "auth.sign_out",
                        "outcome": "success",
                        "operator": record.name if record else None,
                        "oid_tail": str(record.oid)[-4:] if record else None,
                    },
                )
        response = JSONResponse({"logout_url": await entra.end_session_url()}, headers=NO_STORE)
        _clear_cookie(response, cookies, cookies.session)
        return response

    return router
