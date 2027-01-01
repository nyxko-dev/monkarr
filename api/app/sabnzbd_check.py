"""SABnzbd connection test (ADR 0022): `version`, then `get_cats` to prove the API key.

`version` answers without a key, so it only shows SABnzbd is reachable; `get_cats` needs the
full API key. The raw response body is never returned: only a version string that matches a
strict pattern, plus a fixed diagnostic code and message.
"""

import re

from app.api_models import ClientTestResult, ConnectionDiagnostic
from app.download_client import DownloadClientError
from app.sabnzbd_client import sabnzbd_configured
from app.sabnzbd_http import SabnzbdTransport, SabRequest, call_api, decode_reply
from app.settings_models import SabnzbdSettings

DEFAULT_TIMEOUT_SECONDS = 10.0
MAX_CHECK_RESPONSE_BYTES = 64 * 1024
_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_~-]{0,31}$")

_MESSAGES: dict[ConnectionDiagnostic, str] = {
    "ok": "SABnzbd answered and the API key is accepted.",
    "not_configured": "SABnzbd is not configured: save its API key.",
    "timeout": "SABnzbd did not answer in time.",
    "connection_refused": "The connection was refused: check the host and the port.",
    "host_unreachable": "SABnzbd cannot be reached: check the host name and the network.",
    "tls_certificate": "The TLS certificate of SABnzbd could not be verified.",
    "tls_error": "The TLS handshake failed: check the port and the SSL setting.",
    "connection_closed": "SABnzbd closed the connection unexpectedly.",
    "auth_failed": "The API key was refused: check the SABnzbd API key (Config > General).",
    "http_error": "SABnzbd answered with an unexpected HTTP status: check the URL base",
    "invalid_response": "SABnzbd answered, but not with a valid API reply: check the URL base.",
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


async def _call(
    transport: SabnzbdTransport, settings: SabnzbdSettings, mode: str, timeout: float
) -> dict[str, object]:
    reply = await transport(
        settings, SabRequest((("mode", mode),)), timeout, max_bytes=MAX_CHECK_RESPONSE_BYTES
    )
    if reply.diagnostic == "http_error":
        raise _HttpError(reply.http_status)
    return decode_reply(reply)


class _HttpError(Exception):
    def __init__(self, status: int | None) -> None:
        super().__init__(status)
        self.status = status


async def check_sabnzbd(
    settings: SabnzbdSettings,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    transport: SabnzbdTransport = call_api,
) -> ClientTestResult:
    """Test the saved SABnzbd settings. Never raises."""
    if not sabnzbd_configured(settings):
        return _result("not_configured")
    try:
        answer = await _call(transport, settings, "version", timeout)
        version = answer.get("version")
        if not isinstance(version, str) or not _VERSION_RE.match(version):
            return _result("invalid_response")
        categories = await _call(transport, settings, "get_cats", timeout)
    except _HttpError as error:
        return _result("http_error", suffix=f" ({error.status}).")
    except DownloadClientError as error:
        return _result(error.diagnostic)
    if not isinstance(categories.get("categories"), list):
        return _result("auth_failed" if "error" in categories else "invalid_response")
    return _result("ok", version=version)
