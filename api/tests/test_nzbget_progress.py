"""NZBGet download progress: RPC calls, phase mapping, sizes, percent, ETA, messages (fake transport)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import SecretStr

from app.nzbget_progress import (
    LOG_ENTRIES,
    MAX_LIST_RESPONSE_BYTES,
    NzbgetProgressClient,
    NzbgetProgressError,
    combine_64,
    history_phase,
    queue_phase,
)
from app.settings_models import NzbgetSettings
from tests.nzbget_fakes import FakeNzbget, history_item, queue_item

NOW = datetime(2026, 1, 12, 21, 0, tzinfo=UTC)
NZBGET_PASSWORD = "nzbget-pass-fictif"
SETTINGS = NzbgetSettings(username="nzbget-user-fictif", password=SecretStr(NZBGET_PASSWORD))


async def _fetch(fake: FakeNzbget, nzbget_id: int = 12) -> Any:
    return await NzbgetProgressClient(fake).fetch(SETTINGS, nzbget_id, NOW)


def _log(entries: list[tuple[int, str, str]]) -> list[dict[str, Any]]:
    return [
        {"ID": i, "Kind": kind, "Time": 1_768_000_000 + i, "Text": text}
        for i, kind, text in entries
    ]


# --- phase mapping ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "phase"),
    [
        ("QUEUED", "queued"),
        ("PAUSED", "paused"),
        ("DOWNLOADING", "downloading"),
        ("FETCHING", "downloading"),
        ("PP_QUEUED", "post_processing"),
        ("LOADING_PARS", "post_processing"),
        ("VERIFYING_SOURCES", "post_processing"),
        ("REPAIRING", "post_processing"),
        ("VERIFYING_REPAIRED", "post_processing"),
        ("RENAMING", "post_processing"),
        ("UNPACKING", "post_processing"),
        ("MOVING", "post_processing"),
        ("POST_UNPACK_RENAMING", "post_processing"),
        ("POST_DOWNLOAD_RENAMING", "post_processing"),
        ("EXECUTING_SCRIPT", "post_processing"),
        ("PP_FINISHED", "post_processing"),
        ("SOMETHING_NEW", "unknown"),
        ("", "unknown"),
    ],
)
def test_a_queue_status_maps_to_its_phase(status: str, phase: str) -> None:
    assert queue_phase(status) == phase


@pytest.mark.parametrize(
    ("status", "phase"),
    [
        ("SUCCESS/ALL", "completed"),
        ("SUCCESS/UNPACK", "completed"),
        ("SUCCESS/PAR", "completed"),
        ("SUCCESS/HEALTH", "completed"),
        ("SUCCESS/GOOD", "completed"),
        ("SUCCESS/MARK", "completed"),
        ("WARNING/SCRIPT", "warning"),
        ("WARNING/SPACE", "warning"),
        ("WARNING/PASSWORD", "warning"),
        ("WARNING/DAMAGED", "warning"),
        ("WARNING/REPAIRABLE", "warning"),
        ("WARNING/HEALTH", "warning"),
        ("DELETED/MANUAL", "deleted"),
        ("DELETED/DUPE", "deleted"),
        ("DELETED/COPY", "deleted"),
        ("DELETED/GOOD", "deleted"),
        ("FAILURE/PAR", "failed"),
        ("FAILURE/UNPACK", "failed"),
        ("FAILURE/MOVE", "failed"),
        ("FAILURE/SCAN", "failed"),
        ("FAILURE/BAD", "failed"),
        ("FAILURE/HEALTH", "failed"),
        ("MYSTERY/ALL", "unknown"),
    ],
)
def test_a_history_status_maps_to_its_phase(status: str, phase: str) -> None:
    assert history_phase(status) == phase


async def test_a_queued_nzb_reports_its_phase_and_raw_status() -> None:
    progress = await _fetch(FakeNzbget(queue=[queue_item(Status="QUEUED")]))
    assert (progress.phase, progress.client_status) == ("queued", "QUEUED")


async def test_a_history_entry_reports_its_final_status_verbatim() -> None:
    progress = await _fetch(FakeNzbget(history=[history_item(status="WARNING/PASSWORD")]))
    assert (progress.phase, progress.client_status, progress.final_status) == (
        "warning",
        "WARNING/PASSWORD",
        "WARNING/PASSWORD",
    )


async def test_an_nzb_in_neither_list_is_unknown() -> None:
    fake = FakeNzbget(queue=[queue_item(99)], history=[history_item(98)])
    progress = await _fetch(fake)
    assert progress.phase == "unknown"
    assert (progress.client, progress.download_id) == ("nzbget", "12")


async def test_an_unknown_nzb_has_no_values() -> None:
    progress = await _fetch(FakeNzbget())
    assert progress.model_dump(
        exclude={"client", "download_id", "phase", "checked_at", "messages", "saved"}
    ) == {
        name: None
        for name in [
            "client_status",
            "total_bytes",
            "downloaded_bytes",
            "remaining_bytes",
            "percent",
            "download_rate_bps",
            "eta_seconds",
            "health_permille",
            "post_stage",
            "post_stage_progress_permille",
            "post_info",
            "final_status",
        ]
    }
    assert progress.messages == []


async def test_the_queue_is_searched_before_the_history() -> None:
    fake = FakeNzbget(queue=[queue_item()], history=[history_item()])
    assert (await _fetch(fake)).phase == "downloading"
    assert "history" not in fake.methods


async def test_the_nzb_is_found_among_other_entries() -> None:
    fake = FakeNzbget(queue=[queue_item(11, Status="PAUSED"), queue_item(12), queue_item(13)])
    assert (await _fetch(fake)).phase == "downloading"


async def test_a_malformed_entry_is_ignored() -> None:
    fake = FakeNzbget(queue=[{"NZBID": "12"}, {"Status": "QUEUED"}, queue_item()])
    assert (await _fetch(fake)).phase == "downloading"


# --- sizes, percent, ETA, rate ----------------------------------------------------------------


def test_a_64_bit_value_is_low_plus_high_times_2_to_the_32() -> None:
    assert combine_64({"XLo": 5, "XHi": 3}, "X") == 5 + 3 * 2**32


def test_a_64_bit_value_without_high_part_is_the_low_part() -> None:
    assert combine_64({"XLo": 7}, "X") == 7


def test_a_missing_64_bit_value_is_none() -> None:
    assert combine_64({"XHi": 1}, "X") is None


async def test_sizes_above_4_gib_combine_both_halves() -> None:
    item = queue_item(
        FileSizeLo=1, FileSizeHi=3, RemainingSizeLo=0, RemainingSizeHi=1, DownloadedSizeLo=2,
        DownloadedSizeHi=2,
    )  # fmt: skip
    progress = await _fetch(FakeNzbget(queue=[item]))
    assert progress.total_bytes == 1 + 3 * 2**32
    assert progress.remaining_bytes == 2**32
    assert progress.downloaded_bytes == 2 + 2 * 2**32


async def test_percent_is_downloaded_share_with_one_decimal() -> None:
    item = queue_item(FileSizeLo=3000, RemainingSizeLo=1000)
    assert (await _fetch(FakeNzbget(queue=[item]))).percent == 66.7


async def test_percent_is_zero_when_nothing_is_downloaded_yet() -> None:
    item = queue_item(Status="QUEUED", FileSizeLo=3000, RemainingSizeLo=3000)
    assert (await _fetch(FakeNzbget(queue=[item]))).percent == 0.0


async def test_percent_is_unknown_when_the_total_is_zero() -> None:
    item = queue_item(FileSizeLo=0, RemainingSizeLo=0)
    assert (await _fetch(FakeNzbget(queue=[item]))).percent is None


async def test_percent_is_one_hundred_in_post_processing() -> None:
    item = queue_item(Status="UNPACKING", RemainingSizeLo=0, PostStageProgress=250)
    assert (await _fetch(FakeNzbget(queue=[item]))).percent == 100.0


async def test_percent_is_one_hundred_for_a_final_status() -> None:
    assert (await _fetch(FakeNzbget(history=[history_item()]))).percent == 100.0


async def test_eta_is_remaining_over_rate_while_downloading() -> None:
    item = queue_item(FileSizeLo=10_000, RemainingSizeLo=5_000)
    fake = FakeNzbget(queue=[item], status={"DownloadRateLo": 1_000})
    progress = await _fetch(fake)
    assert (progress.download_rate_bps, progress.eta_seconds) == (1_000, 5)


async def test_eta_rounds_down_to_whole_seconds() -> None:
    item = queue_item(RemainingSizeLo=2_999)
    progress = await _fetch(FakeNzbget(queue=[item], status={"DownloadRateLo": 1_000}))
    assert progress.eta_seconds == 2


async def test_there_is_no_eta_when_the_rate_is_zero() -> None:
    progress = await _fetch(FakeNzbget(queue=[queue_item()], status={"DownloadRateLo": 0}))
    assert (progress.download_rate_bps, progress.eta_seconds) == (0, None)


async def test_the_rate_combines_low_and_high_parts() -> None:
    fake = FakeNzbget(queue=[queue_item()], status={"DownloadRateLo": 5, "DownloadRateHi": 1})
    assert (await _fetch(fake)).download_rate_bps == 5 + 2**32


async def test_the_rate_falls_back_to_the_deprecated_field() -> None:
    fake = FakeNzbget(queue=[queue_item()], status={"DownloadRate": 4242})
    assert (await _fetch(fake)).download_rate_bps == 4242


async def test_a_failing_status_call_keeps_the_rest_of_the_answer() -> None:
    fake = FakeNzbget(queue=[queue_item()], failures={"status": "timeout"})
    progress = await _fetch(fake)
    assert (progress.phase, progress.download_rate_bps, progress.eta_seconds) == (
        "downloading",
        None,
        None,
    )


async def test_the_health_comes_from_the_entry() -> None:
    progress = await _fetch(FakeNzbget(queue=[queue_item(Health=875)]))
    assert progress.health_permille == 875


# --- post-processing --------------------------------------------------------------------------


async def test_post_processing_reports_stage_progress_and_info() -> None:
    item = queue_item(Status="UNPACKING", PostStageProgress=420, PostInfoText="Unpacking x.rar")
    progress = await _fetch(FakeNzbget(queue=[item]))
    assert progress.phase == "post_processing"
    assert progress.post_stage == "UNPACKING"
    assert progress.post_stage_progress_permille == 420
    assert progress.post_info == "Unpacking x.rar"


async def test_the_post_stage_is_empty_outside_post_processing() -> None:
    item = queue_item(PostStageProgress=420, PostInfoText="leftover")
    progress = await _fetch(FakeNzbget(queue=[item]))
    assert (progress.post_stage, progress.post_stage_progress_permille, progress.post_info) == (
        None,
        None,
        None,
    )


async def test_the_final_status_is_empty_while_in_the_queue() -> None:
    assert (await _fetch(FakeNzbget(queue=[queue_item()]))).final_status is None


async def test_post_info_is_cleaned_and_capped() -> None:
    item = queue_item(Status="REPAIRING", PostInfoText="\x1b[31mRepair\x00 " + "x" * 600)
    info = (await _fetch(FakeNzbget(queue=[item]))).post_info
    assert info is not None
    assert len(info) == 500
    assert "\x1b" not in info
    assert "\x00" not in info


async def test_the_nzbget_password_is_masked_in_post_info() -> None:
    item = queue_item(Status="EXECUTING_SCRIPT", PostInfoText=f"login {NZBGET_PASSWORD} ok")
    info = (await _fetch(FakeNzbget(queue=[item]))).post_info
    assert info is not None
    assert NZBGET_PASSWORD not in info


# --- RPC calls --------------------------------------------------------------------------------


async def test_a_queued_nzb_costs_one_call_to_listgroups_with_zero_log_entries() -> None:
    fake = FakeNzbget(queue=[queue_item(Status="QUEUED")])
    await _fetch(fake)
    assert fake.calls == [("listgroups", [0])]


async def test_a_downloading_nzb_also_reads_the_status() -> None:
    fake = FakeNzbget(queue=[queue_item()])
    await _fetch(fake)
    assert fake.calls == [("listgroups", [0]), ("status", [])]


async def test_a_post_processing_nzb_does_not_read_the_status() -> None:
    fake = FakeNzbget(queue=[queue_item(Status="MOVING")])
    await _fetch(fake)
    assert fake.calls == [("listgroups", [0])]


async def test_a_finished_nzb_reads_the_history_without_hidden_entries() -> None:
    fake = FakeNzbget(history=[history_item()])
    await _fetch(fake)
    assert fake.calls == [("listgroups", [0]), ("history", [False])]


async def test_the_log_is_read_only_when_the_entry_has_messages() -> None:
    fake = FakeNzbget(queue=[queue_item(Status="PAUSED", MessageCount=0)])
    await _fetch(fake)
    assert "loadlog" not in fake.methods


async def test_the_log_is_read_with_the_nzbid_and_the_last_50_entries() -> None:
    fake = FakeNzbget(queue=[queue_item(Status="PAUSED", MessageCount=3)])
    await _fetch(fake)
    assert fake.calls[-1] == ("loadlog", [12, 0, 50])
    assert LOG_ENTRIES == 50


async def test_the_log_of_a_history_entry_is_read_too() -> None:
    fake = FakeNzbget(history=[history_item(MessageCount=2)])
    await _fetch(fake)
    assert fake.calls[-1] == ("loadlog", [12, 0, 50])


async def test_the_saved_nzbget_settings_are_handed_to_the_transport() -> None:
    fake = FakeNzbget(queue=[queue_item(Status="QUEUED")])
    await _fetch(fake)
    assert fake.settings_seen == [SETTINGS]


async def test_the_lists_are_read_with_a_larger_response_cap() -> None:
    fake = FakeNzbget(history=[history_item()])
    await _fetch(fake)
    assert fake.max_bytes_seen["listgroups"] == MAX_LIST_RESPONSE_BYTES
    assert fake.max_bytes_seen["history"] == MAX_LIST_RESPONSE_BYTES
    assert MAX_LIST_RESPONSE_BYTES > 64 * 1024


# --- messages ---------------------------------------------------------------------------------


async def test_only_warnings_and_errors_are_kept() -> None:
    log = _log([(1, "INFO", "i"), (2, "WARNING", "w"), (3, "DEBUG", "d"), (4, "ERROR", "e")])
    progress = await _fetch(FakeNzbget(queue=[queue_item(MessageCount=4)], log=log))
    assert [(m.kind, m.text) for m in progress.messages] == [("warning", "w"), ("error", "e")]


async def test_messages_are_ordered_oldest_first_newest_last() -> None:
    log = _log([(7, "ERROR", "third"), (5, "WARNING", "first"), (6, "ERROR", "second")])
    progress = await _fetch(FakeNzbget(queue=[queue_item(MessageCount=3)], log=log))
    assert [m.text for m in progress.messages] == ["first", "second", "third"]


async def test_a_message_time_is_an_utc_datetime() -> None:
    log = [{"ID": 1, "Kind": "ERROR", "Time": 1_768_000_000, "Text": "boom"}]
    progress = await _fetch(FakeNzbget(queue=[queue_item(MessageCount=1)], log=log))
    assert progress.messages[0].time == datetime.fromtimestamp(1_768_000_000, UTC)


async def test_a_long_message_is_cut_to_500_characters() -> None:
    log = _log([(1, "ERROR", "y" * 900)])
    progress = await _fetch(FakeNzbget(queue=[queue_item(MessageCount=1)], log=log))
    assert len(progress.messages[0].text) == 500


async def test_control_characters_are_stripped_from_messages() -> None:
    log = _log([(1, "WARNING", "bad\x00 \x1b[31mred\x1b[0m\x07 text\r\n")])
    progress = await _fetch(FakeNzbget(queue=[queue_item(MessageCount=1)], log=log))
    assert progress.messages[0].text == "bad red text"


async def test_the_nzbget_password_is_masked_in_messages() -> None:
    log = _log([(1, "ERROR", f"auth {NZBGET_PASSWORD} refused")])
    progress = await _fetch(FakeNzbget(queue=[queue_item(MessageCount=1)], log=log))
    assert NZBGET_PASSWORD not in progress.messages[0].text


async def test_malformed_log_entries_are_ignored() -> None:
    log: list[Any] = ["x", {"Kind": "ERROR"}, {"Kind": "ERROR", "Time": 1, "Text": ""}]
    log += _log([(1, "ERROR", "kept")])
    progress = await _fetch(FakeNzbget(queue=[queue_item(MessageCount=1)], log=log))
    assert [m.text for m in progress.messages] == ["kept"]


async def test_a_failing_log_call_keeps_the_rest_of_the_answer() -> None:
    fake = FakeNzbget(
        queue=[queue_item(Status="PAUSED", MessageCount=2)], failures={"loadlog": "timeout"}
    )
    progress = await _fetch(fake)
    assert (progress.phase, progress.messages) == ("paused", [])


# --- errors -----------------------------------------------------------------------------------


@pytest.mark.parametrize("method", ["listgroups", "history"])
async def test_an_unreachable_nzbget_is_a_diagnostic(method: str) -> None:
    fake = FakeNzbget(failures={method: "connection_refused"})
    with pytest.raises(NzbgetProgressError) as caught:
        await _fetch(fake)
    assert caught.value.diagnostic == "connection_refused"


async def test_an_authentication_failure_is_a_diagnostic() -> None:
    with pytest.raises(NzbgetProgressError) as caught:
        await _fetch(FakeNzbget(failures={"listgroups": "auth_failed"}))
    assert caught.value.diagnostic == "auth_failed"


async def test_a_reply_that_is_not_json_is_an_invalid_response() -> None:
    with pytest.raises(NzbgetProgressError) as caught:
        await _fetch(FakeNzbget(raw_bodies={"listgroups": b"<html>nope</html>"}))
    assert caught.value.diagnostic == "invalid_response"


async def test_a_reply_without_result_is_an_invalid_response() -> None:
    with pytest.raises(NzbgetProgressError) as caught:
        await _fetch(FakeNzbget(raw_bodies={"listgroups": b'{"error": {"code": 1}}'}))
    assert caught.value.diagnostic == "invalid_response"


async def test_a_result_that_is_not_a_list_is_an_invalid_response() -> None:
    with pytest.raises(NzbgetProgressError) as caught:
        await _fetch(FakeNzbget(raw_bodies={"listgroups": b'{"result": {"a": 1}}'}))
    assert caught.value.diagnostic == "invalid_response"


def test_the_error_carries_only_the_diagnostic_code() -> None:
    assert str(NzbgetProgressError("timeout")) == "timeout"
