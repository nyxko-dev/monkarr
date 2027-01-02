"""Cancel at every step (ADR 0020): stop a download in NZBGet, cancel an entry being sent.

Fake NZBGet transport and fake pusher: no real network. The pusher answers NZBID 41.
"""

import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.config_store import ConfigStore
from app.services import ServiceOptions
from app.settings_models import AppSettings
from tests.conftest import FakeSearch
from tests.db_support import raw_execute
from tests.nzbget_fakes import FakeNzbget, history_item, queue_item
from tests.queue_support import Factory, FakePusher, Indexer, Upstream, build_indexer, launch

NOW = datetime(2026, 1, 12, 21, 0, tzinfo=UTC)
NZBGET_ID = 41


@pytest.fixture
def nzbget(service_options: ServiceOptions) -> FakeNzbget:
    fake = FakeNzbget(queue=[queue_item(NZBGET_ID)])
    service_options.now = lambda: NOW
    return fake


@pytest.fixture
def indexer(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    stored_settings: AppSettings,
    fake_search: FakeSearch,
    nzbget: FakeNzbget,
) -> Indexer:
    return build_indexer(
        client_factory, service_options, upstream, pusher, fake_search, worker=True, nzbget=nzbget
    )


def _sent(indexer: Indexer) -> int:
    item_id: int = launch(indexer)["id"]
    indexer.wait_status(item_id, "sent_to_client")
    return item_id


def _cancel(indexer: Indexer, item_id: int) -> Any:
    return indexer.client.post(f"/api/queue/{item_id}/cancel", headers=indexer.csrf)


def _log(indexer: Indexer, item_id: int) -> list[str]:
    lines = indexer.client.get(f"/api/queue/{item_id}/logs").json()["lines"]
    return [line["message"] for line in lines]


