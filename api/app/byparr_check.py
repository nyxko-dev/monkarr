"""Byparr connection test (R14.8), like Prowlarr's FlareSolverr test: `POST {url}/v1` with
`request.get` on Prowlarr's public ping page.

A real page is opened through Byparr's browser, so the test proves that Byparr can fetch a page,
not only that it is up. It is a success when Byparr answers `status: "ok"` with a solution whose
HTTP status is 200. Only a version string matching a strict pattern is exposed, with a fixed
diagnostic code and message: the raw body, the page and the URL are never returned.
"""

import re
from typing import Any

import httpx2

from app.api_models import ClientTestResult, ConnectionDiagnostic
from app.client_http import classify_connect_error
from app.settings_models import DEFAULT_BYPARR_TIMEOUT_SECONDS
from app.validation import is_http_url

TEST_PAGE_URL = "https://prowlarr.servarr.com/v1/ping"
"""The page Prowlarr asks FlareSolverr/Byparr to open in its own test."""
ANSWER_MARGIN_SECONDS = 15
"""Monkarr waits Byparr's own limit (`maxTimeout`) plus this margin for its answer."""
MAX_REPLY_BYTES = 2 * 1024 * 1024
"""The reply carries the page opened: the ping page is tiny, the cap only guards the memory."""
_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_~-]{0,31}$")

_MESSAGES: dict[ConnectionDiagnostic, str] = {
    "ok": "Byparr opened the test page.",
    "not_configured": "Byparr is not configured: save its URL.",
    "timeout": "Byparr did not answer in time.",
    "connection_refused": "The connection was refused: check the host and the port.",
    "host_unreachable": "Byparr cannot be reached: check the host name and the network.",
    "tls_certificate": "The TLS certificate of Byparr could not be verified.",
    "tls_error": "The TLS handshake failed: check the URL scheme and the port.",
    "connection_closed": "Byparr closed the connection unexpectedly.",
    "http_error": "Byparr answered with an unexpected HTTP status",
    "invalid_response": "The address answered, but not like Byparr: check the URL.",
    "challenge_failed": "Byparr answered but could not open the test page.",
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


def _parse_reply(status_code: int, body: bytes) -> ClientTestResult:
    """A Byparr reply is a JSON object: `status` `ok` with `solution.status` 200 is a success;
    `status` `error` (HTTP 200 or 500), or a solution with another status, means Byparr could not
    open the page."""
    data: Any
    try:
        data = httpx2.Response(200, content=body).json()
    except ValueError:
        data = None
    if not isinstance(data, dict) or not isinstance(data.get("status"), str):
        if status_code != 200:
            return _result("http_error", suffix=f" ({status_code}).")
        return _result("invalid_response")
    version = data.get("version")
    shown = version if isinstance(version, str) and _VERSION_RE.match(version) else None
    solution = data.get("solution")
    if status_code == 200 and data["status"] == "ok":
        if isinstance(solution, dict) and solution.get("status") == 200:
            return _result("ok", version=shown)
        if not isinstance(solution, dict):
            return _result("invalid_response")
        return _result("challenge_failed", version=shown)
    if data["status"] == "error" and status_code in (200, 500):
        return _result("challenge_failed", version=shown)
    if status_code != 200:
        return _result("http_error", suffix=f" ({status_code}).")
    return _result("invalid_response")


async def check_byparr(
    url: str | None,
    *,
    timeout_seconds: int = DEFAULT_BYPARR_TIMEOUT_SECONDS,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> ClientTestResult:
    """Ask the saved Byparr to open the test page within `timeout_seconds` (Settings > Byparr).
    Never raises."""
    if not url or not is_http_url(url):
        return _result("not_configured")
    try:
        async with (
            httpx2.AsyncClient(
                transport=transport,
                timeout=timeout_seconds + ANSWER_MARGIN_SECONDS,
                follow_redirects=False,
                trust_env=False,
            ) as client,
            client.stream(
                "POST",
                url.rstrip("/") + "/v1",
                json={
                    "cmd": "request.get",
                    "url": TEST_PAGE_URL,
                    "maxTimeout": timeout_seconds * 1000,
                },
            ) as response,
        ):
            status_code = response.status_code
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MAX_REPLY_BYTES:
                    return _result("invalid_response")
    except httpx2.TimeoutException:
        return _result("timeout")
    except httpx2.ConnectError as error:
        return _result(classify_connect_error(error))
    except httpx2.TransportError:
        return _result("connection_closed")
    except httpx2.HTTPError:
        return _result("invalid_response")
    return _parse_reply(status_code, bytes(body))
