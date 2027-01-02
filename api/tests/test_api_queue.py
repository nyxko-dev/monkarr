"""Queue API: list, retry, cancel, remove, download progress (session + CSRF, ADR 0012)."""

import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest

from app.api_models import ConnectionDiagnostic
from app.db import DB_FILENAME
from app.services import ServiceOptions
from app.settings_models import AppSettings
from tests.conftest import FakeSearch
from tests.db_support import raw_execute, raw_query
from tests.nzbget_fakes import FakeNzbget, queue_item
from tests.queue_support import Factory, FakePusher, Indexer, Upstream, build_indexer

QUEUE_KEYS = {
    "id", "source", "priority", "feed_id", "feed_name", "release_name", "filename", "groups",
    "pub_date", "post_date", "category_label", "category_target", "client_category", "status",
    "triggered_at", "started_at", "sending_at", "finished_at", "attempts", "error_code", "error_message",
    "download_client", "download_id", "run_id", "log_lines", "download_phase", "download_gone", "download_final_status",
}  # fmt: skip


def _queued(indexer: Indexer, q: str = "S01E02") -> str:
    indexer.add_feed()
    item_id = next(iter(indexer.item_ids(q=q).values()))
    indexer.trigger(item_id)
    return item_id


def _force(data_dir: Path, item_id: str, status: str, **columns: Any) -> None:
    raw_execute(data_dir, "UPDATE rss_items SET status = ? WHERE id = ?", (status, item_id))
    for column, value in columns.items():
        assert column in {"download_id", "run_id", "error_code", "hidden_at"}
        raw_execute(data_dir, f"UPDATE rss_items SET {column} = ? WHERE id = ?", (value, item_id))  # noqa: S608


def _post(indexer: Indexer, item_id: str, action: str) -> Any:
    return indexer.client.post(f"/api/queue/{item_id}/{action}", headers=indexer.csrf)


# --- authentication --------------------------------------------------------------------------


def test_every_queue_route_needs_a_session(idle_indexer: Indexer) -> None:
    idle_indexer.client.cookies.clear()
    client = idle_indexer.client
    codes = [
        client.get("/api/queue").status_code,
        client.post("/api/queue/1/retry").status_code,
        client.post("/api/queue/1/cancel").status_code,
        client.delete("/api/queue/1").status_code,
        client.get("/api/queue/1/download").status_code,
    ]
    assert codes == [401] * 5


def test_unsafe_queue_routes_need_the_csrf_token(idle_indexer: Indexer) -> None:
    client = idle_indexer.client
    codes = [
        client.post("/api/queue/1/retry").status_code,
        client.post("/api/queue/1/cancel").status_code,
        client.delete("/api/queue/1").status_code,
    ]
    assert codes == [403] * 3


def test_the_newznab_key_does_not_open_the_queue_api(idle_indexer: Indexer) -> None:
    idle_indexer.client.cookies.clear()
    response = idle_indexer.client.get("/api/queue", params={"apikey": idle_indexer.key})
    assert response.status_code == 401


# --- list ------------------------------------------------------------------------------------


def test_an_empty_queue(idle_indexer: Indexer) -> None:
    assert idle_indexer.client.get("/api/queue").json() == {"items": []}


def test_indexed_items_are_not_in_the_queue(idle_indexer: Indexer) -> None:
    idle_indexer.add_feed()
    idle_indexer.item_ids()
    assert idle_indexer.queue() == []


def test_a_queue_item_has_exactly_the_contract_shape(idle_indexer: Indexer) -> None:
    item_id = _queued(idle_indexer)
    assert set(idle_indexer.queue_item(item_id)) == QUEUE_KEYS


def test_a_queue_item_values(idle_indexer: Indexer) -> None:
    item_id = _queued(idle_indexer)
    shown = idle_indexer.queue_item(item_id)
    assert shown["release_name"] == "Serie.Fictive.S01E02.1080p"
    assert (shown["filename"], shown["groups"]) == ("SUJETFICTIF01", ["alt.binaries.fictif"])
    assert (shown["feed_name"], shown["status"], shown["attempts"]) == ("Flux fictif", "queued", 1)
    assert shown["pub_date"] == "2026-01-10T12:30:00Z"


