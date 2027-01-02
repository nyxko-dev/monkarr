"""Queue worker: metadata passed to the search, send to NZBGet, error codes, recovery, retention."""

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.nzbget_push import PushResult
from app.queue_store import ERROR_MESSAGES
from app.queue_worker import ERROR_CODES, QueueWorker, SearchLog, search_error_code
from app.services import ServiceOptions, Services
from tests.conftest import (
    NZBGET_PASSWORD,
    REFERENCE_PASSWORD,
    USENET_PASSWORD,
    FakeSearch,
    sample_nzb,
)
from tests.db_support import raw_execute, raw_query
from tests.queue_support import (
    Factory,
    FakePusher,
    Indexer,
    Upstream,
    build_indexer,
    call_in_app,
)
from tests.rss_support import FICTIONAL_PASSWORD, feed_with, item

POST_TIMESTAMP = int(datetime(2026, 1, 10, 12, 30, tzinfo=UTC).timestamp())


def _grab(indexer: Indexer, q: str = "S01E02", **feed: Any) -> str:
    """Add a feed, trigger the item matching `q`, return its id once it left the queue."""
    indexer.add_feed(**feed)
    item_id = next(iter(indexer.item_ids(q=q).values()))
    assert indexer.trigger(item_id).status_code == 200
    return item_id


def _worker(indexer: Indexer) -> QueueWorker:
    services: Services = indexer.client.app.state.services  # type: ignore[attr-defined]
    return services.worker


# --- the search receives the item's metadata -------------------------------------------------


def test_the_file_name_is_the_search_subject(indexer: Indexer) -> None:
    indexer.wait_status(_grab(indexer), "sent_to_client")
    assert indexer.search.spec.subject == "SUJETFICTIF01"


def test_the_release_name_is_the_search_title(indexer: Indexer) -> None:
    indexer.wait_status(_grab(indexer), "sent_to_client")
    assert indexer.search.spec.title == "Serie.Fictive.S01E02.1080p"


def test_the_groups_are_the_search_groups(indexer: Indexer) -> None:
    indexer.wait_status(_grab(indexer), "sent_to_client")
    assert indexer.search.spec.groups == ("alt.binaries.fictif",)


def test_the_item_password_is_the_reference_password(indexer: Indexer) -> None:
    indexer.wait_status(_grab(indexer), "sent_to_client")
    assert indexer.search.password == FICTIONAL_PASSWORD


def test_an_item_without_password_runs_without_a_password(
    indexer: Indexer,
) -> None:
    indexer.wait_status(_grab(indexer, q="S01E03"), "sent_to_client")
    assert indexer.search.spec.reference_password is None


def test_the_publication_time_is_the_search_timestamp(indexer: Indexer) -> None:
    indexer.wait_status(_grab(indexer), "sent_to_client")
    assert indexer.search.spec.window.timestamp == POST_TIMESTAMP


def test_the_feed_target_gives_the_settings_category(indexer: Indexer) -> None:
    indexer.wait_status(_grab(indexer, media_type="tv"), "sent_to_client")
    assert indexer.search.spec.client_category == "tv"


def test_a_movie_feed_uses_the_radarr_category(indexer: Indexer) -> None:
    indexer.wait_status(_grab(indexer, media_type="movie"), "sent_to_client")
    assert indexer.search.spec.client_category == "movies"


def test_the_feed_client_category_overrides_the_settings_one(indexer: Indexer) -> None:
    indexer.wait_status(_grab(indexer, client_category="mon-tv"), "sent_to_client")
    assert indexer.search.spec.client_category == "mon-tv"


def test_a_feed_without_target_searches_without_category(indexer: Indexer) -> None:
    indexer.wait_status(_grab(indexer, media_type="other"), "sent_to_client")
    assert indexer.search.spec.client_category is None


# --- the NZB goes to NZBGet --------------------------------------------------------------------


def test_the_found_nzb_is_sent_to_client_and_recorded(indexer: Indexer) -> None:
    done = indexer.wait_status(_grab(indexer), "sent_to_client")
    assert (done["download_id"], done["error_code"], len(indexer.pusher.calls)) == ("41", None, 1)


