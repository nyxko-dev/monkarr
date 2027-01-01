"""Forced re-download of an NZB deleted by NZBGet's duplicate check (ADR 0019, R16.9-R16.12)."""

from pathlib import Path
from typing import Any

import pytest

from app.services import ServiceOptions
from app.settings_models import AppSettings
from tests.conftest import FakeBinary
from tests.db_support import raw_execute, raw_query
from tests.nzbget_fakes import FakeNzbget, history_item
from tests.queue_support import Factory, FakePusher, Indexer, Upstream, build_indexer
from tests.test_api_nzb import NZB, added

DUPLICATE_DELETIONS = ("DELETED/COPY", "DELETED/DUPE", "DELETED/GOOD")


def _queued(indexer: Indexer) -> str:
    indexer.add_feed()
    item_id = next(iter(indexer.item_ids(q="S01E02").values()))
    indexer.trigger(item_id)
    return item_id


def _sent(data_dir: Path, item_id: str | int, final_status: str | None) -> None:
    """Make the entry a sent one whose NZBGet history status is `final_status`."""
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = 'sent_to_client', download_client = 'nzbget',"
        " download_id = '41', finished_at = ?,"
        " download_phase = 'deleted', download_final_status = ? WHERE id = ?",
        ("2026-01-10T12:00:00Z", final_status, item_id),
    )


def _redownload(indexer: Indexer, item_id: str | int) -> Any:
    return indexer.client.post(f"/api/queue/{item_id}/redownload", headers=indexer.csrf)


def _column(data_dir: Path, item_id: str | int, column: str) -> Any:
    assert column in {"force_duplicate", "download_final_status", "download_snapshot"}
    return raw_query(data_dir, f"SELECT {column} FROM rss_items WHERE id = ?", (item_id,))[0][0]  # noqa: S608


# --- route -----------------------------------------------------------------------------------


@pytest.mark.parametrize("final_status", DUPLICATE_DELETIONS)
def test_a_duplicate_deletion_is_queued_again(
    idle_indexer: Indexer, data_dir: Path, final_status: str
) -> None:
    item_id = _queued(idle_indexer)
    _sent(data_dir, item_id, final_status)
    response = _redownload(idle_indexer, item_id)
    assert response.status_code == 200
    assert (response.json()["status"], response.json()["attempts"]) == ("queued", 2)