def test_the_category_is_the_feed_target_and_the_settings_category(idle_indexer: Indexer) -> None:
    item_id = _queued(idle_indexer)
    shown = idle_indexer.queue_item(item_id)
    assert (shown["category_target"], shown["client_category"]) == ("none", None)


def test_a_tv_feed_shows_the_sonarr_category(idle_indexer: Indexer) -> None:
    idle_indexer.add_feed(media_type="tv")
    item_id = next(iter(idle_indexer.item_ids(q="S01E02").values()))
    idle_indexer.trigger(item_id)
    shown = idle_indexer.queue_item(item_id)
    assert (shown["category_target"], shown["client_category"]) == ("sonarr", "tv")


def test_the_feed_client_category_is_shown(idle_indexer: Indexer) -> None:
    idle_indexer.add_feed(media_type="tv", client_category="mon-tv")
    item_id = next(iter(idle_indexer.item_ids(q="S01E02").values()))
    idle_indexer.trigger(item_id)
    assert idle_indexer.queue_item(item_id)["client_category"] == "mon-tv"


def test_the_queue_lists_the_most_recently_triggered_first(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    idle_indexer.add_feed()
    ids = idle_indexer.item_ids()
    old, new = ids["Serie.Fictive.S01E02.1080p"], ids["Serie.Fictive.S01E03.1080p"]
    idle_indexer.trigger(old)
    idle_indexer.trigger(new)
    raw_execute(
        data_dir, "UPDATE rss_items SET triggered_at = '2026-06-01T10:00:00Z' WHERE id = ?", (old,)
    )
    raw_execute(
        data_dir, "UPDATE rss_items SET triggered_at = '2026-06-01T11:00:00Z' WHERE id = ?", (new,)
    )
    assert [i["id"] for i in idle_indexer.queue()] == [int(new), int(old)]


def test_the_queue_shows_at_most_200_items(idle_indexer: Indexer, data_dir: Path) -> None:
    idle_indexer.add_feed()
    idle_indexer.item_ids()
    conn = sqlite3.connect(data_dir / DB_FILENAME)
    with conn:
        conn.executemany(
            "INSERT INTO rss_items (feed_id, dedup_key, title, release_name, filename, status,"
            " triggered_at, created_at, updated_at, last_seen_at)"
            " VALUES (1, ?, 't', 'r', 'f', 'error', '2026-06-01T10:00:00Z', 'x', 'x', 'x')",
            [(f"bulk-{n}",) for n in range(250)],
        )
    conn.close()
    assert len(idle_indexer.queue()) == 200


def test_the_queue_never_shows_a_password(idle_indexer: Indexer) -> None:
    _queued(idle_indexer)
    assert "pw-fictif" not in idle_indexer.client.get("/api/queue").text


# --- retry -----------------------------------------------------------------------------------


@pytest.mark.parametrize("status", ["error", "cancelled"])
def test_retry_requeues_a_failed_or_cancelled_item(
    idle_indexer: Indexer, data_dir: Path, status: str
) -> None:
    item_id = _queued(idle_indexer)
    _force(data_dir, item_id, status, error_code="nzb_not_found")
    response = _post(idle_indexer, item_id, "retry")
    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["attempts"], body["error_code"]) == ("queued", 2, None)


@pytest.mark.parametrize("status", ["queued", "searching", "sending", "sent_to_client"])
def test_retry_refuses_the_other_statuses(
    idle_indexer: Indexer, data_dir: Path, status: str
) -> None:
    item_id = _queued(idle_indexer)
    _force(data_dir, item_id, status)
    response = _post(idle_indexer, item_id, "retry")
    assert (response.status_code, response.json()["error"]["code"]) == (
        409,
        "queue_item_not_retryable",
    )


def test_retry_of_an_unknown_item_is_a_404(idle_indexer: Indexer) -> None:
    response = _post(idle_indexer, "999", "retry")
    assert (response.status_code, response.json()["error"]["code"]) == (404, "queue_item_not_found")


def test_retry_of_an_item_outside_the_queue_is_a_404(idle_indexer: Indexer) -> None:
    idle_indexer.add_feed()
    item_id = next(iter(idle_indexer.item_ids().values()))
    assert _post(idle_indexer, item_id, "retry").status_code == 404


