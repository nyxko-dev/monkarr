"""Authentication routes: login, logout, session state, password change."""

import asyncio
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.api_models import LoginRequest, PasswordChangeRequest, SessionInfo
from app.auth import PasswordPolicyError
from app.deps import (
    SESSION_COOKIE,
    ServicesDep,
    SessionDep,
    clear_session_cookie,
    client_ip,
    current_session,
    set_session_cookie,
)
from app.errors import ApiError
from app.sessions import Session

router = APIRouter(prefix="/api/auth", tags=["auth"])
audit = logging.getLogger("monkarr.audit")
"""Audit log: event names and client IP only, never a submitted user name or password."""


def _too_many(retry_after: int) -> ApiError:
    return ApiError(
        429,
        "too_many_attempts",
        "Too many failed attempts. Try again later.",
        headers={"Retry-After": str(retry_after)},
    )


def _info(session: Session) -> SessionInfo:
    return SessionInfo(authenticated=True, username=session.username, csrf_token=session.csrf_token)


@router.post("/login", response_model=SessionInfo)
async def login(
    body: LoginRequest, request: Request, response: Response, services: ServicesDep
) -> SessionInfo:
    """Create a session. One generic error for a bad user name or a bad password.

    Not CSRF-token protected (there is no session yet): the strict Origin check of
    the middleware protects it against cross-site login forgery.
    """
    ip = client_ip(request)
    wait = services.throttle.retry_after(ip)
    if wait is not None:
        audit.warning("login throttled ip=%s", ip)
        raise _too_many(wait)
    stamp = services.throttle.begin_attempt(ip)
    ok = await services.auth.verify_login(body.username, body.password.get_secret_value())
    if not ok:
        audit.warning("login failed ip=%s", ip)
        await asyncio.sleep(services.policy.failure_delay)
        raise ApiError(401, "invalid_credentials", "Invalid user name or password")
    services.throttle.clear(ip, stamp)
    services.sessions.destroy(request.cookies.get(SESSION_COOKIE))  # never reuse a session id
    session = services.sessions.create(services.auth.username)
    set_session_cookie(response, services, request, session)
    audit.info("login succeeded ip=%s", ip)
    return _info(session)


@router.post("/logout", status_code=204)
async def logout(request: Request, services: ServicesDep, _: SessionDep) -> Response:
    services.sessions.destroy(request.cookies.get(SESSION_COOKIE))
    response = Response(status_code=204)
    clear_session_cookie(response, services, request)
    audit.info("logout ip=%s", client_ip(request))
    return response


@router.get("/session", response_model=SessionInfo)
async def session_state(
    session: Annotated[Session | None, Depends(current_session)],
) -> SessionInfo:
    """Public: tells the frontend whether it is logged in and hands out the CSRF token."""
    if session is None:
        return SessionInfo(authenticated=False)
    return _info(session)


@router.post("/password", response_model=SessionInfo)
async def change_password(
    body: PasswordChangeRequest,
    request: Request,
    response: Response,
    services: ServicesDep,
    session: SessionDep,
) -> SessionInfo:
    """Change the admin password; rotates this session and ends every other one."""
    ip = client_ip(request)
    wait = services.throttle.retry_after(ip)
    if wait is not None:
        raise _too_many(wait)
    stamp = services.throttle.begin_attempt(ip)
    try:
        await services.auth.change_password(
            body.current_password.get_secret_value(),
            body.new_password.get_secret_value(),
            body.confirm_password.get_secret_value(),
        )
    except PasswordPolicyError as error:
        if error.code == "current_password_incorrect":
            audit.warning("password change refused (bad current password) ip=%s", ip)
            await asyncio.sleep(services.policy.failure_delay)
        else:
            services.throttle.forgive(ip, stamp)  # a policy refusal is not a guess
        raise ApiError(400, error.code, str(error)) from None
    services.throttle.clear(ip, stamp)
    rotated = services.sessions.rotate(session)
    services.sessions.destroy_others(rotated)
    set_session_cookie(response, services, request, rotated)
    audit.info("password changed ip=%s", ip)
    return _info(rotated)