def test_the_requeued_entry_forgets_its_previous_download(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    item_id = _queued(idle_indexer)
    _sent(data_dir, item_id, "DELETED/COPY")
    shown = _redownload(idle_indexer, item_id).json()
    assert (shown["download_id"], shown["download_phase"], shown["download_final_status"]) == (
        None,
        None,
        None,
    )


def test_the_requeued_entry_is_marked_forced(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _queued(idle_indexer)
    _sent(data_dir, item_id, "DELETED/COPY")
    _redownload(idle_indexer, item_id)
    assert _column(data_dir, item_id, "force_duplicate") == 1


@pytest.mark.parametrize("final_status", ["SUCCESS/ALL", "DELETED/MANUAL", "FAILURE/PAR", None])
def test_another_outcome_of_a_sent_entry_is_a_409(
    idle_indexer: Indexer, data_dir: Path, final_status: str | None
) -> None:
    item_id = _queued(idle_indexer)
    _sent(data_dir, item_id, final_status)
    response = _redownload(idle_indexer, item_id)
    assert (response.status_code, response.json()["error"]["code"]) == (
        409,
        "queue_item_not_redownloadable",
    )


@pytest.mark.parametrize("status", ["queued", "error", "cancelled"])
def test_an_entry_that_was_not_sent_is_a_409(
    idle_indexer: Indexer, data_dir: Path, status: str
) -> None:
    item_id = _queued(idle_indexer)
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = ?, download_final_status = 'DELETED/COPY' WHERE id = ?",
        (status, item_id),
    )
    assert _redownload(idle_indexer, item_id).status_code == 409


def test_an_unknown_entry_is_a_404(idle_indexer: Indexer) -> None:
    response = _redownload(idle_indexer, 999)
    assert (response.status_code, response.json()["error"]["code"]) == (404, "queue_item_not_found")


def test_a_removed_entry_is_a_404(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _queued(idle_indexer)
    _sent(data_dir, item_id, "DELETED/COPY")
    idle_indexer.client.delete(f"/api/queue/{item_id}", headers=idle_indexer.csrf)
    assert _redownload(idle_indexer, item_id).status_code == 404


def test_the_route_needs_the_csrf_token(idle_indexer: Indexer) -> None:
    assert idle_indexer.client.post("/api/queue/1/redownload").status_code == 403


def test_the_route_needs_a_session(idle_indexer: Indexer) -> None:
    idle_indexer.client.cookies.clear()
    assert idle_indexer.client.post("/api/queue/1/redownload").status_code == 401


# --- worker ----------------------------------------------------------------------------------


def test_a_first_send_keeps_the_duplicate_check(indexer: Indexer) -> None:
    item_id = _queued(indexer)
    indexer.wait_status(item_id, "sent_to_client")
    assert indexer.pusher.calls[-1][1].force_duplicate is False


def test_a_forced_entry_is_searched_again_and_sent_without_duplicate_check(
    indexer: Indexer, data_dir: Path
) -> None:
    item_id = _queued(indexer)
    indexer.wait_status(item_id, "sent_to_client")
    _sent(data_dir, item_id, "DELETED/COPY")
    _redownload(indexer, item_id)
    indexer.wait_status(item_id, "sent_to_client")
    second = raw_query(
        data_dir, "SELECT message FROM queue_logs WHERE item_id = ? AND attempt = 2", (item_id,)
    )
    assert "NZB found, sending it to NZBGet" in [row[0] for row in second]
    assert indexer.pusher.calls[-1][1].force_duplicate is True


def test_the_force_ends_once_the_entry_is_sent(indexer: Indexer, data_dir: Path) -> None:
    item_id = _queued(indexer)
    indexer.wait_status(item_id, "sent_to_client")
    _sent(data_dir, item_id, "DELETED/COPY")
    _redownload(indexer, item_id)
    indexer.wait_status(item_id, "sent_to_client")
    assert _column(data_dir, item_id, "force_duplicate") == 0


def test_a_forced_entry_that_fails_stays_forced_for_its_retry(
    indexer: Indexer, data_dir: Path
) -> None:
    item_id = _queued(indexer)
    indexer.wait_status(item_id, "sent_to_client")
    _sent(data_dir, item_id, "DELETED/COPY")
    indexer.binary.configure(no_nzb=True)
    _redownload(indexer, item_id)
    indexer.wait_status(item_id, "error")
    assert _column(data_dir, item_id, "force_duplicate") == 1


def test_a_forced_nzb_file_entry_sends_its_own_nzb_again(indexer: Indexer, data_dir: Path) -> None:
    created = added(indexer)
    indexer.wait_status(created["id"], "sent_to_client")
    _sent(data_dir, created["id"], "DELETED/DUPE")
    _redownload(indexer, created["id"])
    indexer.wait_status(created["id"], "sent_to_client")
    request = indexer.pusher.calls[-1][1]
    assert (request.nzb, request.force_duplicate) == (NZB, True)


# --- NZBGet status kept on the entry ---------------------------------------------------------


@pytest.fixture
def deleted_copy(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    fake_binary: FakeBinary,
    stored_settings: AppSettings,
) -> Indexer:
    """NZBGet answers that NZBID 41 (the fake pusher's id) was deleted as a copy."""
    nzbget = FakeNzbget(history=[history_item(41, "DELETED/COPY")])
    return build_indexer(
        client_factory, service_options, upstream, pusher, fake_binary, worker=True, nzbget=nzbget
    )


def test_the_client_status_of_a_settled_download_is_listed(deleted_copy: Indexer) -> None:
    item_id = _queued(deleted_copy)
    deleted_copy.wait_status(item_id, "sent_to_client")
    assert deleted_copy.client.get(f"/api/queue/{item_id}/download").status_code == 200
    assert deleted_copy.queue_item(item_id)["download_final_status"] == "DELETED/COPY"


def test_a_retry_clears_the_client_status(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _queued(idle_indexer)
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = 'error', download_final_status = 'DELETED/COPY'"
        " WHERE id = ?",
        (item_id,),
    )
    idle_indexer.client.post(f"/api/queue/{item_id}/retry", headers=idle_indexer.csrf)
    assert _column(data_dir, item_id, "download_final_status") is None
