"""Pure-ASGI middleware: origin policy, body limits, security headers, access log, 500s.

Pure ASGI (not `BaseHTTPMiddleware`) so that responses are never buffered and
client disconnects propagate untouched.

Logging policy: one line per request with method, *route template*, status and
duration. Never the raw path (it can hold identifiers), the query string, the
headers or the body. Unexpected exceptions are logged by class name only: their
text could echo user input or a secret.
"""

import logging
import time
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from fastapi.responses import JSONResponse

from app.errors import ApiError, error_payload
from app.security import (
    SECURITY_HEADERS,
    UNSAFE_METHODS,
    origin_allowed,
    request_origin,
)

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

logger = logging.getLogger("monkarr.access")

MAX_BODY_BYTES = 1024 * 1024
"""Request body cap for every API route except the image upload (1 MiB)."""

MAX_UPLOAD_BODY_BYTES = 10 * 1024 * 1024 + 256 * 1024
"""Cap for `/api/parse`: a 10 MB image plus multipart framing."""

UPLOAD_PATH = "/api/parse"

MAX_NZB_BODY_BYTES = (16 * 1024 * 1024 * 4) // 3 + 64 * 1024
"""Cap for the NZB file routes: a 16 MiB NZB in base64 plus the other JSON fields (ADR 0018)."""

NZB_PATHS = frozenset({"/api/nzb/inspect", "/api/queue/nzb"})


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope["headers"]:
        if key == name:
            return str(value.decode("latin-1"))
    return None


class SecurityMiddleware:
    """Wraps the whole application."""

    def __init__(self, app: ASGIApp, *, extra_origins: frozenset[str] = frozenset()) -> None:
        self.app = app
        self._extra_origins = extra_origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status = 500
        response_started = False
        is_api = scope["path"] == "/api" or scope["path"].startswith("/api/")

        async def send_wrapper(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                headers = list(message.get("headers", []))
                present = {key.lower() for key, _ in headers}
                for name, value in SECURITY_HEADERS:
                    if name not in present:
                        headers.append((name, value))
                if is_api and b"cache-control" not in present:
                    headers.append((b"cache-control", b"no-store"))
                message["headers"] = headers
            await send(message)

        try:
            refusal = self._precheck(scope)
            if refusal is not None:
                await refusal(scope, receive, send_wrapper)
                return
            await self.app(scope, self._limited(scope, receive), send_wrapper)
        except Exception as error:
            # Class name only: the message could contain user input or a secret.
            logger.error("unhandled %s on %s", type(error).__name__, self._route(scope))
            if not response_started:
                status = 500
                response = JSONResponse(
                    error_payload("internal_error", "Internal server error"), status_code=500
                )
                await response(scope, receive, send_wrapper)
        finally:
            elapsed_ms = (time.perf_counter() - started) * 1000
            logger.info("%s %s %d %.1fms", scope["method"], self._route(scope), status, elapsed_ms)

    @staticmethod
    def _route(scope: Scope) -> str:
        route = scope.get("route")
        path = getattr(route, "path", None)
        return path if isinstance(path, str) else "-"

    def _precheck(self, scope: Scope) -> JSONResponse | None:
        """Origin policy and declared body size; returns a ready response to refuse."""
        method = scope["method"]
        if method in UNSAFE_METHODS and not origin_allowed(
            origin=_header(scope, b"origin"),
            referer=_header(scope, b"referer"),
            own_origin=request_origin(scope.get("scheme", "http"), _header(scope, b"host")),
            extra_origins=self._extra_origins,
        ):
            return JSONResponse(
                error_payload("origin_not_allowed", "Request origin not allowed"), status_code=403
            )
        declared = _header(scope, b"content-length")
        if declared is not None:
            try:
                size = int(declared)
            except ValueError:
                return JSONResponse(
                    error_payload("bad_request", "Invalid Content-Length"), status_code=400
                )
            if size > self._limit(scope):
                return JSONResponse(
                    error_payload("payload_too_large", "Request body too large"), status_code=413
                )
        return None

    @staticmethod
    def _limit(scope: Scope) -> int:
        path = scope["path"]
        if path == UPLOAD_PATH:
            return MAX_UPLOAD_BODY_BYTES
        return MAX_NZB_BODY_BYTES if path in NZB_PATHS else MAX_BODY_BYTES

    def _limited(self, scope: Scope, receive: Receive) -> Receive:
        """Count streamed bytes (chunked uploads have no Content-Length)."""
        limit = self._limit(scope)
        total = 0

        async def limited_receive() -> Message:
            nonlocal total
            message = await receive()
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > limit:
                    raise ApiError(413, "payload_too_large", "Request body too large")
            return message

        return limited_receive
