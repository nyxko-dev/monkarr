"""Queue entry logs: live capture, paging, cap, attempts, redaction (ADR 0013)."""

import time
from pathlib import Path
from typing import Any

import pytest

from app.queue_logs import MAX_LINES_PER_ATTEMPT, TRUNCATION_MESSAGE, attempt_separator
from app.queue_store import ERROR_MESSAGES
from app.redaction import MASK
from tests.conftest import REFERENCE_PASSWORD, USENET_PASSWORD
from tests.db_support import raw_query
from tests.queue_support import Indexer, Upstream, launch
from tests.rss_support import feed_with, item

LOG_KEYS = {"seq", "at", "level", "message"}


def _logs(indexer: Indexer, item_id: int | str, after: int | None = None) -> dict[str, Any]:
    params = {} if after is None else {"after": after}
    response = indexer.client.get(f"/api/queue/{item_id}/logs", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _messages(indexer: Indexer, item_id: int | str) -> list[str]:
    return [line["message"] for line in _logs(indexer, item_id)["lines"]]


def _wait_done(indexer: Indexer, item_id: int | str, timeout: float = 15.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = _logs(indexer, item_id)
        if body["done"]:
            return body
        time.sleep(0.03)
    raise AssertionError("the log never reported done")


def _sent(indexer: Indexer, **overrides: Any) -> int:
    item_id: int = launch(indexer, **overrides)["id"]
    indexer.wait_status(item_id, "sent_to_client")
    return item_id


# --- shape -----------------------------------------------------------------------------------


def test_the_log_answer_has_exactly_the_contract_keys(indexer: Indexer) -> None:
    body = _logs(indexer, _sent(indexer))
    assert set(body) == {"lines", "attempt", "done"}


def test_a_log_line_has_exactly_the_contract_keys(indexer: Indexer) -> None:
    lines = _logs(indexer, _sent(indexer))["lines"]
    assert lines and all(set(line) == LOG_KEYS for line in lines)


def test_the_sequence_starts_at_one_and_is_contiguous(indexer: Indexer) -> None:
    seqs = [line["seq"] for line in _logs(indexer, _sent(indexer))["lines"]]
    assert seqs == list(range(1, len(seqs) + 1))


def test_the_attempt_is_the_entry_attempt_number(indexer: Indexer) -> None:
    assert _logs(indexer, _sent(indexer))["attempt"] == 1


def test_the_log_holds_the_search_output(indexer: Indexer) -> None:
    messages = _messages(indexer, _sent(indexer))
    assert any("Searching the Usenet server" in m for m in messages)


def test_the_log_ends_with_the_send_to_nzbget(indexer: Indexer) -> None:
    assert _messages(indexer, _sent(indexer))[-1] == "Sent to NZBGet (id 41)"


def test_the_queue_counts_the_log_lines(indexer: Indexer) -> None:
    item_id = _sent(indexer)
    _wait_done(indexer, item_id)
    assert indexer.queue_item(item_id)["log_lines"] == len(_messages(indexer, item_id))


def test_a_queued_entry_has_an_empty_log(idle_indexer: Indexer) -> None:
    body = _logs(idle_indexer, launch(idle_indexer)["id"])
    assert (body["lines"], body["done"]) == ([], False)


# --- live ------------------------------------------------------------------------------------


def test_lines_appear_while_the_entry_is_searching(indexer: Indexer) -> None:
    indexer.search.configure(sleep=3.0)
    item_id = launch(indexer)["id"]
    deadline = time.monotonic() + 10
    lines: list[dict[str, Any]] = []
    while not lines and time.monotonic() < deadline:
        lines = _logs(indexer, item_id)["lines"]
        time.sleep(0.03)
    assert lines
    assert indexer.queue_item(item_id)["status"] == "searching"
    assert _logs(indexer, item_id)["done"] is False


def test_polling_the_log_of_a_searching_entry_never_touches_the_search(
    indexer: Indexer, monkeypatch: pytest.MonkeyPatch
) -> None:
    indexer.search.configure(sleep=2.0)
    item_id = launch(indexer)["id"]
    indexer.wait_status(item_id, "searching")
    touched: list[str] = []
    search_type = type(indexer.search)

    def busy(_: object) -> bool:
        touched.append("busy")
        return False

    def run(*_args: object, **_kwargs: object) -> None:
        touched.append("run")

    monkeypatch.setattr(search_type, "busy", property(busy))
    monkeypatch.setattr(search_type, "run", run)
    for _ in range(25):
        _logs(indexer, item_id)
    assert touched == []  # the route only reads the database
    assert indexer.queue_item(item_id)["status"] == "searching"


def test_the_log_is_not_done_while_the_entry_is_in_progress(indexer: Indexer) -> None:
    indexer.search.configure(sleep=1.0)
    item_id = launch(indexer)["id"]
    indexer.wait_status(item_id, "searching")
    assert _logs(indexer, item_id)["done"] is False


def test_the_log_is_done_with_its_last_line_once_the_entry_is_finished(indexer: Indexer) -> None:
    item_id = launch(indexer)["id"]
    body = _wait_done(indexer, item_id)
    assert body["lines"][-1]["message"] == "Sent to NZBGet (id 41)"


def test_a_failed_entry_log_ends_with_its_fixed_error_message(indexer: Indexer) -> None:
    indexer.search.configure(no_nzb=True)
    item_id = launch(indexer)["id"]
    last = _wait_done(indexer, item_id)["lines"][-1]
    assert (last["level"], last["message"]) == ("error", ERROR_MESSAGES["nzb_not_found"])


def test_cancelling_a_searching_entry_closes_its_log(indexer: Indexer) -> None:
    indexer.search.configure(hang=True)
    item_id = launch(indexer)["id"]
    indexer.wait_status(item_id, "searching")
    time.sleep(0.3)
    cancelled = indexer.client.post(f"/api/queue/{item_id}/cancel", headers=indexer.csrf)
    assert cancelled.status_code == 200
    body = _wait_done(indexer, item_id)
    assert "Run cancelled" in [line["message"] for line in body["lines"]]


# --- paging ----------------------------------------------------------------------------------


def test_after_returns_only_the_later_lines(indexer: Indexer) -> None:
    item_id = _sent(indexer)
    full = _logs(indexer, item_id)["lines"]
    later = _logs(indexer, item_id, after=full[2]["seq"])["lines"]
    assert later == full[3:]


def test_after_the_last_line_returns_nothing(indexer: Indexer) -> None:
    item_id = _sent(indexer)
    last = _logs(indexer, item_id)["lines"][-1]["seq"]
    assert _logs(indexer, item_id, after=last)["lines"] == []


def test_a_negative_after_is_refused(indexer: Indexer) -> None:
    item_id = _sent(indexer)
    assert indexer.client.get(f"/api/queue/{item_id}/logs", params={"after": -1}).status_code == 422


def test_a_non_numeric_after_is_refused(indexer: Indexer) -> None:
    item_id = _sent(indexer)
    assert (
        indexer.client.get(f"/api/queue/{item_id}/logs", params={"after": "x"}).status_code == 422
    )


def test_the_log_of_an_unknown_entry_is_a_404(indexer: Indexer) -> None:
    response = indexer.client.get("/api/queue/987654/logs")
    assert (response.status_code, response.json()["error"]["code"]) == (404, "queue_item_not_found")


def test_the_log_of_a_removed_entry_is_a_404(indexer: Indexer) -> None:
    item_id = _sent(indexer)
    _wait_done(indexer, item_id)
    assert indexer.client.delete(f"/api/queue/{item_id}", headers=indexer.csrf).status_code == 204
    assert indexer.client.get(f"/api/queue/{item_id}/logs").status_code == 404


def test_an_rss_entry_has_a_log_too(indexer: Indexer) -> None:
    indexer.add_feed()
    item_id = indexer.item_ids(q="S01E02")["Serie.Fictive.S01E02.1080p"]
    indexer.trigger(item_id)
    indexer.wait_status(item_id, "sent_to_client")
    assert _messages(indexer, item_id)[-1] == "Sent to NZBGet (id 41)"


def test_an_entry_that_fails_before_the_search_has_the_reason_in_its_log(
    indexer: Indexer, upstream: Upstream
) -> None:
    upstream.body = feed_with(item("A", filename="SA", release="Rel.A", pub_date=None))
    indexer.add_feed()
    item_id = next(iter(indexer.item_ids().values()))
    indexer.trigger(item_id)
    indexer.wait_status(item_id, "error")
    last = _wait_done(indexer, item_id)["lines"][-1]
    assert last["message"] == ERROR_MESSAGES["no_post_date"]


# --- redaction -------------------------------------------------------------------------------


def test_the_reference_password_never_reaches_the_log(indexer: Indexer) -> None:
    indexer.search.configure(lines=["token {REFERENCE} end"])
    item_id = _sent(indexer)
    text = " ".join(_messages(indexer, item_id))
    assert REFERENCE_PASSWORD not in text
    assert MASK in text


def test_the_usenet_credentials_never_reach_the_log(indexer: Indexer) -> None:
    indexer.search.configure(
        lines=["auth failed for {USENET_USER}", "bad pass {USENET_PASSWORD} end"]
    )
    item_id = _sent(indexer)
    text = " ".join(_messages(indexer, item_id))
    assert USENET_PASSWORD not in text
    assert "usenet-user-fictif" not in text


def test_the_stored_log_never_holds_a_secret(indexer: Indexer, data_dir: Path) -> None:
    indexer.search.configure(
        lines=["token {REFERENCE} end", "auth {USENET_USER} {USENET_PASSWORD}"]
    )
    item_id = _sent(indexer)
    _wait_done(indexer, item_id)
    stored = " ".join(r["message"] for r in raw_query(data_dir, "SELECT message FROM queue_logs"))
    assert REFERENCE_PASSWORD not in stored
    assert USENET_PASSWORD not in stored


# --- cap -------------------------------------------------------------------------------------


def _flood(indexer: Indexer) -> None:
    indexer.search.configure(lines=[f"noise {n}" for n in range(MAX_LINES_PER_ATTEMPT + 500)])


def test_an_attempt_keeps_at_most_the_cap_plus_the_truncation_line(indexer: Indexer) -> None:
    _flood(indexer)
    item_id = _sent(indexer)
    body = _wait_done(indexer, item_id)
    assert len(body["lines"]) == MAX_LINES_PER_ATTEMPT + 1


def test_the_truncation_line_comes_last_and_once(indexer: Indexer) -> None:
    _flood(indexer)
    item_id = _sent(indexer)
    messages = [line["message"] for line in _wait_done(indexer, item_id)["lines"]]
    assert messages[-1] == TRUNCATION_MESSAGE
    assert messages.count(TRUNCATION_MESSAGE) == 1


def test_the_lines_before_the_cap_are_kept_in_order(indexer: Indexer) -> None:
    _flood(indexer)
    item_id = _sent(indexer)
    messages = [line["message"] for line in _wait_done(indexer, item_id)["lines"]]
    assert messages[MAX_LINES_PER_ATTEMPT - 1].startswith("noise ")
    assert "noise 0" in messages


def test_a_short_log_is_not_truncated(indexer: Indexer) -> None:
    assert TRUNCATION_MESSAGE not in _messages(indexer, _sent(indexer))


# --- attempts --------------------------------------------------------------------------------


def _retry(indexer: Indexer, item_id: int) -> None:
    response = indexer.client.post(f"/api/queue/{item_id}/retry", headers=indexer.csrf)
    assert response.status_code == 200


def _failed_then_retried(indexer: Indexer) -> int:
    indexer.search.configure(no_nzb=True)
    item_id: int = launch(indexer)["id"]
    indexer.wait_status(item_id, "error")
    _wait_done(indexer, item_id)
    indexer.search.configure()
    _retry(indexer, item_id)
    indexer.wait_status(item_id, "sent_to_client")
    _wait_done(indexer, item_id)
    return item_id


def test_the_first_attempt_has_no_separator(indexer: Indexer) -> None:
    messages = _messages(indexer, _sent(indexer))
    assert not any(m.startswith("--- Attempt") for m in messages)


def test_a_retry_writes_one_attempt_separator(indexer: Indexer) -> None:
    messages = _messages(indexer, _failed_then_retried(indexer))
    assert messages.count(attempt_separator(2)) == 1


def test_the_separator_has_the_format_the_interface_recognises(indexer: Indexer) -> None:
    item_id = _failed_then_retried(indexer)
    lines = _logs(indexer, item_id)["lines"]
    separator = next(line for line in lines if "attempt" in line["message"].lower())
    assert (separator["message"], separator["level"]) == ("--- attempt 2 ---", "info")


def test_a_retry_keeps_the_lines_of_the_previous_attempt(indexer: Indexer) -> None:
    item_id = _failed_then_retried(indexer)
    messages = _messages(indexer, item_id)
    assert messages.index(ERROR_MESSAGES["nzb_not_found"]) < messages.index(attempt_separator(2))


def test_the_sequence_continues_across_attempts(indexer: Indexer) -> None:
    item_id = _failed_then_retried(indexer)
    seqs = [line["seq"] for line in _logs(indexer, item_id)["lines"]]
    assert seqs == list(range(1, len(seqs) + 1))


def test_the_log_reports_the_current_attempt(indexer: Indexer) -> None:
    assert _logs(indexer, _failed_then_retried(indexer))["attempt"] == 2


def test_each_attempt_has_its_own_cap(indexer: Indexer, data_dir: Path) -> None:
    indexer.search.configure(
        no_nzb=True, lines=[f"noise {n}" for n in range(MAX_LINES_PER_ATTEMPT + 500)]
    )
    item_id = launch(indexer)["id"]
    indexer.wait_status(item_id, "error")
    _wait_done(indexer, item_id)
    _retry(indexer, item_id)
    indexer.wait_status(item_id, "error")
    _wait_done(indexer, item_id)
    counts = {
        r["attempt"]: r["n"]
        for r in raw_query(
            data_dir, "SELECT attempt, COUNT(*) AS n FROM queue_logs GROUP BY attempt"
        )
    }
    assert counts == {1: MAX_LINES_PER_ATTEMPT + 1, 2: MAX_LINES_PER_ATTEMPT + 1}
