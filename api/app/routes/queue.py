"""Queue routes (session + CSRF): launch a manual search, add an NZB file, list, retry, force a
re-download, cancel, remove, log and download progress (ADRs 0012, 0013, 0018, 0019)."""

import logging
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from app.deps import ServicesDep, SessionDep, client_ip, load_settings
from app.download_client import DownloadClient, DownloadClientError, client_label
from app.download_models import FINAL_PHASES, DownloadProgress
from app.download_snapshot import decode_snapshot
from app.errors import ApiError
from app.nzb_models import NzbQueueRequest
from app.nzb_upload import clean_filename, decode_nzb
from app.queue_logs import MAX_PAGE_LINES, PendingLine
from app.queue_models import (
    ClearResult,
    QueueItem,
    QueueList,
    QueueLogLine,
    QueueLogs,
    to_queue_item,
)
from app.queue_store import IN_PROGRESS
from app.routes.nzb import prefill
from app.rss_items import ManualEntry, NzbEntry, RssItem
from app.run_spec import prepare_run
from app.schemas import QueueRequest
from app.search_runner import UsenetNotConfiguredError, check_usenet_configured
from app.services import Services
from app.settings_models import AppSettings
from app.timefmt import to_iso

router = APIRouter(prefix="/api/queue", tags=["queue"])
_audit = logging.getLogger("monkarr.audit")


def _not_configured(client: DownloadClient) -> ApiError:
    label = client_label(client.kind)
    return ApiError(
        409, "client_not_configured", f"The download client ({label}) is not configured (Settings)."
    )


def _active_client(services: Services, settings: AppSettings) -> DownloadClient:
    """The client new entries go to; 409 `client_not_configured` when its settings are missing."""
    client = services.clients.active(settings)
    if not client.configured():
        raise _not_configured(client)
    return client


def _not_found() -> ApiError:
    return ApiError(404, "queue_item_not_found", "Queue item not found")


async def _visible(services: Services, item_id: int) -> QueueItem:
    entry = await services.queue.get_visible(item_id)
    if entry is None:
        raise _not_found()
    return to_queue_item(entry, load_settings(services))


@router.post("", status_code=201, response_model=QueueItem)
async def launch_search(
    body: QueueRequest, request: Request, services: ServicesDep, _: SessionDep
) -> QueueItem:
    """Queue a manual search (ADR 0013): it is searched and sent to the download client without
    review.

    Same validation as every search request (422 located on the fields); refused before anything
    is stored when the post date is in the future (400), or when the Usenet provider (409
    `usenet_not_configured`) or the active download client (409 `client_not_configured`, ADR
    0021) is not configured. The
    reference password is stored encrypted until the entry is purged, never returned.
    """
    settings = load_settings(services)
    now = services.now()
    try:
        spec = prepare_run(body, settings, now)
    except ValueError:
        raise ApiError(
            400, "post_date_in_future", "The post date cannot be later than today."
        ) from None
    try:
        check_usenet_configured(spec.settings)  # fail early, clearly
    except UsenetNotConfiguredError as error:
        raise ApiError(409, "usenet_not_configured", f"Cannot start the search: {error}.") from None
    finally:
        del spec
    _active_client(services, settings)
    password = body.reference_password.get_secret_value() if body.reference_password else None
    entry = ManualEntry(
        subject=body.subject,
        release=body.title or body.subject,
        groups=tuple(body.groups),
        password=password,
        post_date=body.post_date,
        post_timestamp=body.post_timestamp,
        category_target=body.category_target,
        category_label=body.category_label,
        client_category=body.client_category,
        priority=body.priority,
        poster=body.poster,
    )
    del password
    item_id = await services.items.add_manual(entry, now)
    services.worker.wake()
    _audit.info("manual search queued as item %d ip=%s", item_id, client_ip(request))
    return await _visible(services, item_id)


@router.post("/nzb", status_code=201, response_model=QueueItem)
async def add_nzb(
    body: NzbQueueRequest, request: Request, services: ServicesDep, _: SessionDep
) -> QueueItem:
    """Queue an NZB file provided by the user (ADR 0018): sent to the download client without any
    search.

    The NZB is validated like on inspection (422 `nzb_invalid` / `nzb_forbidden_xml`, 413
    `nzb_too_large`); 409 `client_not_configured` when the active download client is not
    configured (the Usenet provider is not needed). The NZB and the password are stored encrypted
    until the entry is purged.
    """
    settings = load_settings(services)
    found = await prefill(body.nzb, body.filename, settings)
    _active_client(services, settings)
    summary = found.summary
    password = body.reference_password.get_secret_value() if body.reference_password else None
    entry = NzbEntry(
        release=body.title,
        filename=clean_filename(body.filename),
        groups=summary.groups,
        posted_at=to_iso(summary.posted_at) if summary.posted_at else None,
        password=password,
        category_target=body.category_target,
        category_label=body.category_label,
        client_category=body.client_category,
        priority=body.priority,
        nzb=decode_nzb(body.nzb),
        sha256=found.sha256,
    )
    del password
    item_id = await services.items.add_nzb(entry, services.now())
    del entry
    services.worker.wake()
    _audit.info("NZB file queued as item %d ip=%s", item_id, client_ip(request))
    return await _visible(services, item_id)


