"""Stored snapshot of a download (ADR 0014): the `DownloadProgress` JSON, capped at 64 KiB."""

from app.download_models import DownloadProgress

MAX_SNAPSHOT_BYTES = 64 * 1024


def encode_snapshot(progress: DownloadProgress) -> str:
    """JSON of a progress, `saved` off. Too large: the oldest NZBGet messages are dropped first."""
    live = progress.model_copy(update={"saved": False})
    messages = live.messages
    while True:
        text = live.model_copy(update={"messages": messages}).model_dump_json()
        if len(text.encode()) <= MAX_SNAPSHOT_BYTES or not messages:
            return text
        messages = messages[len(messages) // 2 + 1 :]  # keep the newest half


def decode_snapshot(text: str) -> DownloadProgress | None:
    """The stored progress flagged `saved`; None if the text is not a valid snapshot."""
    try:
        progress = DownloadProgress.model_validate_json(text)
    except ValueError:
        return None
    return progress.model_copy(update={"saved": True})
