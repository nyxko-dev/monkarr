"""HTTP model of the download progress in the download client (R19, ADR 0022). No credential, no
NZB content."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.settings_models import ClientKind

DownloadPhase = Literal[
    "queued",
    "downloading",
    "paused",
    "post_processing",
    "completed",
    "warning",
    "failed",
    "deleted",
    "unknown",
]

FINAL_PHASES: tuple[DownloadPhase, ...] = ("completed", "warning", "failed", "deleted")
"""Phases that end a download: the download client will not change them any more (R20)."""

DUPLICATE_DELETIONS: tuple[str, ...] = ("DELETED/COPY", "DELETED/DUPE", "DELETED/GOOD")
"""NZBGet history statuses of an NZB its duplicate check deleted: it can be re-sent with the
check disabled (ADR 0019)."""


class DownloadMessage(BaseModel):
    """One line about the download: a warning or error of the NZBGet log; for SABnzbd a job label
    (warning), a post-processing stage line (info) or the failure message (error)."""

    kind: Literal["info", "warning", "error"]
    time: datetime
    text: str


class DownloadProgress(BaseModel):
    """State of a sent NZB in its download client, as of `checked_at`.

    Sizes are bytes; `percent` is 0-100 with one decimal. `download_rate_bps` is the
    client's global speed (all downloads), only filled while downloading. `download_id` is the
    client's id of the NZB (NZBGet's NZBID as text, SABnzbd's `nzo_id`); `client_status` its raw
    status. A value the client does not report (SABnzbd: post-processing progress) is None.
    """

    client: ClientKind
    download_id: str
    phase: DownloadPhase
    client_status: str | None
    total_bytes: int | None
    downloaded_bytes: int | None
    remaining_bytes: int | None
    percent: float | None
    download_rate_bps: int | None
    eta_seconds: int | None
    health_permille: int | None
    post_stage: str | None
    post_stage_progress_permille: int | None
    post_info: str | None
    final_status: str | None
    messages: list[DownloadMessage]
    checked_at: datetime
    saved: bool = False
    """True: the last stored state (the client no longer has the download), not a live read."""
