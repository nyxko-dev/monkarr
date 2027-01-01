"""Download monitor and stored download state (ADR 0014, R20), with a fake NZBGet and a fake clock.

Nothing waits for the real 15 s: the tests call `DownloadMonitor.poll_once` themselves.
"""

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.api_models import ConnectionDiagnostic
from app.nzbget_rpc import RpcReply
from app.services import ServiceOptions, Services
from app.settings_models import AppSettings, NzbgetSettings
from tests.conftest import FakeBinary
from tests.db_support import raw_execute, raw_query
from tests.nzbget_fakes import FakeNzbget, history_item, queue_item
from tests.queue_support import (
    Factory,
    FakePusher,
    Indexer,
    Upstream,
    build_indexer,
    call_in_app,
    launch,
)

START = datetime(2026, 1, 12, 21, 0, tzinfo=UTC)
NZBGET_ID = 41  # what the fake NZBGet pusher answers


@dataclass
class Moment:
    """The application's wall clock, moved by the tests."""

    value: datetime = START


@pytest.fixture
def moment(service_options: ServiceOptions) -> Moment:
    holder = Moment()
    service_options.now = lambda: holder.value
    service_options.download_poll_seconds = 3600.0  # the tests poll by hand
    return holder


@pytest.fixture
def nzbget() -> FakeNzbget:
    return FakeNzbget(queue=[queue_item(NZBGET_ID)])


@pytest.fixture
def indexer(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    stored_settings: AppSettings,
    fake_binary: FakeBinary,
    nzbget: FakeNzbget,
    moment: Moment,
) -> Indexer:
    return build_indexer(
        client_factory, service_options, upstream, pusher, fake_binary, worker=True, nzbget=nzbget
    )


def _sent(indexer: Indexer) -> int:
    item_id: int = launch(indexer)["id"]
    indexer.wait_status(item_id, "sent_to_client")
    return item_id


def _poll(indexer: Indexer) -> int:
    services: Services = indexer.client.app.state.services  # type: ignore[attr-defined]
    updated: int = call_in_app(indexer, services.download_monitor.poll_once)
    return updated


def _snapshot(data_dir: Path, item_id: int) -> dict[str, Any]:
    rows = raw_query(data_dir, "SELECT download_snapshot FROM rss_items WHERE id = ?", (item_id,))
    stored: dict[str, Any] = json.loads(rows[0][0])
    return stored


def _url(item_id: int) -> str:
    return f"/api/queue/{item_id}/download"


# --- the monitor stores what NZBGet says --------------------------------------------------------


def test_the_phase_is_stored_while_downloading(indexer: Indexer) -> None:
    item_id = _sent(indexer)
    assert _poll(indexer) == 1
    entry = indexer.queue_item(item_id)
    assert (entry["download_phase"], entry["download_gone"]) == ("downloading", False)


def test_an_entry_never_polled_has_no_phase(indexer: Indexer) -> None:
    entry = indexer.queue_item(_sent(indexer))
    assert (entry["download_phase"], entry["download_gone"]) == (None, False)


def test_the_snapshot_is_the_whole_progress_with_the_nzbget_messages(
    indexer: Indexer, nzbget: FakeNzbget, data_dir: Path
) -> None:
    nzbget.queue = [queue_item(NZBGET_ID, Status="PAUSED", MessageCount=1)]
    nzbget.log = [{"ID": 1, "Kind": "WARNING", "Time": 1_768_000_000, "Text": "attention"}]
    item_id = _sent(indexer)
    _poll(indexer)
    stored = _snapshot(data_dir, item_id)
    assert (stored["phase"], stored["saved"]) == ("paused", False)
    assert [m["text"] for m in stored["messages"]] == ["attention"]


def test_the_last_check_time_is_stored(indexer: Indexer, data_dir: Path, moment: Moment) -> None:
    item_id = _sent(indexer)
    moment.value = START + timedelta(minutes=5)
    _poll(indexer)
    rows = raw_query(data_dir, "SELECT download_checked_at FROM rss_items WHERE id = ?", (item_id,))
    assert rows[0][0] == "2026-01-12T21:05:00Z"


def test_the_phase_follows_nzbget_from_one_round_to_the_next(
    indexer: Indexer, nzbget: FakeNzbget
) -> None:
    item_id = _sent(indexer)
    _poll(indexer)
    nzbget.queue = [queue_item(NZBGET_ID, Status="UNPACKING")]
    _poll(indexer)
    assert indexer.queue_item(item_id)["download_phase"] == "post_processing"


