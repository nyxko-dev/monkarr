"""Read the progress of a sent NZB from SABnzbd (ADR 0021): `queue` then `history`.

SABnzbd keeps a job in its queue while it downloads and moves it to its history for the
post-processing (QuickCheck, Verifying, Repairing, Extracting, Moving, Running...) and once it is
over (Completed / Failed). Both calls are filtered by `nzo_ids`, and the id is matched again (an
older SABnzbd ignores the filter). The mapping of SABnzbd's statuses to a `phase` is fixed here.

What SABnzbd does not report stays None: the progress of a post-processing stage. The health is
estimated from the missing megabytes (`mbmissing`). The messages are the job labels (warnings,
e.g. DUPLICATE), the lines of the post-processing stages (`stage_log`, info) and the failure
message (error). Texts are stripped of control characters, capped, and the API key is masked
should a script print it.
"""

import math
from datetime import UTC, datetime
from typing import Any, Literal

from app.download_models import DownloadMessage, DownloadPhase, DownloadProgress
from app.redaction import MASK, strip_control
from app.settings_models import SabnzbdSettings

MIB = 2**20
MAX_MESSAGES = 50
MAX_MESSAGE_LENGTH = 500
MAX_STATUS_LENGTH = 64

_QUEUE_PHASES: dict[str, DownloadPhase] = {
    "Queued": "queued",
    "Grabbing": "queued",
    "Propagating": "queued",
    "Paused": "paused",
    "Downloading": "downloading",
    "Fetching": "downloading",
    "Checking": "downloading",
}
_HISTORY_POST_PROCESSING = frozenset(
    {
        "Queued",
        "QuickCheck",
        "Verifying",
        "Repairing",
        "Fetching",
        "Extracting",
        "Moving",
        "Running",
    }
)
_HISTORY_FINAL: dict[str, DownloadPhase] = {"Completed": "completed", "Failed": "failed"}


def queue_phase(status: str) -> DownloadPhase:
    """Phase of a job of the queue, from its raw SABnzbd status."""
    return _QUEUE_PHASES.get(status, "unknown")


def history_phase(status: str) -> DownloadPhase:
    """Phase of a job of the history: post-processing, or final once Completed / Failed."""
    if status in _HISTORY_FINAL:
        return _HISTORY_FINAL[status]
    return "post_processing" if status in _HISTORY_POST_PROCESSING else "unknown"


