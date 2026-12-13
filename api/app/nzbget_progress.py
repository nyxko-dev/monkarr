"""Read the progress of a sent NZB from NZBGet (JSON-RPC, read-only calls).

Calls (positional parameters, all mandatory in NZBGet's API):
`listgroups(0)` (the queue, no log entries), then, if the NZBID is not queued,
`history(false)`; `status()` only while downloading (global speed);
`loadlog(NZBID, 0, 50)` only when the entry reports messages. The mapping of
NZBGet's status strings to a `phase` is fixed here. Nothing is logged; the
outcome of a network problem is a fixed diagnostic code (`NzbgetProgressError`).
"""

import asyncio
import json
from collections.abc import Awaitable
from datetime import UTC, datetime
from typing import Any, Protocol

from app.api_models import ConnectionDiagnostic
from app.download_models import DownloadMessage, DownloadPhase, DownloadProgress
from app.nzbget_rpc import RpcReply
from app.redaction import MASK, strip_control
from app.settings_models import NzbgetSettings

PROGRESS_TIMEOUT_SECONDS = 15.0
MAX_LIST_RESPONSE_BYTES = 16 * 1024 * 1024
"""`listgroups` / `history` return every entry: far more than the default 64 KiB cap."""
MAX_SMALL_RESPONSE_BYTES = 256 * 1024
LOG_ENTRIES = 50
MAX_MESSAGE_LENGTH = 500
MAX_STATUS_LENGTH = 64
_BIG_PARSE_BYTES = 64 * 1024

_QUEUE_PHASES: dict[str, DownloadPhase] = {
    "QUEUED": "queued",
    "PAUSED": "paused",
    "DOWNLOADING": "downloading",
    "FETCHING": "downloading",
}
_POST_PROCESSING_STATUSES = frozenset(
    {
        "LOADING_PARS",
        "VERIFYING_SOURCES",
        "REPAIRING",
        "VERIFYING_REPAIRED",
        "RENAMING",
        "UNPACKING",
        "MOVING",
        "EXECUTING_SCRIPT",
    }
)
_HISTORY_PHASES: dict[str, DownloadPhase] = {
    "SUCCESS": "completed",
    "WARNING": "warning",
    "FAILURE": "failed",
    "DELETED": "deleted",
}


class NzbgetProgressError(Exception):
    """NZBGet could not be read; `diagnostic` is a fixed code (never server text)."""

    def __init__(self, diagnostic: ConnectionDiagnostic) -> None:
        super().__init__(diagnostic)
        self.diagnostic = diagnostic


class JsonRpcTransport(Protocol):
    """`nzbget_rpc.post_jsonrpc`'s signature (tests inject a fake)."""

    def __call__(
        self, settings: NzbgetSettings, payload: bytes, timeout: float, *, max_bytes: int
    ) -> Awaitable[RpcReply]: ...


def queue_phase(status: str) -> DownloadPhase:
    """Phase of an entry of the queue (`listgroups`), from its raw NZBGet status."""
    if status in _QUEUE_PHASES:
        return _QUEUE_PHASES[status]
    if status.startswith("PP_") or status.startswith("POST_"):
        return "post_processing"
    if status in _POST_PROCESSING_STATUSES:
        return "post_processing"
    return "unknown"


def history_phase(status: str) -> DownloadPhase:
    """Phase of a finished entry (`history`): the part of `STATUS/DETAIL` before the slash."""
    return _HISTORY_PHASES.get(status.partition("/")[0], "unknown")


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def combine_64(item: dict[str, Any], name: str) -> int | None:
    """A 64-bit NZBGet value sent as `<name>Lo` (+ `<name>Hi`): Lo + Hi * 2**32."""
    low = _int(item.get(f"{name}Lo"))
    if low is None:
        return None
    high = _int(item.get(f"{name}Hi")) or 0
    return max(low + high * 2**32, 0)


