"""Newznab trigger link: key, queueing (one job), placeholder NZB, headers, latency."""

import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote

import httpx2
import pytest

from app.newznab_placeholder import (
    NZB_NAMESPACE,
    PLACEHOLDER_POSTER,
    PLACEHOLDER_SUBJECT,
    content_disposition,
    safe_filename,
)
from tests.db_support import raw_execute, raw_query
from tests.queue_support import Indexer, Upstream
from tests.rss_support import FICTIONAL_PASSWORD, feed_with, item

NZB = "{" + NZB_NAMESPACE + "}"
WRONG_KEY = "cle-fausse-fictive"


def _first_id(indexer: Indexer, q: str = "S01E02") -> str:
    indexer.add_feed()
    return next(iter(indexer.item_ids(q=q).values()))


def _status(data_dir: Path, item_id: str) -> str:
    return str(raw_query(data_dir, "SELECT status FROM rss_items WHERE id = ?", (item_id,))[0][0])


def _parse(response: httpx2.Response) -> ET.Element:
    return ET.fromstring(response.content)  # noqa: S314 - our own output


# --- key and unknown items -------------------------------------------------------------------


def test_a_wrong_key_is_a_401(idle_indexer: Indexer) -> None:
    item_id = _first_id(idle_indexer)
    response = idle_indexer.client.get(f"/newznab/trigger/{item_id}", params={"apikey": WRONG_KEY})
    assert response.status_code == 401


def test_a_missing_key_is_a_401(idle_indexer: Indexer) -> None:
    item_id = _first_id(idle_indexer)
    assert idle_indexer.client.get(f"/newznab/trigger/{item_id}").status_code == 401


def test_a_wrong_key_is_never_echoed(idle_indexer: Indexer) -> None:
    item_id = _first_id(idle_indexer)
    response = idle_indexer.client.get(f"/newznab/trigger/{item_id}", params={"apikey": WRONG_KEY})
    assert WRONG_KEY not in response.text


def test_a_wrong_key_does_not_queue_the_item(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _first_id(idle_indexer)
    idle_indexer.client.get(f"/newznab/trigger/{item_id}", params={"apikey": WRONG_KEY})
    assert _status(data_dir, item_id) == "indexed"


def test_an_unknown_item_is_a_404(idle_indexer: Indexer) -> None:
    assert idle_indexer.trigger(9999).status_code == 404


def test_a_malformed_item_id_is_a_404(idle_indexer: Indexer) -> None:
    assert idle_indexer.trigger("abc").status_code == 404


def test_the_trigger_needs_no_session_and_no_origin(idle_indexer: Indexer) -> None:
    item_id = _first_id(idle_indexer)
    idle_indexer.client.cookies.clear()
    response = idle_indexer.client.get(
        f"/newznab/trigger/{item_id}",
        params={"apikey": idle_indexer.key},
        headers={"Origin": "http://elsewhere.invalid"},
    )
    assert response.status_code == 200


# --- queueing --------------------------------------------------------------------------------


def test_a_trigger_queues_the_item(idle_indexer: Indexer) -> None:
    item_id = _first_id(idle_indexer)
    idle_indexer.trigger(item_id)
    assert idle_indexer.queue_item(item_id)["status"] == "queued"


def test_a_trigger_counts_one_attempt_and_stamps_the_time(idle_indexer: Indexer) -> None:
    item_id = _first_id(idle_indexer)
    idle_indexer.trigger(item_id)
    queued = idle_indexer.queue_item(item_id)
    assert (queued["attempts"], queued["triggered_at"] is not None) == (1, True)


def test_a_repeated_trigger_does_not_queue_twice(idle_indexer: Indexer) -> None:
    item_id = _first_id(idle_indexer)
    idle_indexer.trigger(item_id)
    idle_indexer.trigger(item_id)
    assert idle_indexer.queue_item(item_id)["attempts"] == 1


def test_two_concurrent_triggers_make_one_queued_job(idle_indexer: Indexer) -> None:
    item_id = _first_id(idle_indexer)
    with ThreadPoolExecutor(2) as pool:
        codes = [r.status_code for r in pool.map(idle_indexer.trigger, [item_id, item_id])]
    assert codes == [200, 200]
    queued = [i for i in idle_indexer.queue() if i["status"] == "queued"]
    assert [(i["id"], i["attempts"]) for i in queued] == [(int(item_id), 1)]


def test_two_items_are_queued_independently(idle_indexer: Indexer) -> None:
    idle_indexer.add_feed()
    ids = idle_indexer.item_ids()
    for item_id in ids.values():
        idle_indexer.trigger(item_id)
    assert sorted(i["id"] for i in idle_indexer.queue()) == sorted(int(v) for v in ids.values())


@pytest.mark.parametrize("status", ["searching", "sending", "sent_to_nzbget"])
def test_a_trigger_leaves_an_item_in_progress_or_sent_alone(
    idle_indexer: Indexer, data_dir: Path, status: str
) -> None:
    item_id = _first_id(idle_indexer)
    raw_execute(
        data_dir, "UPDATE rss_items SET status = ?, attempts = 1 WHERE id = ?", (status, item_id)
    )
    response = idle_indexer.trigger(item_id)
    assert response.status_code == 200
    assert (_status(data_dir, item_id), idle_indexer.queue_item(item_id)["attempts"]) == (status, 1)


@pytest.mark.parametrize("status", ["error", "cancelled"])
def test_a_trigger_requeues_a_failed_or_cancelled_item(
    idle_indexer: Indexer, data_dir: Path, status: str
) -> None:
    item_id = _first_id(idle_indexer)
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = ?, attempts = 1, error_code = 'nzb_not_found',"
        " error_message = 'x', finished_at = '2026-01-01T00:00:00Z' WHERE id = ?",
        (status, item_id),
    )
    idle_indexer.trigger(item_id)
    queued = idle_indexer.queue_item(item_id)
    assert (queued["status"], queued["attempts"]) == ("queued", 2)
    assert (queued["error_code"], queued["error_message"], queued["finished_at"]) == (None,) * 3