@router.get("", response_model=QueueList)
async def list_queue(services: ServicesDep, _: SessionDep) -> QueueList:
    settings = load_settings(services)
    entries = await services.queue.list_visible()
    return QueueList(items=[to_queue_item(entry, settings) for entry in entries])


@router.post("/clear", response_model=ClearResult)
async def clear_finished(request: Request, services: ServicesDep, _: SessionDep) -> ClearResult:
    """Hide every finished entry (error, cancelled, sent with a settled download), ADR 0014."""
    removed = await services.queue.clear_finished(services.now())
    _audit.info("queue cleared: %d entries hidden ip=%s", removed, client_ip(request))
    return ClearResult(removed=removed)


@router.post("/{item_id}/retry", response_model=QueueItem)
async def retry_item(item_id: int, services: ServicesDep, _: SessionDep) -> QueueItem:
    """`error` or `cancelled` -> `queued`."""
    outcome = await services.queue.retry(item_id, services.now())
    if outcome == "not_found":
        raise _not_found()
    if outcome == "refused":
        raise ApiError(
            409, "queue_item_not_retryable", "Only a failed or cancelled item can be retried"
        )
    services.worker.wake()
    return await _visible(services, item_id)


@router.post("/{item_id}/redownload", response_model=QueueItem)
async def redownload_item(
    item_id: int, request: Request, services: ServicesDep, _: SessionDep
) -> QueueItem:
    """Force the download of an NZB NZBGet's duplicate check deleted (ADR 0019).

    `sent_to_client` to NZBGet with the status `DELETED/COPY`, `DELETED/DUPE` or `DELETED/GOOD`
    -> `queued`: the entry is searched again (an NZB file entry re-sends its own NZB) and sent
    with the duplicate check disabled. Else 409 `queue_item_not_redownloadable` (an entry sent
    to SABnzbd cannot be forced, ADR 0021).
    """
    outcome = await services.queue.force_redownload(item_id, services.now())
    if outcome == "not_found":
        raise _not_found()
    if outcome == "refused":
        raise ApiError(
            409,
            "queue_item_not_redownloadable",
            "Only a download deleted by NZBGet's duplicate check can be forced",
        )
    services.worker.wake()
    _audit.info("forced re-download of item %d ip=%s", item_id, client_ip(request))
    return await _visible(services, item_id)


@router.post("/{item_id}/cancel", response_model=QueueItem)
async def cancel_item(
    item_id: int, request: Request, services: ServicesDep, _: SessionDep
) -> QueueItem:
    """Cancel an entry at any step before its download is over (ADR 0020).

    `queued` -> `cancelled`; `searching` -> its run is stopped, then `cancelled`; `sending` ->
    `cancelled` (the worker deletes the NZB from the client if the client accepts it anyway);
    `sent_to_client` whose download is not over -> the download is stopped in its client, then
    `cancelled`. Else 409 `queue_item_not_cancellable`.
    """
    entry = await services.queue.get_visible(item_id)
    if entry is None:
        raise _not_found()
    if entry.item.status == "sent_to_client":
        await _stop_download(entry.item, services)
        _audit.info("download of item %d stopped ip=%s", item_id, client_ip(request))
        return await _visible(services, item_id)
    result = await services.queue.cancel(item_id, services.now())
    if result.outcome == "not_found":
        raise _not_found()
    if result.outcome == "refused":
        raise _not_cancellable()
    if result.run_id is not None:  # the status is written first: the worker sees it cancelled
        await services.worker.cancel_run(result.run_id)  # a no-op if the run already ended
    return await _visible(services, item_id)


def _not_cancellable() -> ApiError:
    return ApiError(
        409,
        "queue_item_not_cancellable",
        "Only an item that is waiting, searching, sending or downloading can be cancelled",
    )