@pytest.mark.parametrize(
    ("status", "phase"),
    [
        ("SUCCESS/ALL", "completed"),
        ("WARNING/HEALTH", "warning"),
        ("FAILURE/PAR", "failed"),
        ("DELETED/MANUAL", "deleted"),
    ],
)
def test_a_final_phase_settles_the_entry_and_stops_the_polling(
    indexer: Indexer, nzbget: FakeNzbget, status: str, phase: str
) -> None:
    item_id = _sent(indexer)
    nzbget.queue = []
    nzbget.history = [history_item(NZBGET_ID, status)]
    _poll(indexer)
    assert indexer.queue_item(item_id)["download_phase"] == phase
    nzbget.calls.clear()
    assert _poll(indexer) == 0
    assert nzbget.calls == []


def test_a_non_final_phase_is_polled_again(indexer: Indexer, nzbget: FakeNzbget) -> None:
    _sent(indexer)
    _poll(indexer)
    nzbget.calls.clear()
    _poll(indexer)
    assert nzbget.methods[0] == "listgroups"


# --- gone ---------------------------------------------------------------------------------------


def test_an_nzb_nzbget_forgot_is_settled_as_gone(indexer: Indexer, nzbget: FakeNzbget) -> None:
    item_id = _sent(indexer)
    _poll(indexer)
    nzbget.queue = []
    _poll(indexer)
    assert indexer.queue_item(item_id)["download_gone"] is True


def test_a_gone_entry_keeps_its_last_phase(indexer: Indexer, nzbget: FakeNzbget) -> None:
    item_id = _sent(indexer)
    _poll(indexer)
    nzbget.queue = []
    _poll(indexer)
    assert indexer.queue_item(item_id)["download_phase"] == "downloading"


def test_a_gone_entry_keeps_its_last_snapshot(
    indexer: Indexer, nzbget: FakeNzbget, data_dir: Path
) -> None:
    item_id = _sent(indexer)
    _poll(indexer)
    before = _snapshot(data_dir, item_id)
    nzbget.queue = []
    _poll(indexer)
    assert _snapshot(data_dir, item_id) == before


def test_a_gone_entry_is_not_polled_any_more(indexer: Indexer, nzbget: FakeNzbget) -> None:
    _sent(indexer)
    nzbget.queue = []
    _poll(indexer)
    nzbget.calls.clear()
    assert _poll(indexer) == 0
    assert nzbget.calls == []


def test_an_nzb_never_seen_and_already_forgotten_is_gone_without_a_phase(
    indexer: Indexer, nzbget: FakeNzbget
) -> None:
    item_id = _sent(indexer)
    nzbget.queue = []
    _poll(indexer)
    entry = indexer.queue_item(item_id)
    assert (entry["download_phase"], entry["download_gone"]) == (None, True)


# --- NZBGet errors ------------------------------------------------------------------------------


@pytest.mark.parametrize("diagnostic", ["connection_refused", "auth_failed", "timeout"])
def test_an_nzbget_error_keeps_the_state(
    indexer: Indexer, nzbget: FakeNzbget, data_dir: Path, diagnostic: ConnectionDiagnostic
) -> None:
    item_id = _sent(indexer)
    _poll(indexer)
    before = (indexer.queue_item(item_id), _snapshot(data_dir, item_id))
    nzbget.failures = {"listgroups": diagnostic}
    assert _poll(indexer) == 0
    assert (indexer.queue_item(item_id), _snapshot(data_dir, item_id)) == before


def test_an_nzbget_error_is_not_taken_for_a_forgotten_download(
    indexer: Indexer, nzbget: FakeNzbget
) -> None:
    item_id = _sent(indexer)
    nzbget.failures = {"history": "timeout"}
    nzbget.queue = []
    _poll(indexer)
    assert indexer.queue_item(item_id)["download_gone"] is False


def test_the_entry_is_read_again_after_an_error(indexer: Indexer, nzbget: FakeNzbget) -> None:
    item_id = _sent(indexer)
    nzbget.failures = {"listgroups": "timeout"}
    _poll(indexer)
    nzbget.failures = {}
    _poll(indexer)
    assert indexer.queue_item(item_id)["download_phase"] == "downloading"


def test_nothing_is_read_when_nzbget_is_not_configured(
    indexer: Indexer, nzbget: FakeNzbget, data_dir: Path
) -> None:
    _sent(indexer)
    raw_execute(data_dir, "DELETE FROM app_settings WHERE section = 'nzbget' AND key = 'username'")
    nzbget.calls.clear()
    assert _poll(indexer) == 0
    assert nzbget.calls == []


# --- 7 days -------------------------------------------------------------------------------------


def test_an_entry_sent_just_under_7_days_ago_is_still_followed(
    indexer: Indexer, nzbget: FakeNzbget, moment: Moment
) -> None:
    _sent(indexer)
    moment.value = START + timedelta(days=7) - timedelta(seconds=1)
    assert _poll(indexer) == 1
    assert nzbget.calls


