"""Byparr connection test: `GET {url}/health`, which answers without starting a browser.

Byparr's health route reports that the server is up (`{"status": "ok", "msg": ..., "version": ...}`)
and never solves a challenge, so the test is fast and free. Only a version string matching a
strict pattern is exposed, with a fixed diagnostic code and message: the raw body and the URL
are never returned (R14.8).
"""

import re
from typing import Any

import httpx2

from app.api_models import ClientTestResult, ConnectionDiagnostic
from app.client_http import MAX_RESPONSE_BYTES, classify_connect_error
from app.validation import is_http_url

DEFAULT_TIMEOUT_SECONDS = 10.0
_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_~-]{0,31}$")

_MESSAGES: dict[ConnectionDiagnostic, str] = {
    "ok": "Byparr answered and is ready.",
    "not_configured": "Byparr is not configured: save its URL.",
    "timeout": "Byparr did not answer in time.",
    "connection_refused": "The connection was refused: check the host and the port.",
    "host_unreachable": "Byparr cannot be reached: check the host name and the network.",
    "tls_certificate": "The TLS certificate of Byparr could not be verified.",
    "tls_error": "The TLS handshake failed: check the URL scheme and the port.",
    "connection_closed": "Byparr closed the connection unexpectedly.",
    "http_error": "Byparr answered with an unexpected HTTP status",
    "invalid_response": "The address answered, but not like Byparr: check the URL.",
}


def _result(
    code: ConnectionDiagnostic, version: str | None = None, suffix: str = ""
) -> ClientTestResult:
    return ClientTestResult(
        ok=code == "ok",
        diagnostic_code=code,
        message=_MESSAGES.get(code, "") + suffix,
        version=version,
    )


def _parse_health(body: bytes) -> ClientTestResult:
    """A Byparr health reply is a JSON object whose `status` is `ok`."""
    data: Any
    try:
        data = httpx2.Response(200, content=body).json()
    except ValueError:
        return _result("invalid_response")
    if not isinstance(data, dict) or data.get("status") != "ok":
        return _result("invalid_response")
    version = data.get("version")
    return _result(
        "ok", version=version if isinstance(version, str) and _VERSION_RE.match(version) else None
    )


async def check_byparr(
    url: str | None,
    *,
    transport: httpx2.AsyncBaseTransport | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> ClientTestResult:
    """Call the health route of the saved Byparr URL. Never raises."""
    if not url or not is_http_url(url):
        return _result("not_configured")
    try:
        async with (
            httpx2.AsyncClient(
                transport=transport, timeout=timeout, follow_redirects=False, trust_env=False
            ) as client,
            client.stream("GET", url.rstrip("/") + "/health") as response,
        ):
            if response.status_code != 200:
                return _result("http_error", suffix=f" ({response.status_code}).")
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MAX_RESPONSE_BYTES:
                    return _result("invalid_response")
    except httpx2.TimeoutException:
        return _result("timeout")
    except httpx2.ConnectError as error:
        return _result(classify_connect_error(error))
    except httpx2.TransportError:
        return _result("connection_closed")
    except httpx2.HTTPError:
        return _result("invalid_response")
    return _parse_health(bytes(body))
