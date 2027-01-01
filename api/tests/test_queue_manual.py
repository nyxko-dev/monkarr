"""Manual entries processed by the queue worker: search fields, auto-send, order (ADR 0013)."""

import logging
import time
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.nzbget_push import PushResult
from app.rss_items import ManualEntry
from app.services import Services
from tests.conftest import (
    NZBGET_PASSWORD,
    REFERENCE_PASSWORD,
    USENET_PASSWORD,
    FakeBinary,
    sample_nzb,
)
from tests.db_support import disk_bytes, raw_execute, raw_query
from tests.queue_support import Factory, Indexer, build_indexer, call_in_app, launch

POST_TIMESTAMP = 1768046400  # 2026-01-10 12:00 UTC


def _argv(binary: FakeBinary, option: str) -> str:
    argv: list[str] = binary.record["argv"]
    return argv[argv.index(option) + 1]


def _sent(indexer: Indexer, **overrides: Any) -> dict[str, Any]:
    created = launch(indexer, **overrides)
    return indexer.wait_status(created["id"], "sent_to_client")


# --- the search receives what was typed ------------------------------------------------------


def test_the_subject_is_the_search_subject(indexer: Indexer) -> None:
    _sent(indexer)
    assert _argv(indexer.binary, "--subject") == "SUJET-FICTIF"


def test_the_release_is_the_search_title(indexer: Indexer) -> None:
    _sent(indexer)
    assert _argv(indexer.binary, "--title") == "T-FICTIF"


def test_the_groups_are_the_search_groups(indexer: Indexer) -> None:
    _sent(indexer)
    argv: list[str] = indexer.binary.record["argv"]
    start = argv.index("--group") + 1
    assert argv[start : start + 2] == ["alt.binaries.example", "alt.binaries.example.series"]


def test_the_password_is_the_reference_password(indexer: Indexer) -> None:
    _sent(indexer)
    assert _argv(indexer.binary, "--password") == REFERENCE_PASSWORD


def test_an_entry_without_password_runs_without_the_option(indexer: Indexer) -> None:
    _sent(indexer, reference_password=None)
    assert "--password" not in indexer.binary.record["argv"]


def test_the_post_day_is_the_search_date(indexer: Indexer) -> None:
    _sent(indexer)
    assert _argv(indexer.binary, "--date") == "10.01.2026"


def test_the_post_day_uses_the_day_window_margins(indexer: Indexer) -> None:
    _sent(indexer)
    config = indexer.binary.record["config_text"]
    assert "\nhours = 6\n" in config
    assert "\nforward_hours = 6\n" in config


def test_a_post_time_is_the_search_date(indexer: Indexer) -> None:
    _sent(indexer, post_timestamp=POST_TIMESTAMP)
    assert _argv(indexer.binary, "--date") == str(POST_TIMESTAMP)


def test_a_post_time_uses_the_timestamp_window_margins(indexer: Indexer) -> None:
    _sent(indexer, post_timestamp=POST_TIMESTAMP)
    config = indexer.binary.record["config_text"]
    assert "\nhours = 1\n" in config
    assert "\nforward_hours = 1\n" in config


def test_the_target_gives_the_settings_category(indexer: Indexer) -> None:
    _sent(indexer, category_target="radarr")
    assert _argv(indexer.binary, "--category") == "movies"


def test_a_forced_client_category_wins(indexer: Indexer) -> None:
    _sent(indexer, client_category="mon-tv")
    assert _argv(indexer.binary, "--category") == "mon-tv"


def test_without_target_the_search_has_no_category(indexer: Indexer) -> None:
    _sent(indexer, category_target="none")
    assert "--category" not in indexer.binary.record["argv"]


# --- sent to NZBGet without review -----------------------------------------------------------


def test_the_found_nzb_is_sent_and_the_download_id_recorded(indexer: Indexer) -> None:
    done = _sent(indexer)
    assert (done["status"], done["download_id"], done["error_code"]) == (
        "sent_to_client",
        "41",
        None,
    )
    assert len(indexer.pusher.calls) == 1


def test_nzbget_receives_the_release_category_and_password(indexer: Indexer) -> None:
    _sent(indexer)
    _, request = indexer.pusher.calls[0]
    assert request.title == "T-FICTIF"
    assert request.category == "tv"
    assert isinstance(request.password, SecretStr)
    assert request.password.get_secret_value() == REFERENCE_PASSWORD
    assert request.nzb == sample_nzb().replace("@@PASSWORD@@", REFERENCE_PASSWORD).encode()