async def _stop_download(item: RssItem, services: Services) -> None:
    """Stop the download of a sent entry in its client, then mark it `cancelled` (ADR 0020).

    The phase is read live (the stored one can be 15 s old) to pick the client's command. A
    download that is over or that the client no longer has is stored as such and refused (409);
    a client that cannot be reached is 502 `download_stop_failed`, the entry unchanged.
    """
    download_id = item.download_id
    if (
        download_id is None
        or item.download_gone_at is not None
        or item.download_phase in FINAL_PHASES
    ):
        raise _not_cancellable()
    client = services.clients.of_entry(item.download_client, load_settings(services))
    if not client.configured():
        raise _not_configured(client)
    label = client_label(client.kind)
    now = services.now()
    try:
        live = await client.find(download_id, now)
    except DownloadClientError as error:
        raise _stop_failed(label, error.diagnostic) from None
    if live is None:
        await services.queue.mark_download_gone(item.id, download_id, now)
        raise _not_cancellable()
    if live.phase in FINAL_PHASES:
        await services.queue.store_download(item.id, download_id, live, now)
        raise _not_cancellable()
    result = await client.stop(download_id, live.phase)
    if result.outcome == "refused":
        raise _not_cancellable()  # the client no longer has it in that state (it just moved on)
    if not result.ok:
        raise _stop_failed(label, result.outcome)
    if await services.queue.cancel_download(item.id, download_id, services.now()):
        line = PendingLine(
            to_iso(services.now()),
            "warning",
            f"Download stopped: deleted in {label} (id {download_id})",
        )
        await services.queue_logs.append(item.id, item.attempts, [line])


def _stop_failed(label: str, diagnostic: str) -> ApiError:
    return ApiError(
        502,
        "download_stop_failed",
        f"{label} could not be reached to stop the download.",
        details={"diagnostic": diagnostic},
    )


@router.delete("/{item_id}", status_code=204)
async def remove_item(item_id: int, services: ServicesDep, _: SessionDep) -> Response:
    """Remove a finished item (sent, error, cancelled) from the queue view."""
    outcome = await services.queue.hide(item_id, services.now())
    if outcome == "not_found":
        raise _not_found()
    if outcome == "refused":
        raise ApiError(
            409, "queue_item_not_removable", "Only a finished item can be removed from the queue"
        )
    return Response(status_code=204)


@router.get("/{item_id}/logs", response_model=QueueLogs)
async def get_item_logs(
    item_id: int,
    services: ServicesDep,
    _: SessionDep,
    after: Annotated[int, Query(ge=0)] = 0,
) -> QueueLogs:
    """The redacted search log of an entry: the lines with `seq` > `after`, oldest first.

    `done` is true once the entry is not queued, searching or sending, the worker is finished
    with it, and no line remains after the ones returned: the client can stop polling.
    """
    entry = await services.queue.get_visible(item_id)
    if entry is None:
        raise _not_found()
    lines = await services.queue_logs.read(item_id, after)
    item = entry.item
    done = item.status not in IN_PROGRESS and not services.worker.is_active(item_id)
    if done and len(lines) == MAX_PAGE_LINES:
        done = not await services.queue_logs.has_more(item_id, lines[-1].seq)
    return QueueLogs(
        lines=[
            QueueLogLine(seq=ln.seq, at=ln.at, level=ln.level, message=ln.message) for ln in lines
        ],
        attempt=item.attempts,
        done=done,
    )


@router.get("/{item_id}/download", response_model=DownloadProgress)
async def get_item_download(item_id: int, services: ServicesDep, _: SessionDep) -> DownloadProgress:
    """Where the item's NZB stands: live from its client (and stored), else the last stored state.

    The live answer has `saved: false`; when the client no longer has the NZB the stored snapshot
    is returned with `saved: true`; 404 `download_not_found` if the entry was not sent or nothing
    was ever stored. 502 `client_failed` if the client cannot be read.
    """
    entry = await services.queue.get_visible(item_id)
    if entry is None:
        raise _not_found()
    item = entry.item
    # A download stopped by a cancellation (ADR 0020) can still be read where it stopped.
    if item.status not in ("sent_to_client", "cancelled") or item.download_id is None:
        raise ApiError(404, "download_not_found", "No download to follow for this item")
    client = services.clients.of_entry(item.download_client, load_settings(services))
    try:
        live = await services.downloads.get(f"queue-{item.id}", client, item.download_id)
    except DownloadClientError as error:
        raise ApiError(
            502,
            "client_failed",
            f"{client_label(client.kind)} could not be reached to read the download progress.",
            details={"diagnostic": error.diagnostic},
        ) from None
    if live is not None:
        await services.queue.store_download(item.id, item.download_id, live, services.now())
        return live
    text = await services.queue.download_snapshot(item.id)
    saved = decode_snapshot(text) if text else None
    if saved is None:
        raise ApiError(404, "download_not_found", "No download to follow for this item")
    await services.queue.mark_download_gone(item.id, item.download_id, services.now())
    return saved