def _wait(condition: Any, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError("condition not reached")


# --- stop a download ----------------------------------------------------------------------------


@pytest.mark.parametrize("status", ["QUEUED", "DOWNLOADING", "PAUSED"])
def test_stopping_a_download_in_the_queue_deletes_it_in_nzbget(
    indexer: Indexer, nzbget: FakeNzbget, status: str
) -> None:
    nzbget.queue = [queue_item(NZBGET_ID, Status=status)]
    item_id = _sent(indexer)
    assert _cancel(indexer, item_id).status_code == 200
    assert nzbget.edits == [["GroupDelete", "", [NZBGET_ID]]]


def test_a_stopped_download_makes_the_entry_cancelled(indexer: Indexer) -> None:
    item_id = _sent(indexer)
    body = _cancel(indexer, item_id).json()
    assert (body["status"], body["download_id"], body["error_code"]) == (
        "cancelled",
        str(NZBGET_ID),
        None,
    )
    assert body["finished_at"] == "2026-01-12T21:00:00Z"


def test_stopping_a_download_in_post_processing_cancels_the_post_job(
    indexer: Indexer, nzbget: FakeNzbget
) -> None:
    nzbget.queue = [queue_item(NZBGET_ID, Status="PP_QUEUED")]
    item_id = _sent(indexer)
    assert _cancel(indexer, item_id).status_code == 200
    assert nzbget.edits == [["PostDelete", "", [NZBGET_ID]]]


def test_the_command_follows_the_live_phase_not_the_stored_one(
    indexer: Indexer, nzbget: FakeNzbget
) -> None:
    item_id = _sent(indexer)
    indexer.client.get(f"/api/queue/{item_id}/download")  # stores `downloading`
    nzbget.queue = [queue_item(NZBGET_ID, Status="UNPACKING")]
    _cancel(indexer, item_id)
    assert nzbget.edits == [["PostDelete", "", [NZBGET_ID]]]


def test_a_stopped_download_is_written_in_the_entry_log(indexer: Indexer) -> None:
    item_id = _sent(indexer)
    _cancel(indexer, item_id)
    assert _log(indexer, item_id)[-1] == f"Download stopped: deleted in NZBGet (id {NZBGET_ID})"


def test_a_download_already_over_cannot_be_stopped(indexer: Indexer, nzbget: FakeNzbget) -> None:
    item_id = _sent(indexer)
    nzbget.queue = []
    nzbget.history = [history_item(NZBGET_ID, "SUCCESS/ALL")]
    response = _cancel(indexer, item_id)
    assert (response.status_code, response.json()["error"]["code"]) == (
        409,
        "queue_item_not_cancellable",
    )
    assert nzbget.edits == []
    shown = indexer.queue_item(item_id)
    assert (shown["status"], shown["download_phase"]) == ("sent_to_client", "completed")


def test_a_download_nzbget_forgot_cannot_be_stopped(indexer: Indexer, nzbget: FakeNzbget) -> None:
    item_id = _sent(indexer)
    nzbget.queue = []
    assert _cancel(indexer, item_id).status_code == 409
    assert nzbget.edits == []
    shown = indexer.queue_item(item_id)
    assert (shown["status"], shown["download_gone"]) == ("sent_to_client", True)


def test_a_settled_download_is_refused_without_asking_nzbget(
    indexer: Indexer, nzbget: FakeNzbget, data_dir: Path
) -> None:
    item_id = _sent(indexer)
    raw_execute(data_dir, "UPDATE rss_items SET download_phase = 'failed' WHERE id = ?", (item_id,))
    nzbget.calls.clear()
    assert _cancel(indexer, item_id).status_code == 409
    assert nzbget.calls == []


def test_a_command_nzbget_refuses_leaves_the_entry_sent(
    indexer: Indexer, nzbget: FakeNzbget
) -> None:
    nzbget.edit_result = False
    item_id = _sent(indexer)
    assert _cancel(indexer, item_id).status_code == 409
    assert indexer.queue_item(item_id)["status"] == "sent_to_client"


@pytest.mark.parametrize("method", ["listgroups", "editqueue"])
def test_an_unreachable_nzbget_is_a_502_and_changes_nothing(
    indexer: Indexer, nzbget: FakeNzbget, method: str
) -> None:
    item_id = _sent(indexer)
    nzbget.failures[method] = "connection_refused"
    response = _cancel(indexer, item_id)
    error = response.json()["error"]
    assert (response.status_code, error["code"]) == (502, "download_stop_failed")
    assert error["details"] == {"diagnostic": "connection_refused"}
    assert indexer.queue_item(item_id)["status"] == "sent_to_client"


def test_a_download_cannot_be_stopped_without_nzbget_settings(
    indexer: Indexer, data_dir: Path, secret_key: str, settings: AppSettings
) -> None:
    item_id = _sent(indexer)
    unset = settings.nzbget.model_copy(update={"username": None})
    ConfigStore(data_dir, secret_key).save(settings.model_copy(update={"nzbget": unset}))
    response = _cancel(indexer, item_id)
    assert (response.status_code, response.json()["error"]["code"]) == (
        409,
        "client_not_configured",
    )


def test_a_stopped_download_can_be_retried(indexer: Indexer, pusher: FakePusher) -> None:
    item_id = _sent(indexer)
    _cancel(indexer, item_id)
    response = indexer.client.post(f"/api/queue/{item_id}/retry", headers=indexer.csrf)
    assert response.status_code == 200
    assert indexer.wait_status(item_id, "sent_to_client")["attempts"] == 2
    assert len(pusher.calls) == 2


def test_a_stopped_download_can_still_be_read(indexer: Indexer, nzbget: FakeNzbget) -> None:
    item_id = _sent(indexer)
    _cancel(indexer, item_id)
    nzbget.queue = []
    nzbget.history = [history_item(NZBGET_ID, "DELETED/MANUAL")]
    response = indexer.client.get(f"/api/queue/{item_id}/download")
    assert (response.status_code, response.json()["phase"]) == (200, "deleted")


# --- cancel while sending -----------------------------------------------------------------------


@pytest.fixture
def held(pusher: FakePusher) -> threading.Event:
    """Hold every push until the test opens the gate (the entry stays `sending`)."""
    gate = threading.Event()
    pusher.gate = gate
    return gate


def _sending(indexer: Indexer) -> int:
    item_id: int = launch(indexer)["id"]
    indexer.wait_status(item_id, "sending")
    return item_id


def test_an_entry_being_sent_can_be_cancelled(indexer: Indexer, held: threading.Event) -> None:
    item_id = _sending(indexer)
    response = _cancel(indexer, item_id)
    held.set()
    assert (response.status_code, response.json()["status"]) == (200, "cancelled")


def test_an_nzb_accepted_after_the_cancel_is_deleted_in_nzbget(
    indexer: Indexer, nzbget: FakeNzbget, held: threading.Event
) -> None:
    item_id = _sending(indexer)
    _cancel(indexer, item_id)
    held.set()
    _wait(lambda: nzbget.edits == [["GroupDelete", "", [NZBGET_ID]]])
    _wait(lambda: not _log(indexer, item_id)[-1].startswith("Sent to NZBGet"))
    assert _log(indexer, item_id)[-1] == (
        f"Cancelled while sending: NZB deleted in NZBGet (id {NZBGET_ID})"
    )


def test_an_entry_cancelled_while_sending_is_never_recorded_as_sent(
    indexer: Indexer, nzbget: FakeNzbget, held: threading.Event
) -> None:
    item_id = _sending(indexer)
    _cancel(indexer, item_id)
    held.set()
    _wait(lambda: nzbget.edits != [])
    shown = indexer.queue_item(item_id)
    assert (shown["status"], shown["download_id"], shown["error_code"]) == ("cancelled", None, None)


def test_a_delete_nzbget_refuses_after_a_cancelled_send_is_logged_as_an_error(
    indexer: Indexer, nzbget: FakeNzbget, held: threading.Event
) -> None:
    nzbget.edit_result = False
    item_id = _sending(indexer)
    _cancel(indexer, item_id)
    held.set()
    _wait(lambda: "did not delete" in _log(indexer, item_id)[-1])
    assert _log(indexer, item_id)[-1] == (
        f"Cancelled while sending, but NZBGet did not delete the NZB (id {NZBGET_ID}, refused):"
        " delete it in NZBGet"
    )


def test_a_send_nzbget_rejects_after_the_cancel_stays_cancelled(
    indexer: Indexer, pusher: FakePusher, nzbget: FakeNzbget, held: threading.Event
) -> None:
    pusher.result = pusher.result.__class__("rejected")
    item_id = _sending(indexer)
    _cancel(indexer, item_id)
    held.set()
    _wait(lambda: len(pusher.calls) == 1)
    time.sleep(0.3)  # the worker saw the failed send: it must not overwrite the cancellation
    shown = indexer.queue_item(item_id)
    assert (shown["status"], shown["error_code"]) == ("cancelled", None)
    assert nzbget.edits == []