def test_nzbget_receives_no_password_when_there_is_none(indexer: Indexer) -> None:
    _sent(indexer, reference_password=None)
    assert indexer.pusher.calls[0][1].password is None


def test_a_sent_entry_has_its_times_and_run(indexer: Indexer) -> None:
    done = _sent(indexer)
    assert done["run_id"] and done["started_at"] and done["finished_at"]


def test_a_search_without_nzb_is_nzb_not_found(indexer: Indexer) -> None:
    indexer.binary.configure(no_nzb=True)
    failed = indexer.wait_status(launch(indexer)["id"], "error")
    assert failed["error_code"] == "nzb_not_found"
    assert indexer.pusher.calls == []


def test_nzbget_refusing_the_nzb_is_client_failed(indexer: Indexer) -> None:
    indexer.pusher.result = PushResult("rejected")
    failed = indexer.wait_status(launch(indexer)["id"], "error")
    assert (failed["error_code"], failed["download_id"]) == ("client_failed", None)


def test_a_failed_manual_entry_can_be_retried_and_goes_through(indexer: Indexer) -> None:
    indexer.binary.configure(no_nzb=True)
    item_id = launch(indexer)["id"]
    indexer.wait_status(item_id, "error")
    indexer.binary.configure()
    retried = indexer.client.post(f"/api/queue/{item_id}/retry", headers=indexer.csrf)
    assert retried.status_code == 200
    assert indexer.wait_status(item_id, "sent_to_client")["attempts"] == 2


def test_a_manual_entry_interrupted_by_a_restart_is_requeued_and_sent(
    idle_indexer: Indexer, client_factory: Factory, service_options: Any, data_dir: Path
) -> None:
    item_id = launch(idle_indexer)["id"]
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = 'searching', run_id = 'old-run' WHERE id = ?",
        (item_id,),
    )
    restarted = build_indexer(
        client_factory,
        service_options,
        idle_indexer.upstream,
        idle_indexer.pusher,
        idle_indexer.binary,
        worker=True,
    )
    assert restarted.wait_status(item_id, "sent_to_client")["download_id"] == "41"
    assert _argv(restarted.binary, "--password") == REFERENCE_PASSWORD


def test_a_cancelled_manual_entry_is_never_searched(idle_indexer: Indexer) -> None:
    item_id = launch(idle_indexer)["id"]
    cancelled = idle_indexer.client.post(f"/api/queue/{item_id}/cancel", headers=idle_indexer.csrf)
    assert cancelled.json()["status"] == "cancelled"
    assert not idle_indexer.binary.has_record


# --- order and priority ----------------------------------------------------------------------


def _titles(indexer: Indexer) -> list[str]:
    return [request.title for _, request in indexer.pusher.calls]


def test_entries_are_processed_in_arrival_order(indexer: Indexer) -> None:
    indexer.binary.configure(sleep=0.3)
    ids = [launch(indexer, title=f"T-{n}")["id"] for n in range(3)]
    for item_id in ids:
        indexer.wait_status(item_id, "sent_to_client")
    assert _titles(indexer) == ["T-0", "T-1", "T-2"]


def test_a_priority_entry_goes_before_the_older_waiting_entries(indexer: Indexer) -> None:
    indexer.binary.configure(sleep=0.5)
    first = launch(indexer, title="T-RUNNING")["id"]
    indexer.wait_status(first, "searching")
    waiting = launch(indexer, title="T-WAITING")["id"]
    urgent = launch(indexer, title="T-URGENT", priority=True)["id"]
    for item_id in (first, waiting, urgent):
        indexer.wait_status(item_id, "sent_to_client")
    assert _titles(indexer) == ["T-RUNNING", "T-URGENT", "T-WAITING"]


def test_a_priority_entry_never_interrupts_the_one_in_progress(indexer: Indexer) -> None:
    indexer.binary.configure(sleep=0.8)
    first = launch(indexer, title="T-RUNNING")["id"]
    indexer.wait_status(first, "searching")
    urgent = launch(indexer, title="T-URGENT", priority=True)["id"]
    time.sleep(0.3)
    assert indexer.queue_item(first)["status"] == "searching"
    assert indexer.queue_item(urgent)["status"] == "queued"
    indexer.wait_status(urgent, "sent_to_client")


