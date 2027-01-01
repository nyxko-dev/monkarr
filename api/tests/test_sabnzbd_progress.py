"""Progress of a sent NZB read from SABnzbd (ADR 0022): phases, figures, messages. No network."""

from datetime import UTC, datetime

import pytest
from pydantic import SecretStr

from app.download_client import DownloadClientError
from app.download_models import DownloadPhase, DownloadProgress
from app.redaction import MASK
from app.sabnzbd_client import SabnzbdClient
from app.sabnzbd_progress import MIB, parse_timeleft
from app.settings_models import SabnzbdSettings
from tests.sabnzbd_fakes import API_KEY, NZO_ID, FakeSabnzbd, history_slot, queue_slot

NOW = datetime(2026, 1, 12, 21, 0, tzinfo=UTC)
SETTINGS = SabnzbdSettings(api_key=SecretStr(API_KEY))


async def _find(fake: FakeSabnzbd, nzo_id: str = NZO_ID) -> DownloadProgress | None:
    return await SabnzbdClient(SETTINGS, fake).find(nzo_id, NOW)


async def _found(fake: FakeSabnzbd) -> DownloadProgress:
    progress = await _find(fake)
    assert progress is not None
    return progress


# --- phases -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "phase"),
    [
        ("Queued", "queued"),
        ("Grabbing", "queued"),
        ("Propagating", "queued"),
        ("Paused", "paused"),
        ("Downloading", "downloading"),
        ("Fetching", "downloading"),
        ("Checking", "downloading"),
        ("Something", "unknown"),
    ],
)
async def test_a_queue_status_maps_to_its_phase(status: str, phase: DownloadPhase) -> None:
    progress = await _found(FakeSabnzbd(queue=[queue_slot(status=status)]))
    assert (progress.phase, progress.client_status) == (phase, status)


@pytest.mark.parametrize(
    "status",
    [
        "Queued",
        "QuickCheck",
        "Verifying",
        "Repairing",
        "Fetching",
        "Extracting",
        "Moving",
        "Running",
    ],
)
async def test_a_history_job_in_post_processing_is_post_processing(status: str) -> None:
    progress = await _found(FakeSabnzbd(history=[history_slot(status=status)]))
    assert (progress.phase, progress.post_stage, progress.final_status) == (
        "post_processing",
        status,
        None,
    )


@pytest.mark.parametrize(("status", "phase"), [("Completed", "completed"), ("Failed", "failed")])
async def test_a_finished_history_job_reports_its_final_status(
    status: str, phase: DownloadPhase
) -> None:
    progress = await _found(FakeSabnzbd(history=[history_slot(status=status)]))
    assert (progress.phase, progress.final_status) == (phase, status)


async def test_the_progress_names_its_client_and_id() -> None:
    progress = await _found(FakeSabnzbd(queue=[queue_slot()]))
    assert (progress.client, progress.download_id) == ("sabnzbd", NZO_ID)


# --- lookup -------------------------------------------------------------------------------------


async def test_the_queue_is_read_first_and_filtered_by_the_id() -> None:
    fake = FakeSabnzbd(queue=[queue_slot()])
    await _find(fake)
    assert (fake.modes, fake.params_of("queue")[0]["nzo_ids"]) == (["queue"], NZO_ID)


async def test_the_history_is_read_when_the_queue_does_not_have_the_job() -> None:
    fake = FakeSabnzbd(history=[history_slot()])
    await _find(fake)
    assert fake.modes == ["queue", "history"]


async def test_a_slot_of_another_job_is_not_taken() -> None:
    """An older SABnzbd may ignore the `nzo_ids` filter: the id is matched again."""
    fake = FakeSabnzbd(queue=[queue_slot("SABnzbd_nzo_other")], history=[history_slot("other")])
    assert await _find(fake) is None


async def test_a_job_in_neither_list_is_none() -> None:
    assert await _find(FakeSabnzbd()) is None


async def test_an_invalid_stored_id_is_never_sent() -> None:
    fake = FakeSabnzbd()
    assert (await _find(fake, "bad id&mode=shutdown"), fake.calls) == (None, [])