def test_an_entry_sent_more_than_7_days_ago_is_not_followed(
    indexer: Indexer, nzbget: FakeNzbget, moment: Moment
) -> None:
    item_id = _sent(indexer)
    nzbget.calls.clear()  # the version read before the send (ADR 0024)
    moment.value = START + timedelta(days=7, seconds=1)
    assert _poll(indexer) == 0
    assert nzbget.calls == []
    assert indexer.queue_item(item_id)["download_phase"] is None


# --- the monitor never delays a search ----------------------------------------------------------


class _HangingNzbget:
    """An NZBGet that never answers: every read of the monitor stays pending."""

    def __init__(self) -> None:
        self.calls = 0

    async def __call__(
        self, settings: NzbgetSettings, payload: bytes, timeout: float, *, max_bytes: int
    ) -> RpcReply:
        self.calls += 1
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


def test_a_hanging_monitor_never_delays_a_queued_search(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    stored_settings: AppSettings,
    fake_binary: FakeBinary,
) -> None:
    hanging = _HangingNzbget()
    service_options.download_poll_seconds = 0.02
    indexer = build_indexer(
        client_factory, service_options, upstream, pusher, fake_binary, worker=True, nzbget=hanging
    )
    first = _sent(indexer)
    indexer.wait_status(first, "sent_to_client")
    deadline = datetime.now(UTC) + timedelta(seconds=10)
    while hanging.calls == 0 and datetime.now(UTC) < deadline:
        indexer.client.get("/api/queue")  # lets the app's loop run the monitor
    assert hanging.calls >= 1  # the monitor is stuck on the first entry
    second = launch(indexer)["id"]
    assert indexer.wait_status(second, "sent_to_client")["download_id"] == str(NZBGET_ID)


# --- GET /api/queue/{id}/download ---------------------------------------------------------------


def test_the_download_endpoint_answers_live_when_nzbget_knows_the_nzb(indexer: Indexer) -> None:
    body = indexer.client.get(_url(_sent(indexer))).json()
    assert (body["phase"], body["saved"]) == ("downloading", False)


def test_a_live_answer_is_stored_too(indexer: Indexer, data_dir: Path) -> None:
    item_id = _sent(indexer)
    indexer.client.get(_url(item_id))
    assert indexer.queue_item(item_id)["download_phase"] == "downloading"
    assert _snapshot(data_dir, item_id)["phase"] == "downloading"


def test_the_stored_snapshot_is_answered_when_nzbget_forgot_the_nzb(
    indexer: Indexer, nzbget: FakeNzbget, moment: Moment
) -> None:
    item_id = _sent(indexer)
    _poll(indexer)
    nzbget.queue = []
    moment.value = START + timedelta(hours=1)  # past the 1 s cache of live answers
    body = indexer.client.get(_url(item_id)).json()
    assert (body["phase"], body["saved"], body["download_id"]) == (
        "downloading",
        True,
        str(NZBGET_ID),
    )


def test_the_saved_answer_keeps_the_time_of_the_last_live_read(
    indexer: Indexer, nzbget: FakeNzbget, moment: Moment
) -> None:
    item_id = _sent(indexer)
    _poll(indexer)
    nzbget.queue = []
    moment.value = START + timedelta(hours=1)
    body = indexer.client.get(_url(item_id)).json()
    assert body["checked_at"] == "2026-01-12T21:00:00Z"


def test_the_saved_answer_is_given_after_the_entry_was_settled_as_gone(
    indexer: Indexer, nzbget: FakeNzbget
) -> None:
    item_id = _sent(indexer)
    _poll(indexer)
    nzbget.queue = []
    _poll(indexer)
    body = indexer.client.get(_url(item_id)).json()
    assert (body["saved"], body["phase"]) == (True, "downloading")


def test_a_forgotten_nzb_without_any_snapshot_is_a_404(
    indexer: Indexer, nzbget: FakeNzbget
) -> None:
    item_id = _sent(indexer)
    nzbget.queue = []
    response = indexer.client.get(_url(item_id))
    assert (response.status_code, response.json()["error"]["code"]) == (404, "download_not_found")


def test_an_unreadable_nzbget_is_still_a_502_even_with_a_snapshot(
    indexer: Indexer, nzbget: FakeNzbget, moment: Moment
) -> None:
    item_id = _sent(indexer)
    _poll(indexer)
    nzbget.failures = {"listgroups": "timeout"}
    moment.value = START + timedelta(hours=1)
    assert indexer.client.get(_url(item_id)).status_code == 502
