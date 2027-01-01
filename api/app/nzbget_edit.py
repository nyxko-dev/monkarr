"""Stop a download in NZBGet with the JSON-RPC `editqueue` method (ADR 0020).

`editqueue(Command, Param, IDs)` (NZBGet 13 and later) answers a boolean. Two commands are used:

- `GroupDelete` for an NZB in the download queue (queued, downloading, paused): NZBGet stops
  it, deletes the files already downloaded and puts it in its history (`DELETED/MANUAL`);
- `PostDelete` for an NZB in post-processing: NZBGet cancels the post-processing job (its
  download is complete, so there is nothing left to download), as its own web UI does.

Never logs, returns or raises anything from NZBGet: the outcome is a fixed code.
"""

import json
from dataclasses import dataclass
from typing import Literal

from app.api_models import ConnectionDiagnostic
from app.download_models import DownloadPhase
from app.nzbget_progress import JsonRpcTransport
from app.settings_models import NzbgetSettings

EDIT_TIMEOUT_SECONDS = 15.0
MAX_EDIT_RESPONSE_BYTES = 4 * 1024
"""The answer is `{"result": true}`: a few bytes."""

EditCommand = Literal["GroupDelete", "PostDelete"]


@dataclass(frozen=True)
class EditResult:
    """`ok`: NZBGet applied the command; `refused`: it answered false (it does not have the NZB
    in that state any more); any other value: NZBGet could not be reached or read."""

    outcome: ConnectionDiagnostic | Literal["refused"]

    @property
    def ok(self) -> bool:
        return self.outcome == "ok"


def stop_command(phase: DownloadPhase | None) -> EditCommand:
    """The command that stops an NZB in this phase (`None`: just appended, still in the queue)."""
    return "PostDelete" if phase == "post_processing" else "GroupDelete"


def build_edit_body(command: EditCommand, nzbget_id: int) -> bytes:
    return json.dumps(
        {"version": "1.1", "id": 0, "method": "editqueue", "params": [command, "", [nzbget_id]]}
    ).encode()


def _parse_edit_reply(body: bytes) -> EditResult:
    try:
        data = json.loads(body)
    except ValueError:
        return EditResult("invalid_response")
    result = data.get("result") if isinstance(data, dict) else None
    if not isinstance(result, bool):
        return EditResult("invalid_response")
    return EditResult("ok" if result else "refused")


async def stop_download(
    transport: JsonRpcTransport,
    settings: NzbgetSettings,
    nzbget_id: int,
    phase: DownloadPhase | None,
) -> EditResult:
    """Stop the NZB `nzbget_id` in NZBGet (command chosen by `phase`). Never raises for network
    or protocol problems."""
    reply = await transport(
        settings,
        build_edit_body(stop_command(phase), nzbget_id),
        EDIT_TIMEOUT_SECONDS,
        max_bytes=MAX_EDIT_RESPONSE_BYTES,
    )
    if reply.diagnostic != "ok" or reply.body is None:
        return EditResult(reply.diagnostic)
    return _parse_edit_reply(reply.body)