async def test_an_unreachable_sabnzbd_raises_a_client_error() -> None:
    with pytest.raises(DownloadClientError) as raised:
        await _find(FakeSabnzbd(failures={"queue": "timeout"}))
    assert raised.value.diagnostic == "timeout"


async def test_a_wrong_api_key_is_auth_failed() -> None:
    with pytest.raises(DownloadClientError) as raised:
        await _find(FakeSabnzbd(replies={"queue": {"status": False, "error": "API Key Incorrect"}}))
    assert raised.value.diagnostic == "auth_failed"


async def test_an_api_key_refused_with_http_403_is_auth_failed() -> None:
    with pytest.raises(DownloadClientError) as raised:
        await _find(FakeSabnzbd(failures={"queue": "auth_failed"}))
    assert raised.value.diagnostic == "auth_failed"


async def test_a_job_of_a_paused_queue_is_paused() -> None:
    fake = FakeSabnzbd(queue=[queue_slot(status="Queued")], queue_paused=True)
    assert (await _found(fake)).phase == "paused"


async def test_a_queued_job_of_a_running_queue_stays_queued() -> None:
    assert (await _found(FakeSabnzbd(queue=[queue_slot(status="Queued")]))).phase == "queued"


async def test_a_job_failed_before_any_data_has_no_size_and_no_percent() -> None:
    slot = history_slot(status="Failed", bytes=0, downloaded=0)
    progress = await _found(FakeSabnzbd(history=[slot]))
    assert (progress.total_bytes, progress.downloaded_bytes, progress.percent) == (None, None, None)


async def test_a_job_failed_midway_gives_the_share_downloaded() -> None:
    slot = history_slot(status="Failed", bytes=4000, downloaded=1000)
    progress = await _found(FakeSabnzbd(history=[slot]))
    assert (progress.total_bytes, progress.downloaded_bytes, progress.percent) == (4000, 1000, 25.0)


async def test_the_failure_message_is_not_repeated_as_a_stage_line() -> None:
    failure = "Download failed - Not on your server(s)"
    stages = [{"name": "Download", "actions": ["1 articles were missing", failure]}]
    slot = history_slot(status="Failed", fail_message=failure, stage_log=stages)
    progress = await _found(FakeSabnzbd(history=[slot]))
    assert [(m.kind, m.text) for m in progress.messages] == [
        ("info", "Download: 1 articles were missing"),
        ("error", failure),
    ]


async def test_a_sabnzbd_5_uuid_job_id_is_followed() -> None:
    nzo_id = "00000000-0000-4000-8000-00000000f1c7"
    progress = await _find(FakeSabnzbd(queue=[queue_slot(nzo_id)]), nzo_id)
    assert progress is not None and progress.download_id == nzo_id


async def test_a_reply_without_slots_is_invalid() -> None:
    with pytest.raises(DownloadClientError) as raised:
        await _find(FakeSabnzbd(replies={"queue": {"queue": {}}}))
    assert raised.value.diagnostic == "invalid_response"


# --- figures ------------------------------------------------------------------------------------


async def test_the_sizes_are_read_from_the_megabytes() -> None:
    progress = await _found(FakeSabnzbd(queue=[queue_slot(mb="1024.00", mbleft="256.00")]))
    assert (progress.total_bytes, progress.remaining_bytes, progress.downloaded_bytes) == (
        1024 * MIB,
        256 * MIB,
        768 * MIB,
    )


async def test_the_percent_is_computed_from_the_sizes() -> None:
    progress = await _found(FakeSabnzbd(queue=[queue_slot(mb="1000", mbleft="333")]))
    assert progress.percent == 66.7


async def test_the_speed_and_time_left_are_given_while_downloading() -> None:
    fake = FakeSabnzbd(queue=[queue_slot(timeleft="1:02:03")], kbpersec="2048.0")
    progress = await _found(fake)
    assert (progress.download_rate_bps, progress.eta_seconds) == (2048 * 1024, 3723)


