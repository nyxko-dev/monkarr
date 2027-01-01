"""FastAPI dependencies: services, session lookup, CSRF enforcement, cookie handling."""

import secrets
from typing import Annotated

from fastapi import Depends, Request, Response

from app.config_store import ConfigStoreError
from app.errors import ApiError
from app.security import UNSAFE_METHODS
from app.services import Services
from app.sessions import Session
from app.settings_models import AppSettings

SESSION_COOKIE = "monkarr_session"
CSRF_HEADER = "X-CSRF-Token"


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


ServicesDep = Annotated[Services, Depends(get_services)]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def current_session(request: Request, services: ServicesDep) -> Session | None:
    """The live session of the request cookie, if any (also refreshes its idle timer)."""
    return services.sessions.get(request.cookies.get(SESSION_COOKIE))


def require_session(
    request: Request, session: Annotated[Session | None, Depends(current_session)]
) -> Session:
    """Authenticate, then enforce CSRF on state-changing methods.

    Order matters: 401 (no session) before 403 (CSRF), so an anonymous client
    learns nothing about the token.
    """
    if session is None:
        raise ApiError(401, "not_authenticated", "Authentication required")
    if request.method in UNSAFE_METHODS:
        supplied = request.headers.get(CSRF_HEADER, "")
        if not secrets.compare_digest(supplied.encode("utf-8"), session.csrf_token.encode("utf-8")):
            raise ApiError(403, "csrf_invalid", "Missing or invalid CSRF token")
    return session


SessionDep = Annotated[Session, Depends(require_session)]


def cookie_is_secure(services: Services, request: Request) -> bool:
    mode = services.config.cookie_secure
    return mode == "true" or (mode == "auto" and request.url.scheme == "https")


def set_session_cookie(
    response: Response, services: Services, request: Request, session: Session
) -> None:
    """HttpOnly, SameSite=Strict, Path=/; Secure per MONKARR_COOKIE_SECURE.

    Max-Age = the time left before the session's absolute lifetime ends, so the cookie
    survives a browser restart; the server still enforces the idle and absolute expiry.
    """
    response.set_cookie(
        SESSION_COOKIE,
        session.token,
        max_age=services.sessions.remaining_seconds(session),
        httponly=True,
        samesite="strict",
        path="/",
        secure=cookie_is_secure(services, request),
    )


def clear_session_cookie(response: Response, services: Services, request: Request) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        httponly=True,
        samesite="strict",
        path="/",
        secure=cookie_is_secure(services, request),
    )


def load_settings(services: Services) -> AppSettings:
    """Stored settings; an unreadable store is a 503 with the store's own safe message."""
    try:
        return services.store.load()
    except ConfigStoreError as error:
        raise ApiError(503, "settings_unavailable", str(error)) from None
