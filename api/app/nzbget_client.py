"""NZBGet as a download client (ADR 0021): the JSON-RPC modules behind `DownloadClient`.

Sending is `append` (`nzbget_push`), reading is `listgroups` / `history` (`nzbget_progress`) and
stopping is `editqueue` (`nzbget_edit`). NZBGet's ids are integers (NZBID > 0): they are stored
as text like every client id, and a stored id that is not a positive integer is never sent.
"""

from collections.abc import Awaitable, Callable
from datetime import datetime

from app.download_client import AppendRequest, SendResult, StopResult
from app.download_models import DownloadPhase, DownloadProgress
from app.nzbget_edit import stop_download
from app.nzbget_progress import JsonRpcTransport, NzbgetProgressClient
from app.nzbget_push import PushResult
from app.settings_models import ClientKind, NzbgetSettings

NzbgetPusher = Callable[[NzbgetSettings, AppendRequest], Awaitable[PushResult]]


def nzbget_configured(settings: NzbgetSettings) -> bool:
    """NZBGet counts as configured once its user name is saved.

    The host and port have defaults (`nzbget:6789`), so they cannot tell; NZBGet ships with
    authentication on, so a saved user name shows the settings were filled in (ADR 0013).
    """
    return bool(settings.username)


def nzbid(download_id: str) -> int | None:
    """The NZBGet NZBID stored as text, or None when it is not a positive integer."""
    if not download_id.isascii() or not download_id.isdigit():
        return None
    value = int(download_id)
    return value if value > 0 else None


class NzbgetClient:
    """`DownloadClient` for NZBGet; the pusher and the transport are injectable (tests)."""

    kind: ClientKind = "nzbget"
    supports_force_duplicate = True

    def __init__(
        self, settings: NzbgetSettings, pusher: NzbgetPusher, transport: JsonRpcTransport
    ) -> None:
        self._settings = settings
        self._pusher = pusher
        self._transport = transport

    def configured(self) -> bool:
        return nzbget_configured(self._settings)

    async def send(self, request: AppendRequest) -> SendResult:
        """`append` once (file name `title.nzb`, `*unpack:password` if any; duplicate check
        disabled when `force_duplicate`, ADR 0019). Succeeded iff NZBGet answered an id > 0."""
        result = await self._pusher(self._settings, request)
        if result.nzbget_id is None:
            return SendResult(result.diagnostic)
        return SendResult(result.diagnostic, str(result.nzbget_id))

    async def find(self, download_id: str, now: datetime) -> DownloadProgress | None:
        number = nzbid(download_id)
        if number is None:
            return None
        return await NzbgetProgressClient(self._transport).find(self._settings, number, now)

    async def stop(self, download_id: str, phase: DownloadPhase | None) -> StopResult:
        number = nzbid(download_id)
        if number is None:
            return StopResult("refused")
        result = await stop_download(self._transport, self._settings, number, phase)
        return StopResult(result.outcome)