def test_a_retried_item_is_processed_by_the_worker(indexer: Indexer) -> None:
    indexer.pusher.result = indexer.pusher.result.__class__("rejected")
    item_id = _queued(indexer)
    indexer.wait_status(item_id, "error")
    indexer.pusher.result = indexer.pusher.result.__class__("ok", 77)
    assert _post(indexer, item_id, "retry").status_code == 200
    assert indexer.wait_status(item_id, "sent_to_client")["download_id"] == "77"


# --- cancel ----------------------------------------------------------------------------------


def test_cancel_of_a_queued_item(idle_indexer: Indexer) -> None:
    item_id = _queued(idle_indexer)
    response = _post(idle_indexer, item_id, "cancel")
    assert (response.status_code, response.json()["status"]) == (200, "cancelled")
    assert response.json()["finished_at"] is not None


def test_a_cancelled_queued_item_is_never_searched(indexer: Indexer) -> None:
    indexer.search.configure(hang=True)
    first = _queued(indexer)
    indexer.wait_status(first, "searching")
    second = next(i for i in indexer.item_ids().values() if i != first)
    indexer.trigger(second)
    _post(indexer, second, "cancel")
    _post(indexer, first, "cancel")
    time.sleep(0.4)
    assert indexer.queue_item(second)["status"] == "cancelled"
    assert indexer.pusher.calls == []


def test_cancel_of_a_searching_item_stops_its_run_then_cancels(indexer: Indexer) -> None:
    indexer.search.configure(hang=True)
    item_id = _queued(indexer)
    indexer.wait_status(item_id, "searching")
    response = _post(indexer, item_id, "cancel")
    assert response.json()["status"] == "cancelled"
    time.sleep(0.3)  # the worker saw the run end: it must not overwrite the cancellation
    final = indexer.queue_item(item_id)
    assert (final["status"], final["error_code"]) == ("cancelled", None)
    assert indexer.pusher.calls == []


def test_the_worker_moves_on_after_a_cancelled_search(indexer: Indexer) -> None:
    indexer.search.configure(hang=True)
    first = _queued(indexer)
    indexer.wait_status(first, "searching")
    second = next(i for i in indexer.item_ids().values() if i != first)
    indexer.trigger(second)
    indexer.search.configure()  # the next search finds its NZB
    _post(indexer, first, "cancel")
    assert indexer.wait_status(second, "sent_to_client")["download_id"] == "41"