def test_a_priority_entry_goes_before_an_older_rss_item(indexer: Indexer) -> None:
    indexer.binary.configure(sleep=0.5)
    first = launch(indexer, title="T-RUNNING")["id"]
    indexer.wait_status(first, "searching")
    indexer.add_feed()
    rss = indexer.item_ids(q="S01E02")["Serie.Fictive.S01E02.1080p"]
    assert indexer.trigger(rss).status_code == 200
    urgent = launch(indexer, title="T-URGENT", priority=True)["id"]
    indexer.wait_status(urgent, "sent_to_client")
    indexer.wait_status(rss, "sent_to_client")
    assert _titles(indexer) == ["T-RUNNING", "T-URGENT", "Serie.Fictive.S01E02.1080p"]


def test_two_priority_entries_keep_their_arrival_order(indexer: Indexer) -> None:
    indexer.binary.configure(sleep=0.5)
    first = launch(indexer, title="T-RUNNING")["id"]
    indexer.wait_status(first, "searching")
    one = launch(indexer, title="T-URGENT-1", priority=True)["id"]
    two = launch(indexer, title="T-URGENT-2", priority=True)["id"]
    for item_id in (one, two):
        indexer.wait_status(item_id, "sent_to_client")
    assert _titles(indexer)[1:] == ["T-URGENT-1", "T-URGENT-2"]


def test_the_next_entry_is_the_priority_one_even_if_it_is_newer(idle_indexer: Indexer) -> None:
    launch(idle_indexer, title="T-OLDER")
    urgent = launch(idle_indexer, title="T-URGENT", priority=True)["id"]
    services: Services = idle_indexer.client.app.state.services  # type: ignore[attr-defined]
    claimed = call_in_app(idle_indexer, lambda: services.queue.claim_next(services.now()))
    assert claimed.id == urgent


# --- the password -----------------------------------------------------------------------------


def test_the_password_is_stored_encrypted(idle_indexer: Indexer, data_dir: Path) -> None:
    created = launch(idle_indexer)
    rows = raw_query(data_dir, "SELECT password_enc FROM rss_items WHERE id = ?", (created["id"],))
    stored = rows[0]["password_enc"]
    assert stored and REFERENCE_PASSWORD not in stored


def test_the_password_is_nowhere_in_clear_on_disk(idle_indexer: Indexer, data_dir: Path) -> None:
    launch(idle_indexer)
    assert REFERENCE_PASSWORD.encode() not in disk_bytes(data_dir)


def test_the_password_is_in_no_api_response(idle_indexer: Indexer) -> None:
    created = launch(idle_indexer)
    texts = [
        idle_indexer.client.get("/api/queue").text,
        idle_indexer.client.get(f"/api/queue/{created['id']}/logs").text,
    ]
    assert all(REFERENCE_PASSWORD not in text for text in texts)


def test_a_manual_entry_repr_hides_the_password() -> None:
    entry = ManualEntry(
        subject="S", release="R", groups=("a.b",), password=REFERENCE_PASSWORD, post_date="10.01.2026",
        post_timestamp=None, category_target="none", category_label=None, client_category=None,
        priority=False,
    )  # fmt: skip
    assert REFERENCE_PASSWORD not in repr(entry)


def test_no_secret_reaches_the_application_logs(
    indexer: Indexer, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    _sent(indexer)
    for secret in (REFERENCE_PASSWORD, USENET_PASSWORD, NZBGET_PASSWORD):
        assert secret not in caplog.text


# --- Newznab never sees a manual entry ---------------------------------------------------------


def test_a_manual_entry_is_never_listed_by_newznab(idle_indexer: Indexer) -> None:
    idle_indexer.add_feed()
    launch(idle_indexer, title="T-MANUEL-FICTIF")
    assert "T-MANUEL-FICTIF" not in idle_indexer.newznab(t="search").text
    assert "SUJET-FICTIF" not in idle_indexer.newznab(t="search").text


def test_the_trigger_of_a_manual_entry_is_a_404_and_changes_nothing(
    idle_indexer: Indexer,
) -> None:
    created = launch(idle_indexer)
    idle_indexer.client.post(f"/api/queue/{created['id']}/cancel", headers=idle_indexer.csrf)
    assert idle_indexer.trigger(created["id"]).status_code == 404
    assert idle_indexer.queue_item(created["id"])["status"] == "cancelled"


def test_manual_entries_are_not_counted_in_the_newznab_total(idle_indexer: Indexer) -> None:
    idle_indexer.add_feed()
    before = idle_indexer.newznab(t="search").text
    launch(idle_indexer)
    assert idle_indexer.newznab(t="search").text == before


def test_manual_entry_has_no_feed_row_needed(idle_indexer: Indexer, data_dir: Path) -> None:
    launch(idle_indexer)
    assert raw_query(data_dir, "SELECT COUNT(*) FROM rss_feeds")[0][0] == 0
