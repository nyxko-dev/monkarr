"""NZBGet connection test: JSON-RPC `version` over HTTP(S) with basic auth.

The raw response body is never returned. Only a version string that matches a
strict pattern is exposed, plus a fixed diagnostic code and message.
"""

import json
import re

from app.api_models import ConnectionDiagnostic, NzbgetTestResult
from app.nzbget_rpc import post_jsonrpc
from app.settings_models import NzbgetSettings

DEFAULT_TIMEOUT_SECONDS = 10.0
_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_~-]{0,31}$")

_MESSAGES: dict[ConnectionDiagnostic, str] = {
    "ok": "NZBGet answered and the credentials are accepted.",
    "not_configured": "NZBGet is not configured.",
    "timeout": "NZBGet did not answer in time.",
    "connection_refused": "The connection was refused: check the host and the port.",
    "host_unreachable": "NZBGet cannot be reached: check the host name and the network.",
    "tls_certificate": "The TLS certificate of NZBGet could not be verified.",
    "tls_error": "The TLS handshake failed: check the port and the SSL setting.",
    "connection_closed": "NZBGet closed the connection unexpectedly.",
    "auth_failed": "Authentication failed: check the NZBGet user name and password.",
    "http_error": "NZBGet answered with an unexpected HTTP status",
    "invalid_response": "NZBGet answered, but not with a valid JSON-RPC version reply.",
}


def _result(
    code: ConnectionDiagnostic, version: str | None = None, suffix: str = ""
) -> NzbgetTestResult:
    return NzbgetTestResult(
        ok=code == "ok",
        diagnostic_code=code,
        message=_MESSAGES.get(code, "") + suffix,
        version=version,
    )


def _parse_version(body: bytes) -> NzbgetTestResult:
    try:
        data = json.loads(body)
    except ValueError:
        return _result("invalid_response")
    result = data.get("result") if isinstance(data, dict) else None
    if not isinstance(result, str) or not _VERSION_RE.match(result):
        return _result("invalid_response")
    return _result("ok", version=result)


async def check_nzbget(
    settings: NzbgetSettings, *, timeout: float = DEFAULT_TIMEOUT_SECONDS
) -> NzbgetTestResult:
    """Call `version` on the saved NZBGet settings. Never raises."""
    payload = json.dumps({"version": "1.1", "method": "version", "params": []}).encode()
    reply = await post_jsonrpc(settings, payload, timeout)
    if reply.diagnostic == "http_error":
        return _result("http_error", suffix=f" ({reply.http_status}).")
    if reply.diagnostic != "ok" or reply.body is None:
        return _result(reply.diagnostic)
    return _parse_version(reply.body)