def test_cancel_of_a_sending_item(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _queued(idle_indexer)
    _force(data_dir, item_id, "sending")
    response = _post(idle_indexer, item_id, "cancel")
    assert (response.status_code, response.json()["status"]) == (200, "cancelled")


@pytest.mark.parametrize("status", ["sent_to_client", "error", "cancelled"])
def test_cancel_of_a_finished_item_is_a_409(
    idle_indexer: Indexer, data_dir: Path, status: str
) -> None:
    item_id = _queued(idle_indexer)
    _force(data_dir, item_id, status)
    assert _post(idle_indexer, item_id, "cancel").status_code == 409


def test_cancel_of_an_unknown_item_is_a_404(idle_indexer: Indexer) -> None:
    assert _post(idle_indexer, "999", "cancel").status_code == 404


# --- remove ----------------------------------------------------------------------------------


@pytest.mark.parametrize("status", ["sent_to_client", "error", "cancelled"])
def test_remove_hides_a_finished_item_from_the_queue(
    idle_indexer: Indexer, data_dir: Path, status: str
) -> None:
    item_id = _queued(idle_indexer)
    _force(data_dir, item_id, status)
    response = idle_indexer.client.delete(f"/api/queue/{item_id}", headers=idle_indexer.csrf)
    assert response.status_code == 204
    assert idle_indexer.queue() == []


def test_a_removed_item_is_kept_in_the_database_until_the_purge(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    item_id = _queued(idle_indexer)
    _force(data_dir, item_id, "error")
    idle_indexer.client.delete(f"/api/queue/{item_id}", headers=idle_indexer.csrf)
    row = raw_query(data_dir, "SELECT status, hidden_at FROM rss_items WHERE id = ?", (item_id,))[0]
    assert row["status"] == "error"
    assert row["hidden_at"] is not None


@pytest.mark.parametrize("status", ["queued", "searching", "sending"])
def test_remove_refuses_an_item_in_progress(
    idle_indexer: Indexer, data_dir: Path, status: str
) -> None:
    item_id = _queued(idle_indexer)
    _force(data_dir, item_id, status)
    response = idle_indexer.client.delete(f"/api/queue/{item_id}", headers=idle_indexer.csrf)
    assert (response.status_code, response.json()["error"]["code"]) == (
        409,
        "queue_item_not_removable",
    )


def test_remove_of_an_unknown_item_is_a_404(idle_indexer: Indexer) -> None:
    response = idle_indexer.client.delete("/api/queue/999", headers=idle_indexer.csrf)
    assert (response.status_code, response.json()["error"]["code"]) == (404, "queue_item_not_found")


def test_removing_twice_is_a_404_the_second_time(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _queued(idle_indexer)
    _force(data_dir, item_id, "cancelled")
    idle_indexer.client.delete(f"/api/queue/{item_id}", headers=idle_indexer.csrf)
    assert (
        idle_indexer.client.delete(f"/api/queue/{item_id}", headers=idle_indexer.csrf).status_code
        == 404
    )


def test_a_trigger_brings_a_removed_failed_item_back(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _queued(idle_indexer)
    _force(data_dir, item_id, "error")
    idle_indexer.client.delete(f"/api/queue/{item_id}", headers=idle_indexer.csrf)
    idle_indexer.trigger(item_id)
    assert idle_indexer.queue_item(item_id)["status"] == "queued"


def test_a_removed_sent_item_stays_out_of_the_queue_after_a_trigger(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    item_id = _queued(idle_indexer)
    _force(data_dir, item_id, "sent_to_client")
    idle_indexer.client.delete(f"/api/queue/{item_id}", headers=idle_indexer.csrf)
    idle_indexer.trigger(item_id)
    assert idle_indexer.queue() == []


# --- download progress -----------------------------------------------------------------------


@pytest.fixture
def followed(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    fake_search: FakeSearch,
    stored_settings: AppSettings,
) -> tuple[Indexer, FakeNzbget]:
    nzbget = FakeNzbget(queue=[queue_item(41)])
    built = build_indexer(
        client_factory, service_options, upstream, pusher, fake_search, worker=True, nzbget=nzbget
    )
    return built, nzbget


def test_the_download_progress_of_a_sent_item(followed: tuple[Indexer, FakeNzbget]) -> None:
    indexer, _ = followed
    item_id = _queued(indexer)
    indexer.wait_status(item_id, "sent_to_client")
    response = indexer.client.get(f"/api/queue/{item_id}/download")
    assert response.status_code == 200
    assert (response.json()["download_id"], response.json()["phase"]) == ("41", "downloading")


def test_the_progress_reads_the_download_id_of_the_item(
    followed: tuple[Indexer, FakeNzbget],
) -> None:
    indexer, nzbget = followed
    item_id = _queued(indexer)
    indexer.wait_status(item_id, "sent_to_client")
    indexer.client.get(f"/api/queue/{item_id}/download")
    assert "listgroups" in nzbget.methods


def test_the_download_of_an_unsent_item_is_a_404(followed: tuple[Indexer, FakeNzbget]) -> None:
    indexer, _ = followed
    indexer.search.configure(no_nzb=True)
    item_id = _queued(indexer)
    indexer.wait_status(item_id, "error")
    response = indexer.client.get(f"/api/queue/{item_id}/download")
    assert (response.status_code, response.json()["error"]["code"]) == (404, "download_not_found")


def test_the_download_of_an_unknown_item_is_a_404(followed: tuple[Indexer, FakeNzbget]) -> None:
    indexer, _ = followed
    response = indexer.client.get("/api/queue/999/download")
    assert (response.status_code, response.json()["error"]["code"]) == (404, "queue_item_not_found")


@pytest.mark.parametrize("diagnostic", ["connection_refused", "auth_failed", "timeout"])
def test_an_unreachable_nzbget_is_a_502(
    followed: tuple[Indexer, FakeNzbget], diagnostic: ConnectionDiagnostic
) -> None:
    indexer, nzbget = followed
    item_id = _queued(indexer)
    indexer.wait_status(item_id, "sent_to_client")
    nzbget.failures = {"listgroups": diagnostic}
    response = indexer.client.get(f"/api/queue/{item_id}/download")
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "client_failed"
    assert response.json()["error"]["details"] == {"diagnostic": diagnostic}