def _text(value: object, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = strip_control(value).strip()[:limit]
    return cleaned or None


def _number(value: object) -> float | None:
    """SABnzbd sends most figures as decimal strings ("1277.65")."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _int(value: object) -> int | None:
    number = _number(value)
    return int(number) if number is not None else None


def _mib(value: object) -> int | None:
    number = _number(value)
    return int(number * MIB) if number is not None else None


def parse_timeleft(value: object) -> int | None:
    """`H:MM:SS` or `D:HH:MM:SS` -> seconds."""
    if not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if not 3 <= len(parts) <= 4 or not all(p.isascii() and p.isdigit() for p in parts):
        return None
    seconds = 0
    for part, unit in zip(reversed(parts), (1, 60, 3600, 86400), strict=False):
        seconds += int(part) * unit
    return seconds


def _percent(total: int | None, remaining: int | None) -> float | None:
    if not total or remaining is None:
        return None
    return round(min(max((total - remaining) / total * 100, 0.0), 100.0), 1)


def _health(total_mb: float | None, missing_mb: float | None) -> int | None:
    """Share of the data still available, in per mille (an estimate from `mbmissing`)."""
    if not total_mb or missing_mb is None:
        return None
    return round(min(max((total_mb - missing_mb) / total_mb, 0.0), 1.0) * 1000)


def _mask(text: str, settings: SabnzbdSettings) -> str:
    key = settings.api_key.get_secret_value() if settings.api_key else ""
    return text.replace(key, MASK) if key else text


def _message(
    kind: Literal["info", "warning", "error"],
    value: object,
    when: datetime,
    settings: SabnzbdSettings,
) -> DownloadMessage | None:
    text = _text(value, MAX_MESSAGE_LENGTH)
    if text is None:
        return None
    return DownloadMessage(kind=kind, time=when, text=_mask(text, settings))


def _stamp(value: object, fallback: datetime) -> datetime:
    seconds = _int(value)
    if not seconds:
        return fallback
    try:
        return datetime.fromtimestamp(seconds, UTC)
    except OverflowError, OSError, ValueError:
        return fallback


def _progress(
    download_id: str, phase: DownloadPhase, now: datetime, **fields: Any
) -> DownloadProgress:
    defaults: dict[str, Any] = {
        "client_status": None,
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
        client="sabnzbd",
        download_id=download_id,
        phase=phase,
        checked_at=now,
        **{**defaults, **fields},
    )


def from_queue(
    download_id: str,
    slot: dict[str, Any],
    queue: dict[str, Any],
    settings: SabnzbdSettings,
    now: datetime,
) -> DownloadProgress:
    """Progress of a job still in the queue (`slot`), with the global speed of `queue`."""
    status = _text(slot.get("status"), MAX_STATUS_LENGTH) or ""
    # A paused queue leaves its jobs "Queued": they are paused all the same.
    paused_queue = queue.get("paused") is True and status == "Queued"
    phase: DownloadPhase = "paused" if paused_queue else queue_phase(status)
    total, remaining = _mib(slot.get("mb")), _mib(slot.get("mbleft"))
    downloaded = total - remaining if total is not None and remaining is not None else None
    rate = None
    eta = None
    if phase == "downloading":
        speed = _number(queue.get("kbpersec"))
        rate = int(speed * 1024) if speed is not None else None
        eta = parse_timeleft(slot.get("timeleft"))
    labels = slot.get("labels")
    messages = [
        message
        for label in (labels if isinstance(labels, list) else [])[:MAX_MESSAGES]
        if (message := _message("warning", label, now, settings)) is not None
    ]
    return _progress(
        download_id,
        phase,
        now,
        client_status=status or None,
        total_bytes=total,
        downloaded_bytes=max(downloaded, 0) if downloaded is not None else None,
        remaining_bytes=remaining,
        percent=_percent(total, remaining),
        download_rate_bps=rate,
        eta_seconds=eta,
        health_permille=_health(_number(slot.get("mb")), _number(slot.get("mbmissing"))),
        messages=messages,
    )


def _history_messages(
    slot: dict[str, Any], settings: SabnzbdSettings, when: datetime
) -> list[DownloadMessage]:
    """The stage lines (`stage_log`, info) then the failure message (error), oldest first;
    at most `MAX_MESSAGES`, the newest kept. SABnzbd also writes the failure message as an
    action of its stage: that line is left out, the error line says it once."""
    messages: list[DownloadMessage] = []
    failure_text = _text(slot.get("fail_message"), MAX_MESSAGE_LENGTH)
    stages = slot.get("stage_log")
    for stage in stages if isinstance(stages, list) else []:
        if not isinstance(stage, dict):
            continue
        name = _text(stage.get("name"), MAX_STATUS_LENGTH)
        actions = stage.get("actions")
        for action in actions if isinstance(actions, list) else []:
            text = _text(action, MAX_MESSAGE_LENGTH)
            if text is None or text == failure_text:
                continue
            line = f"{name}: {text}" if name else text
            if (message := _message("info", line, when, settings)) is not None:
                messages.append(message)
    failure = _message("error", slot.get("fail_message"), when, settings)
    if failure is not None:
        messages.append(failure)
    return messages[-MAX_MESSAGES:]


def from_history(
    download_id: str, slot: dict[str, Any], settings: SabnzbdSettings, now: datetime
) -> DownloadProgress:
    """Progress of a job in the history: post-processing, or over."""
    status = _text(slot.get("status"), MAX_STATUS_LENGTH) or ""
    phase = history_phase(status)
    # A job that failed before any data came has `bytes: 0`: its size is unknown, not zero.
    size = _int(slot.get("bytes")) or None
    downloaded = _int(slot.get("downloaded"))
    in_post = phase == "post_processing"
    # Post-processing and success follow a whole download; a failure may stop anywhere.
    if phase == "failed":
        percent = (
            round(min(downloaded / size, 1.0) * 100, 1)
            if size is not None and downloaded is not None
            else None
        )
    else:
        percent = 100.0
        downloaded = downloaded if downloaded is not None else size
    when = _stamp(slot.get("completed"), now)
    action = _text(slot.get("action_line"), MAX_MESSAGE_LENGTH)
    return _progress(
        download_id,
        phase,
        now,
        client_status=status or None,
        total_bytes=size,
        downloaded_bytes=downloaded if size is not None else None,
        percent=percent,
        post_stage=status if in_post else None,
        post_info=_mask(action, settings) if in_post and action else None,
        final_status=status if phase in ("completed", "failed") else None,
        messages=_history_messages(slot, settings, when),
    )
