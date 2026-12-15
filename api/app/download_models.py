"""HTTP model of the NZBGet download progress (R19). No credential, no NZB content."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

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
"""Phases that end a download: NZBGet will not change them any more (R20)."""

DUPLICATE_DELETIONS: tuple[str, ...] = ("DELETED/COPY", "DELETED/DUPE", "DELETED/GOOD")
"""NZBGet history statuses of an NZB its duplicate check deleted: it can be re-sent with the
check disabled (ADR 0019)."""


class DownloadMessage(BaseModel):
    """One warning or error line of the NZBGet log of the download."""

    kind: Literal["warning", "error"]
    time: datetime
    text: str


class DownloadProgress(BaseModel):
    """State of a sent NZB in NZBGet, as of `checked_at`.

    Sizes are bytes; `percent` is 0-100 with one decimal. `download_rate_bps` is
    NZBGet's global speed (all downloads), only filled while downloading.
    """

    nzbget_id: int
    phase: DownloadPhase
    nzbget_status: str | None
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
    """True: the last stored state (NZBGet no longer has the download), not a live read."""
