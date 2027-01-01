"""POST /api/queue/clear: hides the finished entries only (ADR 0014, R20)."""

from pathlib import Path

import pytest

from tests.api_support import CSRF_HEADER
from tests.db_support import raw_execute, raw_query
from tests.queue_support import Indexer, launch

CLEAR = "/api/queue/clear"
_STATES = {
    "error": "status = 'error', error_code = 'nzb_not_found'",
    "cancelled": "status = 'cancelled'",
    "sent_completed": "status = 'sent_to_client', download_client = 'nzbget', download_id = '41', download_phase = 'completed'",
    "sent_warning": "status = 'sent_to_client', download_client = 'nzbget', download_id = '41', download_phase = 'warning'",
    "sent_failed": "status = 'sent_to_client', download_client = 'nzbget', download_id = '41', download_phase = 'failed'",
    "sent_deleted": "status = 'sent_to_client', download_client = 'nzbget', download_id = '41', download_phase = 'deleted'",
    "sent_gone": (
        "status = 'sent_to_client', download_client = 'nzbget', download_id = '41', download_phase = 'downloading',"
        " download_gone_at = '2026-01-12T21:00:00Z'"
    ),
    "sent_gone_without_phase": (
        "status = 'sent_to_client', download_client = 'nzbget', download_id = '41', download_gone_at = '2026-01-12T21:00:00Z'"
    ),
    "queued": "status = 'queued'",
    "searching": "status = 'searching'",
    "sending": "status = 'sending'",
    "sent_not_polled": "status = 'sent_to_client', download_client = 'nzbget', download_id = '41'",
    "sent_downloading": "status = 'sent_to_client', download_client = 'nzbget', download_id = '41', download_phase = 'downloading'",
    "sent_paused": "status = 'sent_to_client', download_client = 'nzbget', download_id = '41', download_phase = 'paused'",
    "sent_post_processing": (
        "status = 'sent_to_client', download_client = 'nzbget', download_id = '41', download_phase = 'post_processing'"
    ),
    "sent_unknown": "status = 'sent_to_client', download_client = 'nzbget', download_id = '41', download_phase = 'unknown'",
}
FINISHED = ["error", "cancelled", "sent_completed", "sent_warning", "sent_failed", "sent_deleted",
            "sent_gone", "sent_gone_without_phase"]  # fmt: skip
UNFINISHED = ["queued", "searching", "sending", "sent_not_polled", "sent_downloading",
              "sent_paused", "sent_post_processing", "sent_unknown"]  # fmt: skip


def _entry(indexer: Indexer, data_dir: Path, state: str) -> int:
    """A queue entry forced into `state` (the worker is not running)."""
    item_id: int = launch(indexer)["id"]
    raw_execute(data_dir, f"UPDATE rss_items SET {_STATES[state]} WHERE id = ?", (item_id,))  # noqa: S608
    return item_id


def _visible(indexer: Indexer) -> set[int]:
    return {entry["id"] for entry in indexer.queue()}


@pytest.mark.parametrize("state", FINISHED)
def test_clear_hides_a_finished_entry(idle_indexer: Indexer, data_dir: Path, state: str) -> None:
    item_id = _entry(idle_indexer, data_dir, state)
    assert idle_indexer.client.post(CLEAR, headers=idle_indexer.csrf).status_code == 200
    assert item_id not in _visible(idle_indexer)


@pytest.mark.parametrize("state", UNFINISHED)
def test_clear_keeps_an_unfinished_entry(idle_indexer: Indexer, data_dir: Path, state: str) -> None:
    item_id = _entry(idle_indexer, data_dir, state)
    idle_indexer.client.post(CLEAR, headers=idle_indexer.csrf)
    assert item_id in _visible(idle_indexer)


def test_clear_answers_the_number_of_entries_hidden(idle_indexer: Indexer, data_dir: Path) -> None:
    for state in [*FINISHED, *UNFINISHED]:
        _entry(idle_indexer, data_dir, state)
    response = idle_indexer.client.post(CLEAR, headers=idle_indexer.csrf)
    assert response.json() == {"removed": len(FINISHED)}


def test_clear_hides_exactly_the_finished_entries(idle_indexer: Indexer, data_dir: Path) -> None:
    kept = {_entry(idle_indexer, data_dir, state) for state in UNFINISHED}
    for state in FINISHED:
        _entry(idle_indexer, data_dir, state)
    idle_indexer.client.post(CLEAR, headers=idle_indexer.csrf)
    assert _visible(idle_indexer) == kept


def test_clear_with_nothing_to_clear_removes_nothing(idle_indexer: Indexer) -> None:
    response = idle_indexer.client.post(CLEAR, headers=idle_indexer.csrf)
    assert response.json() == {"removed": 0}


def test_clearing_twice_removes_nothing_the_second_time(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    _entry(idle_indexer, data_dir, "error")
    idle_indexer.client.post(CLEAR, headers=idle_indexer.csrf)
    assert idle_indexer.client.post(CLEAR, headers=idle_indexer.csrf).json() == {"removed": 0}


def test_a_cleared_entry_is_kept_until_the_purge(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _entry(idle_indexer, data_dir, "error")
    idle_indexer.client.post(CLEAR, headers=idle_indexer.csrf)
    rows = raw_query(data_dir, "SELECT hidden_at FROM rss_items WHERE id = ?", (item_id,))
    assert rows[0][0] is not None


def test_clear_requires_the_csrf_token(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _entry(idle_indexer, data_dir, "error")
    response = idle_indexer.client.post(CLEAR)
    assert (response.status_code, response.json()["error"]["code"]) == (403, "csrf_invalid")
    assert item_id in _visible(idle_indexer)


def test_clear_refuses_a_wrong_csrf_token(idle_indexer: Indexer) -> None:
    response = idle_indexer.client.post(CLEAR, headers={CSRF_HEADER: "wrong-token"})
    assert response.status_code == 403


def test_clear_requires_a_session(idle_indexer: Indexer) -> None:
    csrf = idle_indexer.csrf
    idle_indexer.client.cookies.clear()
    assert idle_indexer.client.post(CLEAR, headers=csrf).status_code == 401
