"""Stored snapshot of a download: the whole progress as JSON, capped at 64 KiB (ADR 0014)."""

from datetime import UTC, datetime

from app.download_models import DownloadMessage, DownloadProgress
from app.download_snapshot import MAX_SNAPSHOT_BYTES, decode_snapshot, encode_snapshot

NOW = datetime(2026, 1, 12, 21, 0, tzinfo=UTC)


def _progress(messages: list[DownloadMessage] | None = None) -> DownloadProgress:
    return DownloadProgress(
        client="nzbget",
        download_id="41",
        phase="failed",
        client_status="FAILURE/PAR",
        total_bytes=10,
        downloaded_bytes=10,
        remaining_bytes=None,
        percent=100.0,
        download_rate_bps=None,
        eta_seconds=None,
        health_permille=900,
        post_stage=None,
        post_stage_progress_permille=None,
        post_info=None,
        final_status="FAILURE/PAR",
        messages=messages or [],
        checked_at=NOW,
    )


def _messages(count: int, size: int = 500) -> list[DownloadMessage]:
    return [
        DownloadMessage(kind="error", time=NOW, text=f"{index:04d}" + "x" * size)
        for index in range(count)
    ]


def test_a_live_progress_is_not_saved_by_default() -> None:
    assert _progress().saved is False


def test_the_snapshot_keeps_the_messages_and_the_other_fields() -> None:
    restored = decode_snapshot(encode_snapshot(_progress(_messages(3))))
    assert restored is not None
    assert [m.text[:4] for m in restored.messages] == ["0000", "0001", "0002"]
    assert (restored.phase, restored.final_status, restored.health_permille) == (
        "failed",
        "FAILURE/PAR",
        900,
    )


def test_a_decoded_snapshot_is_flagged_saved() -> None:
    restored = decode_snapshot(encode_snapshot(_progress()))
    assert restored is not None
    assert restored.saved is True


def test_the_encoded_snapshot_is_never_flagged_saved() -> None:
    assert '"saved":false' in encode_snapshot(_progress().model_copy(update={"saved": True}))


def test_a_snapshot_over_64_kib_is_capped() -> None:
    text = encode_snapshot(_progress(_messages(400)))
    assert len(text.encode()) <= MAX_SNAPSHOT_BYTES


def test_the_cap_drops_the_oldest_messages_first() -> None:
    restored = decode_snapshot(encode_snapshot(_progress(_messages(400))))
    assert restored is not None
    assert restored.messages
    assert restored.messages[-1].text.startswith("0399")


def test_a_small_snapshot_is_not_trimmed() -> None:
    restored = decode_snapshot(encode_snapshot(_progress(_messages(5))))
    assert restored is not None
    assert len(restored.messages) == 5


def test_a_corrupt_snapshot_is_ignored() -> None:
    assert decode_snapshot("{not json") is None
