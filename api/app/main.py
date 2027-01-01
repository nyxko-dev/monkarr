"""FastAPI application factory.

Run with (one worker: sessions live in memory and the queue worker is one task):

    uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8484 \
        --no-access-log --timeout-graceful-shutdown 10

`--no-access-log` is required: uvicorn's access log prints the raw path and query
string; the application writes its own minimal log (method, route template,
status, duration). `--timeout-graceful-shutdown` bounds the wait for open requests at shutdown.
"""

import logging
import os
import sys
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import AppConfig
from app.db import StorageError
from app.errors import ApiError, default_code, error_payload
from app.middleware import SecurityMiddleware
from app.routes import about, auth, newznab, nzb, parse, parsing, queue, rss_feeds, settings
from app.secret_box import SecretBoxError
from app.services import ServiceOptions, build_services
from app.static_files import router as static_router

HEALTH_PATH = "/healthz"


def _configure_logging() -> None:
    """Make the `monkarr` loggers print to stderr unless logging is already configured."""
    root = logging.getLogger()
    app_logger = logging.getLogger("monkarr")
    app_logger.setLevel(logging.INFO)
    if not root.handlers and not app_logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        app_logger.addHandler(handler)


def _validation_details(exc: RequestValidationError) -> list[dict[str, Any]]:
    """Location, type and message only: no `input`, `url`, `ctx` (could echo user values)."""
    details: list[dict[str, Any]] = []
    for item in exc.errors():
        loc = list(item.get("loc", ()))
        if item.get("type") == "extra_forbidden" and loc:
            loc[-1] = "<unknown field>"  # the key itself is user input
        details.append({"loc": loc, "type": item.get("type", ""), "msg": item.get("msg", "")})
    return details


async def _validation_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101 - registered for this type only
    body = {
        "error": {
            "code": "validation_error",
            "message": "The request is invalid",
            "details": _validation_details(exc),
        }
    }
    return JSONResponse(body, status_code=422)


async def _http_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101 - registered for this type only
    details = None
    if isinstance(exc, ApiError):
        code, message, details = exc.code, exc.message, exc.details
    else:
        code, message = default_code(exc.status_code), HTTPStatus(exc.status_code).phrase
    return JSONResponse(
        error_payload(code, message, details), status_code=exc.status_code, headers=exc.headers
    )


async def _storage_handler(_: Request, exc: Exception) -> JSONResponse:
    """Database or decryption failure: fixed message, no stored data."""
    message = str(exc) if isinstance(exc, (StorageError, SecretBoxError)) else "Storage error"
    return JSONResponse(error_payload("storage_unavailable", message), status_code=503)


def create_app(
    environ: Mapping[str, str] | None = None, options: ServiceOptions | None = None
) -> FastAPI:
    """Build the application. Services are created at startup (lifespan) and fail fast."""
    env: Mapping[str, str] = os.environ if environ is None else environ
    opts = options or ServiceOptions()
    config = AppConfig.from_env(env)  # fail fast on an invalid web configuration

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        services = build_services(env, opts, config)  # raises with a clear message if misconfigured
        app.state.services = services
        try:
            await services.worker.start()
            yield
        finally:
            await services.worker.stop()
            services.close()

    _configure_logging()
    app = FastAPI(
        title="Monkarr",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(StarletteHTTPException, _http_handler)
    app.add_exception_handler(StorageError, _storage_handler)
    app.add_exception_handler(SecretBoxError, _storage_handler)

    @app.get(HEALTH_PATH, include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    modules = (about, auth, newznab, nzb, parse, parsing, queue, rss_feeds, settings)
    for module in modules:
        app.include_router(module.router)

    @app.api_route(
        "/api/{path:path}",
        methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        include_in_schema=False,
    )
    async def api_not_found(path: str) -> JSONResponse:
        return JSONResponse(error_payload("not_found", "Not Found"), status_code=404)

    app.include_router(static_router)  # last: the UI fallback never shadows an API route

    app.add_middleware(SecurityMiddleware, extra_origins=config.allowed_origins)
    return app