def _text(value: object, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = strip_control(value).strip()[:limit]
    return cleaned or None


def _request_body(method: str, params: list[Any]) -> bytes:
    return json.dumps({"version": "1.1", "id": 0, "method": method, "params": params}).encode()


async def _decode(body: bytes) -> object:
    try:
        if len(body) > _BIG_PARSE_BYTES:
            data = await asyncio.to_thread(json.loads, body)  # off the event loop
        else:
            data = json.loads(body)
    except ValueError:
        raise NzbgetProgressError("invalid_response") from None
    if not isinstance(data, dict) or "result" not in data:
        raise NzbgetProgressError("invalid_response")
    return data["result"]


class NzbgetProgressClient:
    """Builds a `DownloadProgress` from NZBGet's JSON-RPC API."""

    def __init__(self, transport: JsonRpcTransport) -> None:
        self._transport = transport

    async def _call(
        self,
        settings: NzbgetSettings,
        method: str,
        params: list[Any],
        max_bytes: int = MAX_SMALL_RESPONSE_BYTES,
    ) -> object:
        reply = await self._transport(
            settings,
            _request_body(method, params),
            PROGRESS_TIMEOUT_SECONDS,
            max_bytes=max_bytes,
        )
        if reply.diagnostic != "ok" or reply.body is None:
            raise NzbgetProgressError(reply.diagnostic)
        return await _decode(reply.body)

    async def _entries(
        self, settings: NzbgetSettings, method: str, params: list[Any]
    ) -> list[dict[str, Any]]:
        result = await self._call(settings, method, params, MAX_LIST_RESPONSE_BYTES)
        if not isinstance(result, list):
            raise NzbgetProgressError("invalid_response")
        return [item for item in result if isinstance(item, dict)]

    async def fetch(
        self, settings: NzbgetSettings, nzbget_id: int, now: datetime
    ) -> DownloadProgress:
        """Progress of one NZBID (`unknown` if NZBGet does not have it).

        Raises NzbgetProgressError if NZBGet cannot be read.
        """
        return await self.find(settings, nzbget_id, now) or _progress(nzbget_id, "unknown", now)

    async def find(
        self, settings: NzbgetSettings, nzbget_id: int, now: datetime
    ) -> DownloadProgress | None:
        """Progress of one NZBID, or None when neither the queue nor the history has it.

        Raises NzbgetProgressError if NZBGet cannot be read.
        """
        for item in await self._entries(settings, "listgroups", [0]):
            if _int(item.get("NZBID")) == nzbget_id:
                return await self._from_queue(settings, nzbget_id, item, now)
        for item in await self._entries(settings, "history", [False]):
            if _int(item.get("NZBID")) == nzbget_id:
                return await self._from_history(settings, nzbget_id, item, now)
        return None

    async def _from_queue(
        self, settings: NzbgetSettings, nzbget_id: int, item: dict[str, Any], now: datetime
    ) -> DownloadProgress:
        status = _text(item.get("Status"), MAX_STATUS_LENGTH) or ""
        phase = queue_phase(status)
        total = combine_64(item, "FileSize")
        remaining = combine_64(item, "RemainingSize")
        rate = await self._download_rate(settings) if phase == "downloading" else None
        eta = None
        if phase == "downloading" and rate and remaining is not None:
            eta = remaining // rate
        in_post = phase == "post_processing"
        return _progress(
            nzbget_id,
            phase,
            now,
            nzbget_status=status or None,
            total_bytes=total,
            downloaded_bytes=combine_64(item, "DownloadedSize"),
            remaining_bytes=remaining,
            percent=100.0 if in_post else _percent(total, remaining),
            download_rate_bps=rate,
            eta_seconds=eta,
            health_permille=_int(item.get("Health")),
            post_stage=status if in_post else None,
            post_stage_progress_permille=_int(item.get("PostStageProgress")) if in_post else None,
            post_info=_post_info(item, settings) if in_post else None,
            messages=await self._messages(settings, nzbget_id, item, now),
        )

    async def _from_history(
        self, settings: NzbgetSettings, nzbget_id: int, item: dict[str, Any], now: datetime
    ) -> DownloadProgress:
        status = _text(item.get("Status"), MAX_STATUS_LENGTH) or ""
        return _progress(
            nzbget_id,
            history_phase(status),
            now,
            nzbget_status=status or None,
            total_bytes=combine_64(item, "FileSize"),
            downloaded_bytes=combine_64(item, "DownloadedSize"),
            percent=100.0,
            health_permille=_int(item.get("Health")),
            final_status=status or None,
            messages=await self._messages(settings, nzbget_id, item, now),
        )

    async def _download_rate(self, settings: NzbgetSettings) -> int | None:
        """Global speed in bytes/s (`DownloadRateLo/Hi`, else the older `DownloadRate`)."""
        try:
            result = await self._call(settings, "status", [])
        except NzbgetProgressError:
            return None  # the speed is a bonus: the rest of the answer is still valid
        if not isinstance(result, dict):
            return None
        rate = combine_64(result, "DownloadRate")
        if rate is None:
            rate = _int(result.get("DownloadRate"))
        return rate if rate is not None and rate >= 0 else None

    async def _messages(
        self, settings: NzbgetSettings, nzbget_id: int, item: dict[str, Any], now: datetime
    ) -> list[DownloadMessage]:
        """Last warnings/errors of the NZB log (only asked when the entry has messages)."""
        count = _int(item.get("MessageCount"))
        if not count or count < 0:
            return []
        try:
            result = await self._call(settings, "loadlog", [nzbget_id, 0, LOG_ENTRIES])
        except NzbgetProgressError:
            return []
        return _log_messages(result, settings) if isinstance(result, list) else []


def _percent(total: int | None, remaining: int | None) -> float | None:
    if not total or remaining is None:
        return None
    return round(min(max((total - remaining) / total * 100, 0.0), 100.0), 1)


def _mask(text: str, settings: NzbgetSettings) -> str:
    """Hide the NZBGet password should a script log it."""
    password = settings.password.get_secret_value() if settings.password else ""
    return text.replace(password, MASK) if password else text


def _post_info(item: dict[str, Any], settings: NzbgetSettings) -> str | None:
    text = _text(item.get("PostInfoText"), MAX_MESSAGE_LENGTH)
    return _mask(text, settings) if text else None


def _log_messages(entries: list[object], settings: NzbgetSettings) -> list[DownloadMessage]:
    kept: list[tuple[int, DownloadMessage]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        kind = str(entry.get("Kind", "")).upper()
        stamp, text = _int(entry.get("Time")), _text(entry.get("Text"), MAX_MESSAGE_LENGTH)
        if kind not in ("WARNING", "ERROR") or stamp is None or text is None:
            continue
        try:
            when = datetime.fromtimestamp(stamp, UTC)
        except OverflowError, OSError, ValueError:
            continue
        message = DownloadMessage(
            kind="warning" if kind == "WARNING" else "error",
            time=when,
            text=_mask(text, settings),
        )
        kept.append((_int(entry.get("ID")) or 0, message))
    kept.sort(key=lambda pair: pair[0])  # oldest first, newest last
    return [message for _, message in kept]


def _progress(
    nzbget_id: int, phase: DownloadPhase, now: datetime, **fields: Any
) -> DownloadProgress:
    defaults: dict[str, Any] = {
        "nzbget_status": None,
        "total_bytes": None,
        "downloaded_bytes": None,
        "remaining_bytes": None,
        "percent": None,
        "download_rate_bps": None,
        "eta_seconds": None,
        "health_permille": None,
        "post_stage": None,
        "post_stage_progress_permille": None,
        "post_info": None,
        "final_status": None,
        "messages": [],
    }
    return DownloadProgress(
        nzbget_id=nzbget_id, phase=phase, checked_at=now, **{**defaults, **fields}
    )