async def test_a_paused_job_has_no_speed_nor_time_left() -> None:
    progress = await _found(FakeSabnzbd(queue=[queue_slot(status="Paused")]))
    assert (progress.download_rate_bps, progress.eta_seconds) == (None, None)


async def test_the_health_is_estimated_from_the_missing_megabytes() -> None:
    progress = await _found(FakeSabnzbd(queue=[queue_slot(mb="1000", mbmissing="25")]))
    assert progress.health_permille == 975


async def test_the_post_processing_progress_is_not_reported() -> None:
    progress = await _found(FakeSabnzbd(history=[history_slot(status="Extracting")]))
    assert progress.post_stage_progress_permille is None


async def test_the_action_line_is_the_post_processing_info() -> None:
    slot = history_slot(status="Extracting", action_line="Unpacking 3/10")
    progress = await _found(FakeSabnzbd(history=[slot]))
    assert progress.post_info == "Unpacking 3/10"


async def test_a_history_job_gives_its_size() -> None:
    progress = await _found(FakeSabnzbd(history=[history_slot(bytes=5000, downloaded=4000)]))
    assert (progress.total_bytes, progress.downloaded_bytes, progress.percent) == (
        5000,
        4000,
        100.0,
    )


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("0:08:32", 512), ("12:00:00", 43200), ("1:00:00:05", 86405), ("", None), ("a:b:c", None)],
)
def test_the_time_left_is_parsed(text: str, seconds: int | None) -> None:
    assert parse_timeleft(text) == seconds


@pytest.mark.parametrize("value", ["-5", "nan", "inf", "x", True])
async def test_an_invalid_size_is_unknown(value: object) -> None:
    progress = await _found(FakeSabnzbd(queue=[queue_slot(mb=value)]))
    assert progress.total_bytes is None


# --- messages -----------------------------------------------------------------------------------


async def test_the_labels_of_a_queued_job_are_warnings() -> None:
    progress = await _found(FakeSabnzbd(queue=[queue_slot(labels=["DUPLICATE", "ENCRYPTED"])]))
    assert [(m.kind, m.text) for m in progress.messages] == [
        ("warning", "DUPLICATE"),
        ("warning", "ENCRYPTED"),
    ]


async def test_the_stage_lines_are_info_and_the_failure_an_error_last() -> None:
    slot = history_slot(
        status="Failed",
        stage_log=[{"name": "Repair", "actions": ["Repair failed, not enough repair blocks"]}],
        fail_message="Repair failed",
    )
    progress = await _found(FakeSabnzbd(history=[slot]))
    assert [(m.kind, m.text) for m in progress.messages] == [
        ("info", "Repair: Repair failed, not enough repair blocks"),
        ("error", "Repair failed"),
    ]


async def test_the_messages_are_dated_when_the_job_completed() -> None:
    slot = history_slot(fail_message="Failed", completed=1768251600)
    progress = await _found(FakeSabnzbd(history=[slot]))
    assert progress.messages[0].time == datetime.fromtimestamp(1768251600, UTC)


async def test_at_most_fifty_messages_are_kept_the_newest() -> None:
    actions = [f"line {index}" for index in range(80)]
    slot = history_slot(stage_log=[{"name": "Unpack", "actions": actions}])
    progress = await _found(FakeSabnzbd(history=[slot]))
    assert (len(progress.messages), progress.messages[-1].text) == (50, "Unpack: line 79")


async def test_the_api_key_is_masked_in_the_messages() -> None:
    slot = history_slot(fail_message=f"script failed with {API_KEY}")
    progress = await _found(FakeSabnzbd(history=[slot]))
    assert progress.messages[0].text == f"script failed with {MASK}"


async def test_control_characters_are_stripped_from_the_messages() -> None:
    slot = history_slot(fail_message="bad\x1b[31m text\x00")
    progress = await _found(FakeSabnzbd(history=[slot]))
    assert "\x1b" not in progress.messages[0].text and "\x00" not in progress.messages[0].text