def test_the_trigger_does_no_network_work(idle_indexer: Indexer, upstream: Upstream) -> None:
    item_id = _first_id(idle_indexer)
    before = upstream.requests
    idle_indexer.trigger(item_id)
    assert upstream.requests == before


# --- incomplete items ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE rss_items SET filename = NULL WHERE id = ?",
        "UPDATE rss_items SET groups = '[]' WHERE id = ?",
    ],
)
def test_an_incomplete_item_is_a_404(idle_indexer: Indexer, data_dir: Path, sql: str) -> None:
    item_id = _first_id(idle_indexer)
    raw_execute(data_dir, sql, (item_id,))
    assert idle_indexer.trigger(item_id).status_code == 404


def test_an_incomplete_item_is_marked_item_incomplete(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    item_id = _first_id(idle_indexer)
    raw_execute(data_dir, "UPDATE rss_items SET filename = NULL WHERE id = ?", (item_id,))
    idle_indexer.trigger(item_id)
    failed = idle_indexer.queue_item(item_id)
    assert (failed["status"], failed["error_code"]) == ("error", "item_incomplete")


def test_an_incomplete_item_is_not_queued(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = _first_id(idle_indexer)
    raw_execute(data_dir, "UPDATE rss_items SET filename = NULL WHERE id = ?", (item_id,))
    idle_indexer.trigger(item_id)
    assert idle_indexer.queue_item(item_id)["attempts"] == 0


# --- the placeholder NZB ---------------------------------------------------------------------


def test_the_placeholder_is_an_nzb_with_a_file(idle_indexer: Indexer) -> None:
    """Sonarr/Radarr validation: root `nzb` and at least one `file` child."""
    root = _parse(idle_indexer.trigger(_first_id(idle_indexer)))
    assert root.tag == NZB + "nzb"
    assert len(root.findall(NZB + "file")) >= 1


def test_the_placeholder_has_exactly_one_file(idle_indexer: Indexer) -> None:
    root = _parse(idle_indexer.trigger(_first_id(idle_indexer)))
    assert len(root.findall(NZB + "file")) == 1


def test_the_placeholder_file_names_its_nature(idle_indexer: Indexer) -> None:
    node = _parse(idle_indexer.trigger(_first_id(idle_indexer))).find(NZB + "file")
    assert node is not None
    assert (node.get("poster"), node.get("subject")) == (PLACEHOLDER_POSTER, PLACEHOLDER_SUBJECT)


def test_the_placeholder_carries_the_groups_and_one_segment(idle_indexer: Indexer) -> None:
    node = _parse(idle_indexer.trigger(_first_id(idle_indexer))).find(NZB + "file")
    assert node is not None
    assert [g.text for g in node.findall(f"{NZB}groups/{NZB}group")] == ["alt.binaries.fictif"]
    assert len(node.findall(f"{NZB}segments/{NZB}segment")) == 1


def test_the_placeholder_date_is_the_publication_time(idle_indexer: Indexer) -> None:
    node = _parse(idle_indexer.trigger(_first_id(idle_indexer))).find(NZB + "file")
    assert node is not None
    assert node.get("date") == str(int(datetime(2026, 1, 10, 12, 30, tzinfo=UTC).timestamp()))


def test_the_placeholder_head_titles_the_release(idle_indexer: Indexer) -> None:
    root = _parse(idle_indexer.trigger(_first_id(idle_indexer)))
    assert root.findtext(f"{NZB}head/{NZB}meta") == "Serie.Fictive.S01E02.1080p"


def test_the_placeholder_leaks_neither_password_nor_key_nor_real_subject(
    idle_indexer: Indexer,
) -> None:
    text = idle_indexer.trigger(_first_id(idle_indexer)).text
    assert FICTIONAL_PASSWORD not in text
    assert idle_indexer.key not in text
    assert "SUJETFICTIF01" not in text


def test_the_content_type_is_nzb(idle_indexer: Indexer) -> None:
    response = idle_indexer.trigger(_first_id(idle_indexer))
    assert response.headers["content-type"].split(";")[0] == "application/x-nzb"


def test_the_download_is_an_attachment_named_after_the_release(idle_indexer: Indexer) -> None:
    header = idle_indexer.trigger(_first_id(idle_indexer)).headers["content-disposition"]
    assert header.startswith('attachment; filename="Serie.Fictive.S01E02.1080p.nzb"')
    assert "filename*=UTF-8''Serie.Fictive.S01E02.1080p.nzb" in header


def test_the_trigger_response_is_never_cached_and_keeps_security_headers(
    idle_indexer: Indexer,
) -> None:
    headers = idle_indexer.trigger(_first_id(idle_indexer)).headers
    assert headers["cache-control"] == "no-store"
    assert headers["x-content-type-options"] == "nosniff"


def test_the_trigger_answers_fast(idle_indexer: Indexer) -> None:
    item_id = _first_id(idle_indexer)
    durations = []
    for _ in range(7):
        started = time.perf_counter()
        assert idle_indexer.trigger(item_id).status_code == 200
        durations.append(time.perf_counter() - started)
    assert min(durations) < 0.05


def test_a_hostile_release_name_gives_a_safe_download_name(
    idle_indexer: Indexer, upstream: Upstream
) -> None:
    upstream.body = feed_with(item("x", filename="SA", release='../../etc/pa"ss\\wdé'))
    idle_indexer.add_feed()
    item_id = next(iter(idle_indexer.item_ids().values()))
    header = idle_indexer.trigger(item_id).headers["content-disposition"]
    assert "/" not in header.split("filename*=")[0].split("filename=")[1]
    assert unquote(header.split("filename*=UTF-8''")[1]) == "etcpasswdé.nzb"
    assert '\\"' not in header


# --- unit: file names ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("release", "expected"),
    [
        ("Serie.S01E01", "Serie.S01E01.nzb"),
        ("a/b\\c", "abc.nzb"),
        ("..hidden", "hidden.nzb"),
        ("tab\there\x00x", "tabherex.nzb"),
        ('say "hi"', "say hi.nzb"),
        ("", "monkarr-7.nzb"),
        ("///", "monkarr-7.nzb"),
    ],
)
def test_safe_filename(release: str, expected: str) -> None:
    assert safe_filename(release, 7) == expected


def test_safe_filename_is_bounded() -> None:
    assert len(safe_filename("x" * 1000, 1)) <= 150 + len(".nzb")


def test_content_disposition_ascii_fallback_and_utf8_name() -> None:
    header = content_disposition("Épopée", 1)
    assert header == "attachment; filename=\"_pop_e.nzb\"; filename*=UTF-8''%C3%89pop%C3%A9e.nzb"
