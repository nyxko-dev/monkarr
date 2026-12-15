"""Push an NZB to NZBGet with the JSON-RPC `append` method.

Replicates what nzb-monkey-go v0.3.3 does for target NZBGET (target_nzbget.go):
the same positional parameters, `*unpack:password` set to the reference password,
success if and only if the integer result (the NZBID) is greater than zero.
Never logs, returns or raises anything containing the NZB, the password or the
credentials: the outcome is a fixed diagnostic code.
"""

import base64
import json
from dataclasses import dataclass

from pydantic import SecretStr

from app.api_models import ConnectionDiagnostic
from app.nzbget_rpc import post_jsonrpc
from app.settings_models import NzbgetSettings

PUSH_TIMEOUT_SECONDS = 60.0
ADD_PAUSED = False
"""Same value the generated binary configuration used (`addpaused = false`)."""


@dataclass(frozen=True, repr=False)
class AppendRequest:
    """What to append. Holds the NZB and a secret: never log or serialize it."""

    title: str
    nzb: bytes
    category: str | None
    password: SecretStr | None
    force_duplicate: bool = False
    """True: NZBGet's duplicate check is disabled (`DupeMode` `FORCE`, ADR 0019)."""

    def __repr__(self) -> str:
        return "AppendRequest(...)"


@dataclass(frozen=True)
class PushResult:
    """`nzbget_id` is set when (and only when) `diagnostic` is "ok"."""

    diagnostic: ConnectionDiagnostic
    nzbget_id: int | None = None


def build_append_body(request: AppendRequest) -> bytes:
    """JSON-RPC body of the `append` call, parameter for parameter as nzb-monkey-go.

    The PP parameter `*unpack:password` is only sent when there is a password (an
    empty object otherwise): an empty value would make NZBGet try an empty password.
    The duplicate mode is `ALL`, or `FORCE` for a forced re-download (ADR 0019).
    """
    pp_parameters: dict[str, str] = {}
    if request.password is not None:
        pp_parameters["*unpack:password"] = request.password.get_secret_value()
    payload = {
        "version": "1.1",
        "id": 0,
        "method": "append",
        "params": [
            request.title + ".nzb",  # Filename
            base64.b64encode(request.nzb).decode("ascii"),  # Content
            request.category or "",  # Category
            0,  # Priority
            False,  # AddToTop
            ADD_PAUSED,  # AddPaused
            "",  # DupeKey
            0,  # DupeScore
            "FORCE" if request.force_duplicate else "ALL",  # DupeMode
            pp_parameters,  # PP parameters
        ],
    }
    return json.dumps(payload).encode("utf-8")


def _parse_append_reply(body: bytes) -> PushResult:
    try:
        data = json.loads(body)
    except ValueError:
        return PushResult("invalid_response")
    result = data.get("result") if isinstance(data, dict) else None
    if isinstance(result, bool) or not isinstance(result, int):
        return PushResult("invalid_response")
    if result <= 0:
        return PushResult("rejected")
    return PushResult("ok", result)


async def push_nzb(
    settings: NzbgetSettings, request: AppendRequest, *, timeout: float = PUSH_TIMEOUT_SECONDS
) -> PushResult:
    """Append the NZB to NZBGet. Never raises for network or protocol problems."""
    reply = await post_jsonrpc(settings, build_append_body(request), timeout)
    if reply.diagnostic != "ok" or reply.body is None:
        return PushResult(reply.diagnostic)
    return _parse_append_reply(reply.body)