def test_nzbget_receives_the_nzb_title_category_and_password(indexer: Indexer) -> None:
    indexer.wait_status(_grab(indexer, media_type="tv"), "sent_to_client")
    _, request = indexer.pusher.calls[0]
    assert request.title == "Serie.Fictive.S01E02.1080p"
    assert request.category == "tv"
    assert isinstance(request.password, SecretStr)
    assert request.password.get_secret_value() == FICTIONAL_PASSWORD
    assert request.nzb == sample_nzb().replace("@@PASSWORD@@", FICTIONAL_PASSWORD).encode()


def test_the_sent_item_has_its_run_and_times(indexer: Indexer) -> None:
    done = indexer.wait_status(_grab(indexer), "sent_to_client")
    assert done["run_id"]
    assert done["started_at"] and done["finished_at"] and done["triggered_at"]


def test_the_item_is_not_sent_before_nzbget_confirmed(indexer: Indexer) -> None:
    indexer.pusher.result = PushResult("rejected")
    failed = indexer.wait_status(_grab(indexer), "error", "sent_to_client")
    assert (failed["status"], failed["download_id"]) == ("error", None)


def test_no_secret_reaches_the_logs(indexer: Indexer, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    indexer.wait_status(_grab(indexer), "sent_to_client")
    for secret in (FICTIONAL_PASSWORD, REFERENCE_PASSWORD, USENET_PASSWORD, NZBGET_PASSWORD):
        assert secret not in caplog.text


# --- errors ----------------------------------------------------------------------------------


def test_no_nzb_found_is_nzb_not_found(indexer: Indexer) -> None:
    indexer.search.configure(no_nzb=True)
    failed = indexer.wait_status(_grab(indexer), "error")
    assert failed["error_code"] == "nzb_not_found"
    assert failed["error_message"]


def test_nzbget_refusal_is_client_failed(indexer: Indexer) -> None:
    indexer.pusher.result = PushResult("rejected")
    assert indexer.wait_status(_grab(indexer), "error")["error_code"] == "client_failed"


def test_an_unreachable_nzbget_is_client_failed(indexer: Indexer) -> None:
    indexer.pusher.result = PushResult("connection_refused")
    assert indexer.wait_status(_grab(indexer), "error")["error_code"] == "client_failed"


def test_an_unconfigured_nzbget_is_client_not_configured(indexer: Indexer) -> None:
    indexer.pusher.result = PushResult("not_configured")
    assert indexer.wait_status(_grab(indexer), "error")["error_code"] == "client_not_configured"


def test_an_unexpected_failure_is_internal_error_without_its_text(indexer: Indexer) -> None:
    indexer.pusher.error = RuntimeError(f"boom {FICTIONAL_PASSWORD}")
    failed = indexer.wait_status(_grab(indexer), "error")
    assert failed["error_code"] == "internal_error"
    assert FICTIONAL_PASSWORD not in str(failed)


def test_an_item_without_publication_date_is_no_post_date(
    indexer: Indexer, upstream: Upstream
) -> None:
    upstream.body = feed_with(item("A", filename="SA", release="Rel.A", pub_date=None))
    indexer.add_feed()
    item_id = next(iter(indexer.item_ids().values()))
    indexer.trigger(item_id)
    assert indexer.wait_status(item_id, "error")["error_code"] == "no_post_date"
    assert not indexer.search.has_record


def test_a_future_publication_date_is_post_date_in_future(
    indexer: Indexer, upstream: Upstream
) -> None:
    upstream.body = feed_with(
        item("A", filename="SA", release="Rel.A", pub_date="Mon, 01 Jan 2035 12:00:00 +0000")
    )
    indexer.add_feed()
    item_id = next(iter(indexer.item_ids().values()))
    indexer.trigger(item_id)
    assert indexer.wait_status(item_id, "error")["error_code"] == "post_date_in_future"


def test_a_missing_usenet_provider_is_usenet_not_configured(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    fake_search: FakeSearch,
) -> None:
    unconfigured = build_indexer(
        client_factory, service_options, upstream, pusher, fake_search, worker=True
    )
    failed = unconfigured.wait_status(_grab(unconfigured), "error")
    assert failed["error_code"] == "usenet_not_configured"
    assert not fake_search.has_record


def test_a_failed_search_is_search_failed(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    fake_search: FakeSearch,
    stored_settings: object,
) -> None:
    fake_search.configure(status="failed", lines=["Search failed: The server refused the login"])
    broken = build_indexer(
        client_factory, service_options, upstream, pusher, fake_search, worker=True
    )
    assert broken.wait_status(_grab(broken), "error")["error_code"] == "search_failed"


def test_a_run_over_the_time_limit_is_search_timeout(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    fake_search: FakeSearch,
    stored_settings: object,
) -> None:
    fake_search.configure(status="timeout")
    slow = build_indexer(
        client_factory, service_options, upstream, pusher, fake_search, worker=True
    )
    assert slow.wait_status(_grab(slow), "error")["error_code"] == "search_timeout"


def _seen(*messages: str) -> SearchLog:
    seen = SearchLog()
    for message in messages:
        seen.see(message)
    return seen


def test_error_code_of_a_timeout() -> None:
    assert search_error_code("timeout", _seen()) == "search_timeout"


def test_error_code_of_a_cancelled_run_is_interrupted() -> None:
    assert search_error_code("cancelled", _seen()) == "interrupted"


def test_error_code_of_a_run_that_found_nothing() -> None:
    seen = _seen("No results found in the search window")
    assert search_error_code("failed", seen) == "nzb_not_found"


def test_error_code_of_a_failed_run_without_any_line() -> None:
    assert search_error_code("failed", _seen()) == "nzb_not_found"


def test_error_code_of_a_failed_search() -> None:
    seen = _seen("Search failed: The server closed the connection")
    assert search_error_code("failed", seen) == "search_failed"


def test_error_code_of_an_internal_error_of_the_search() -> None:
    seen = _seen("Internal error while running the search")
    assert search_error_code("failed", seen) == "search_failed"


def test_every_error_code_the_worker_uses_has_a_fixed_message() -> None:
    assert set(ERROR_CODES) == set(ERROR_MESSAGES)


# --- independence and order ------------------------------------------------------------------


def test_a_failed_item_does_not_block_the_next_one(indexer: Indexer, upstream: Upstream) -> None:
    upstream.body = feed_with(
        item("A", guid="a", filename="SA", release="Rel.A", pub_date=None),
        item("B", guid="b", filename="SB", release="Rel.B"),
    )
    indexer.add_feed()
    ids = indexer.item_ids()
    indexer.trigger(ids["Rel.A"])
    indexer.trigger(ids["Rel.B"])
    assert indexer.wait_status(ids["Rel.A"], "error")["error_code"] == "no_post_date"
    assert indexer.wait_status(ids["Rel.B"], "sent_to_client")["download_id"] == "41"


def test_two_items_are_processed_one_after_the_other(indexer: Indexer) -> None:
    indexer.add_feed()
    ids = indexer.item_ids()
    for item_id in ids.values():
        indexer.trigger(item_id)
    for item_id in ids.values():
        indexer.wait_status(item_id, "sent_to_client")
    assert len(indexer.pusher.calls) == 3


def test_the_oldest_queued_item_goes_first(idle_indexer: Indexer, data_dir: Path) -> None:
    idle_indexer.add_feed()
    ids = idle_indexer.item_ids()
    first, second = ids["Serie.Fictive.S01E02.1080p"], ids["Serie.Fictive.S01E03.1080p"]
    idle_indexer.trigger(first)
    idle_indexer.trigger(second)
    raw_execute(
        data_dir,
        "UPDATE rss_items SET triggered_at = '2026-06-01T10:00:00Z' WHERE id = ?",
        (second,),
    )
    raw_execute(
        data_dir,
        "UPDATE rss_items SET triggered_at = '2026-06-01T11:00:00Z' WHERE id = ?",
        (first,),
    )
    worker = _worker(idle_indexer)
    assert call_in_app(idle_indexer, worker.run_once) is True
    assert idle_indexer.pusher.calls[0][1].title == "Serie.Fictive.S01E03.1080p"


def test_nothing_happens_when_the_queue_is_empty(idle_indexer: Indexer) -> None:
    assert call_in_app(idle_indexer, _worker(idle_indexer).run_once) is False


# --- restart recovery ------------------------------------------------------------------------


@pytest.mark.parametrize("status", ["searching", "sending"])
def test_an_interrupted_item_is_requeued_and_completed_after_a_restart(
    idle_indexer: Indexer,
    client_factory: Factory,
    service_options: ServiceOptions,
    data_dir: Path,
    status: str,
) -> None:
    item_id = _grab(idle_indexer)
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = ?, run_id = 'old-run', started_at = '2026-06-01T10:00:00Z'"
        " WHERE id = ?",
        (status, item_id),
    )
    restarted = build_indexer(
        client_factory,
        service_options,
        idle_indexer.upstream,
        idle_indexer.pusher,
        idle_indexer.search,
        worker=True,
    )
    assert restarted.wait_status(item_id, "sent_to_client")["download_id"] == "41"


