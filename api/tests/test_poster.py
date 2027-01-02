"""The poster: read from a feed or typed for a manual entry, stored, and handed to the search (R1.7)."""

import sqlite3
from pathlib import Path

from app.db_migrations import MIGRATIONS
from app.rss_items import ManualEntry
from app.rss_parser import parse_feed
from tests.db_support import raw_query
from tests.parse_support import exclusions
from tests.queue_support import Indexer, Upstream, launch
from tests.rss_support import feed_with, item

POSTER = "who@example.invalid"
DC_ROOT = '<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>'


def _dc_feed(*, author: str = "", creator: str = "") -> bytes:
    body = item().replace(
        "</item>",
        (f"<author>{author}</author>" if author else "")
        + (f"<dc:creator>{creator}</dc:creator>" if creator else "")
        + "</item>",
    )
    return f"<?xml version='1.0'?>{DC_ROOT}<title>F</title>{body}</channel></rss>".encode()


# --- RSS: the poster is a 13th mapping field -------------------------------------------------


def test_the_default_mapping_reads_the_poster_from_the_author_element() -> None:
    document = feed_with(item(author=POSTER))
    assert parse_feed(document).items[0].poster == POSTER


def test_the_default_mapping_falls_back_to_the_dc_creator_element() -> None:
    assert parse_feed(_dc_feed(creator=POSTER)).items[0].poster == POSTER


def test_the_author_wins_over_the_dc_creator() -> None:
    assert parse_feed(_dc_feed(author=POSTER, creator="other@example.invalid")).items[0].poster == (
        POSTER
    )


def test_an_item_without_author_has_no_poster() -> None:
    assert parse_feed(feed_with(item())).items[0].poster is None


def test_the_exclusions_never_change_the_poster() -> None:
    document = feed_with(item(author="who[PUB]@example.invalid"))
    assert parse_feed(document, exclusions=exclusions("[PUB]")).items[0].poster == (
        "who[PUB]@example.invalid"
    )


def test_the_poster_is_capped_like_the_other_text_fields() -> None:
    document = feed_with(item(author="a" * 500))
    assert len(parse_feed(document).items[0].poster or "") == 300


def test_the_matched_source_of_the_poster_is_reported() -> None:
    document = feed_with(item(author=POSTER))
    assert parse_feed(document).items[0].matched["poster"] == "author"


# --- manual entries ----------------------------------------------------------------------------


def test_a_manual_entry_stores_the_poster(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = launch(idle_indexer, poster=POSTER)["id"]
    rows = raw_query(data_dir, "SELECT poster FROM rss_items WHERE id = ?", (item_id,))
    assert rows[0]["poster"] == POSTER


def test_a_manual_entry_without_poster_stores_none(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = launch(idle_indexer)["id"]
    rows = raw_query(data_dir, "SELECT poster FROM rss_items WHERE id = ?", (item_id,))
    assert rows[0]["poster"] is None


def test_the_poster_of_a_manual_entry_reaches_the_search(indexer: Indexer) -> None:
    item_id = launch(indexer, poster=POSTER)["id"]
    indexer.wait_status(item_id, "sent_to_client")
    assert indexer.search.spec.poster == POSTER


def test_a_manual_entry_without_poster_searches_without_one(indexer: Indexer) -> None:
    indexer.wait_status(launch(indexer)["id"], "sent_to_client")
    assert indexer.search.spec.poster is None


def test_a_poster_with_a_control_character_is_refused(idle_indexer: Indexer) -> None:
    response = idle_indexer.client.post(
        "/api/queue",
        json={
            "subject": "S",
            "groups": ["a.b.example"],
            "post_date": "10.01.2026",
            "poster": "who\u0007@example.invalid",
        },
        headers=idle_indexer.csrf,
    )
    assert response.status_code == 422
    assert "example.invalid" not in response.text


def test_a_poster_over_300_characters_is_refused(idle_indexer: Indexer) -> None:
    response = idle_indexer.client.post(
        "/api/queue",
        json={
            "subject": "S",
            "groups": ["a.b.example"],
            "post_date": "10.01.2026",
            "poster": "a" * 301,
        },
        headers=idle_indexer.csrf,
    )
    assert response.status_code == 422


def test_the_repr_of_a_manual_entry_hides_everything() -> None:
    entry = ManualEntry(
        subject="S",
        release="R",
        groups=("a.b.c",),
        password=None,
        post_date="10.01.2026",
        post_timestamp=None,
        category_target="none",
        category_label=None,
        client_category=None,
        priority=False,
        poster=POSTER,
    )
    assert POSTER not in repr(entry)


# --- RSS entries ---------------------------------------------------------------------------------


def test_the_poster_of_a_feed_item_is_stored_and_reaches_the_search(
    indexer: Indexer, upstream: Upstream, data_dir: Path
) -> None:
    upstream.body = feed_with(item(author=POSTER))
    indexer.add_feed()
    item_id = next(iter(indexer.item_ids().values()))
    indexer.trigger(item_id)
    indexer.wait_status(item_id, "sent_to_client")
    assert indexer.search.spec.poster == POSTER
    rows = raw_query(data_dir, "SELECT poster FROM rss_items WHERE id = ?", (int(item_id),))
    assert rows[0]["poster"] == POSTER


# --- schema v9 -------------------------------------------------------------------------------------


def test_the_schema_v9_adds_the_poster_column_to_existing_entries(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "v8.db")
    for version, script in enumerate(MIGRATIONS[:8]):
        conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {version + 1};\nCOMMIT;")
    conn.execute(
        "INSERT INTO rss_items (source, dedup_key, title, release_name, status, created_at,"
        " updated_at, last_seen_at) VALUES ('manual', 'k', 'T', 'R', 'queued', 'x', 'x', 'x')"
    )
    conn.commit()
    conn.executescript(f"BEGIN;\n{MIGRATIONS[8]}\nPRAGMA user_version = 9;\nCOMMIT;")
    assert conn.execute("SELECT poster FROM rss_items").fetchone()[0] is None
