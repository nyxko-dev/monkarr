"""Queue API output models (ADRs 0012, 0013, 0018): no password, no raw feed XML, no NZB."""

from typing import Literal

from pydantic import BaseModel

from app.categories import CategoryTarget
from app.download_models import DownloadPhase
from app.queue_store import QueueEntry
from app.run_spec import resolve_category
from app.settings_models import AppSettings, ClientKind

QueueStatus = Literal["queued", "searching", "sending", "sent_to_client", "error", "cancelled"]
QueueSource = Literal["rss", "manual", "nzb"]
"""`nzb`: a manual entry that carries an NZB file provided by the user (ADR 0018)."""


class QueueItem(BaseModel):
    id: int
    source: QueueSource
    priority: bool
    feed_id: int | None
    feed_name: str | None
    release_name: str
    filename: str
    groups: list[str]
    pub_date: str | None
    post_date: str | None
    category_label: str | None
    category_target: CategoryTarget
    client_category: str | None
    status: QueueStatus
    triggered_at: str | None
    started_at: str | None
    sending_at: str | None
    """When the NZB was ready and its send to the download client started (after the search)."""
    finished_at: str | None
    attempts: int
    error_code: str | None
    error_message: str | None
    download_client: ClientKind | None
    """The client that accepted the NZB (ADR 0022); None until sent."""
    download_id: str | None
    run_id: str | None
    log_lines: int
    download_phase: DownloadPhase | None = None
    download_gone: bool = False
    download_final_status: str | None = None
    """The client's final status (NZBGet `DELETED/COPY`...: a duplicate deletion can be forced)."""


class QueueLogLine(BaseModel):
    seq: int
    at: str
    level: Literal["info", "warning", "error"]
    message: str


class QueueLogs(BaseModel):
    """Lines after `seq`, the current attempt number, and `done`: nothing more will come."""

    lines: list[QueueLogLine]
    attempt: int
    done: bool


class ClearResult(BaseModel):
    """Number of finished entries `POST /api/queue/clear` hid."""

    removed: int


class QueueList(BaseModel):
    items: list[QueueItem]


def _client_kind(value: str | None) -> ClientKind | None:
    if value == "nzbget":
        return "nzbget"
    if value == "sabnzbd":
        return "sabnzbd"
    return None


def to_queue_item(entry: QueueEntry, settings: AppSettings) -> QueueItem:
    """Public shape of an entry; the client category is the one a search would use."""
    item = entry.item
    target: CategoryTarget = {"sonarr": "sonarr", "radarr": "radarr"}.get(
        entry.category_target, "none"
    )  # type: ignore[assignment]
    manual = item.source == "manual"
    category = entry.feed_client_category or resolve_category(
        settings, target, item.category_label if manual else None
    )
    return QueueItem(
        id=item.id,
        source=("nzb" if item.nzb_sha256 else "manual") if manual else "rss",
        priority=bool(item.priority),
        feed_id=item.feed_id,
        feed_name=entry.feed_name,
        release_name=item.release_name,
        filename=item.filename or "",
        groups=list(item.groups),
        pub_date=item.pub_date,
        post_date=item.post_date,
        category_label=item.category_label,
        category_target=target,
        client_category=category,
        status=item.status,
        triggered_at=item.triggered_at,
        started_at=item.started_at,
        sending_at=item.sending_at,
        finished_at=item.finished_at,
        attempts=item.attempts,
        error_code=item.error_code,
        error_message=item.error_message,
        download_client=_client_kind(item.download_client),
        download_id=item.download_id,
        run_id=item.run_id,
        log_lines=entry.log_lines,
        download_phase=item.download_phase,
        download_gone=item.download_gone_at is not None,
        download_final_status=item.download_final_status,
    )