def test_recovery_clears_the_previous_run_and_error(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _grab(idle_indexer)
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = 'searching', run_id = 'old-run', error_code = 'x' WHERE id = ?",
        (item_id,),
    )
    services: Services = idle_indexer.client.app.state.services  # type: ignore[attr-defined]
    assert (
        call_in_app(idle_indexer, lambda: services.queue.recover_interrupted(services.now())) == 1
    )
    row = raw_query(
        data_dir, "SELECT status, run_id, error_code FROM rss_items WHERE id = ?", (item_id,)
    )[0]
    assert tuple(row) == ("queued", None, None)


def test_recovery_leaves_finished_and_queued_items_alone(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    item_id = _grab(idle_indexer)
    services: Services = idle_indexer.client.app.state.services  # type: ignore[attr-defined]
    assert (
        call_in_app(idle_indexer, lambda: services.queue.recover_interrupted(services.now())) == 0
    )
    assert idle_indexer.queue_item(item_id)["status"] == "queued"


# --- retention -------------------------------------------------------------------------------


def _purge(indexer: Indexer) -> None:
    worker = _worker(indexer)
    call_in_app(indexer, lambda: worker.run_retention(force=True))


def _ids_in_db(data_dir: Path) -> set[int]:
    return {r[0] for r in raw_query(data_dir, "SELECT id FROM rss_items")}


def test_finished_items_older_than_30_days_are_purged(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    item_id = _grab(idle_indexer)
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = 'sent_to_client', finished_at = '2020-01-01T00:00:00Z'"
        " WHERE id = ?",
        (item_id,),
    )
    _purge(idle_indexer)
    assert int(item_id) not in _ids_in_db(data_dir)


def test_a_hidden_old_item_is_purged_too(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _grab(idle_indexer)
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = 'error', hidden_at = '2020-01-02T00:00:00Z',"
        " finished_at = '2020-01-01T00:00:00Z' WHERE id = ?",
        (item_id,),
    )
    _purge(idle_indexer)
    assert int(item_id) not in _ids_in_db(data_dir)


def test_recent_finished_items_are_kept(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _grab(idle_indexer)
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = 'sent_to_client', finished_at = ? WHERE id = ?",
        (stamp, item_id),
    )
    _purge(idle_indexer)
    assert int(item_id) in _ids_in_db(data_dir)


def test_an_old_queued_item_is_never_purged(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _grab(idle_indexer)
    raw_execute(
        data_dir,
        "UPDATE rss_items SET triggered_at = '2020-01-01T00:00:00Z', updated_at = '2020-01-01T00:00:00Z',"
        " last_seen_at = '2020-01-01T00:00:00Z' WHERE id = ?",
        (item_id,),
    )
    _purge(idle_indexer)
    assert int(item_id) in _ids_in_db(data_dir)


def test_retention_runs_at_most_once_a_day(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _grab(idle_indexer)
    worker = _worker(idle_indexer)
    call_in_app(idle_indexer, lambda: worker.run_retention(force=True))
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = 'sent_to_client', finished_at = '2020-01-01T00:00:00Z'"
        " WHERE id = ?",
        (item_id,),
    )
    call_in_app(idle_indexer, lambda: worker.run_retention(force=False))
    assert int(item_id) in _ids_in_db(data_dir)
