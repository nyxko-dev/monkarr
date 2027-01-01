"""SABnzbd as a download client (ADR 0022).

- send: `addfile` (multipart, the NZB in the field `name` as `title.nzb`), `nzbname` = the
  release, `cat` = the category when there is one, `password` = the reference password when
  there is one; success iff SABnzbd answers `status: true` with an `nzo_id`;
- find: `queue` then `history`, filtered by `nzo_ids` (`sabnzbd_progress`);
- stop: `queue delete` with `del_files=1` while the job is in the queue, `cancel_pp` while it is
  post-processing (SABnzbd then moves it to its history as Failed).

SABnzbd's duplicate detection cannot be bypassed through its API: a duplicate cannot be forced
(`supports_force_duplicate` is False, ADR 0022). Nothing here logs, returns or raises the NZB,
the password or the API key: outcomes are fixed diagnostic codes.
"""

import re
from datetime import datetime
from typing import Any

from app.client_http import RpcReply
from app.download_client import (
    AppendRequest,
    DownloadClientError,
    SendResult,
    StopResult,
)
from app.download_models import DownloadPhase, DownloadProgress
from app.sabnzbd_http import (
    MAX_LIST_RESPONSE_BYTES,
    MAX_SMALL_RESPONSE_BYTES,
    SabnzbdTransport,
    SabRequest,
    decode_reply,
)
from app.sabnzbd_progress import from_history, from_queue
from app.settings_models import ClientKind, SabnzbdSettings

PUSH_TIMEOUT_SECONDS = 60.0
READ_TIMEOUT_SECONDS = 15.0
_NZO_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")


def sabnzbd_configured(settings: SabnzbdSettings) -> bool:
    """SABnzbd counts as configured once its API key is saved (every call needs it)."""
    return settings.api_key is not None


def valid_nzo_id(value: object) -> bool:
    return isinstance(value, str) and bool(_NZO_ID_RE.match(value))


def build_add_request(request: AppendRequest) -> SabRequest:
    """The `addfile` call. `password` and `cat` are only sent when set: an empty password would
    be tried on the archives, an empty category is not "no category"."""
    params: list[tuple[str, str]] = [("mode", "addfile"), ("nzbname", request.title)]
    if request.category:
        params.append(("cat", request.category))
    if request.password is not None:
        params.append(("password", request.password.get_secret_value()))
    return SabRequest(tuple(params), file=(request.title + ".nzb", request.nzb))


def parse_add_reply(reply: RpcReply) -> SendResult:
    try:
        data = decode_reply(reply)
    except DownloadClientError as error:
        return SendResult(error.diagnostic)
    ids = data.get("nzo_ids")
    if data.get("status") is not True or not isinstance(ids, list) or not ids:
        return SendResult("rejected")
    if not valid_nzo_id(ids[0]):
        return SendResult("invalid_response")
    return SendResult("ok", ids[0])


def parse_edit_reply(reply: RpcReply, download_id: str) -> StopResult:
    """`{"status": true, "nzo_ids": [...]}` with the id: stopped; `status` false, an `error`
    (e.g. "item does not exist") or another id: refused."""
    try:
        data = decode_reply(reply)
    except DownloadClientError as error:
        return StopResult(error.diagnostic)
    if data.get("status") is not True:
        return StopResult("refused")
    ids = data.get("nzo_ids")
    if isinstance(ids, list) and download_id not in ids:
        return StopResult("refused")
    return StopResult("ok")


def _slots(data: dict[str, Any], section: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    body = data.get(section)
    if not isinstance(body, dict):
        raise DownloadClientError("invalid_response")
    slots = body.get("slots")
    if not isinstance(slots, list):
        raise DownloadClientError("invalid_response")
    return body, [slot for slot in slots if isinstance(slot, dict)]


class SabnzbdClient:
    """`DownloadClient` for SABnzbd; the transport is injectable (tests)."""

    kind: ClientKind = "sabnzbd"
    supports_force_duplicate = False

    def __init__(self, settings: SabnzbdSettings, transport: SabnzbdTransport) -> None:
        self._settings = settings
        self._transport = transport

    def configured(self) -> bool:
        return sabnzbd_configured(self._settings)

    async def send(self, request: AppendRequest) -> SendResult:
        add = build_add_request(request)
        try:
            reply = await self._transport(
                self._settings, add, PUSH_TIMEOUT_SECONDS, max_bytes=MAX_SMALL_RESPONSE_BYTES
            )
        finally:
            del add
        return parse_add_reply(reply)

    async def _read(self, mode: str, download_id: str) -> dict[str, Any]:
        request = SabRequest((("mode", mode), ("nzo_ids", download_id)))
        reply = await self._transport(
            self._settings, request, READ_TIMEOUT_SECONDS, max_bytes=MAX_LIST_RESPONSE_BYTES
        )
        return decode_reply(reply)

    async def find(self, download_id: str, now: datetime) -> DownloadProgress | None:
        if not valid_nzo_id(download_id):
            return None
        queue, slots = _slots(await self._read("queue", download_id), "queue")
        for slot in slots:
            if slot.get("nzo_id") == download_id:
                return from_queue(download_id, slot, queue, self._settings, now)
        _, slots = _slots(await self._read("history", download_id), "history")
        for slot in slots:
            if slot.get("nzo_id") == download_id:
                return from_history(download_id, slot, self._settings, now)
        return None

    async def stop(self, download_id: str, phase: DownloadPhase | None) -> StopResult:
        if not valid_nzo_id(download_id):
            return StopResult("refused")
        if phase == "post_processing":
            params: tuple[tuple[str, str], ...] = (("mode", "cancel_pp"), ("value", download_id))
        else:
            params = (
                ("mode", "queue"),
                ("name", "delete"),
                ("value", download_id),
                ("del_files", "1"),
            )
        reply = await self._transport(
            self._settings,
            SabRequest(params),
            READ_TIMEOUT_SECONDS,
            max_bytes=MAX_SMALL_RESPONSE_BYTES,
        )
        return parse_edit_reply(reply, download_id)
