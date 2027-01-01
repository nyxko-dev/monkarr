"""Schema constraints of the queue table, its logs and the feeds (fresh database)."""

import sqlite3

import pytest

from app.db import Database

NOW = "2026-06-01T10:00:00Z"
MEDIA_TYPES = ("movie", "tv", "console", "audio", "pc", "xxx", "books", "other")


def _feed(conn: sqlite3.Connection, media_type: str = "tv") -> int:
    cursor = conn.execute(
        "INSERT INTO rss_feeds (name, url, media_type, newznab_category, category_target,"
        " created_at, updated_at) VALUES ('Flux fictif', 'https://f.example.invalid/rss', ?,"
        " 5000, 'none', ?, ?)",
        (media_type, NOW, NOW),
    )
    return int(cursor.lastrowid or 0)


def _item(conn: sqlite3.Connection, feed_id: int | None, source: str, key: str = "k1") -> int:
    cursor = conn.execute(
        "INSERT INTO rss_items (feed_id, source, dedup_key, title, release_name, created_at,"
        " updated_at, last_seen_at) VALUES (?, ?, ?, 'T', 'R', ?, ?, ?)",
        (feed_id, source, key, NOW, NOW, NOW),
    )
    return int(cursor.lastrowid or 0)


def _log(conn: sqlite3.Connection, item_id: int, seq: int = 1) -> None:
    conn.execute(
        "INSERT INTO queue_logs (item_id, seq, attempt, at, level, message)"
        " VALUES (?, ?, 1, ?, 'info', 'ligne fictive')",
        (item_id, seq, NOW),
    )


def test_a_manual_entry_needs_no_feed(database: Database) -> None:
    with database.transaction() as conn:
        _item(conn, None, "manual")
        assert conn.execute("SELECT COUNT(*) FROM rss_items").fetchone()[0] == 1


def test_an_rss_item_needs_a_feed(database: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError), database.transaction() as conn:
        _item(conn, None, "rss")


def test_a_manual_entry_cannot_belong_to_a_feed(database: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError), database.transaction() as conn:
        _item(conn, _feed(conn), "manual")


def test_the_priority_is_zero_or_one(database: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError), database.transaction() as conn:
        conn.execute(
            "INSERT INTO rss_items (feed_id, source, priority, dedup_key, title, release_name,"
            " created_at, updated_at, last_seen_at) VALUES (NULL, 'manual', 2, 'm1', 'T', 'R',"
            " ?, ?, ?)",
            (NOW, NOW, NOW),
        )


def test_new_entries_are_rss_items_without_priority_by_default(database: Database) -> None:
    with database.transaction() as conn:
        feed_id = _feed(conn)
        conn.execute(
            "INSERT INTO rss_items (feed_id, dedup_key, title, release_name, created_at,"
            " updated_at, last_seen_at) VALUES (?, 'k1', 'T', 'R', ?, ?, ?)",
            (feed_id, NOW, NOW, NOW),
        )
        row = conn.execute("SELECT source, priority, status FROM rss_items").fetchone()
        assert tuple(row) == ("rss", 0, "indexed")


def test_logs_are_deleted_with_their_entry(database: Database) -> None:
    with database.transaction() as conn:
        item_id = _item(conn, None, "manual")
        _log(conn, item_id)
        conn.execute("DELETE FROM rss_items WHERE id = ?", (item_id,))
        assert conn.execute("SELECT COUNT(*) FROM queue_logs").fetchone()[0] == 0


def test_a_log_line_needs_an_existing_entry(database: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError), database.transaction() as conn:
        _log(conn, 99)


def test_a_log_sequence_number_is_unique_per_entry(database: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError), database.transaction() as conn:
        item_id = _item(conn, None, "manual")
        _log(conn, item_id)
        _log(conn, item_id)


@pytest.mark.parametrize("media_type", MEDIA_TYPES)
def test_every_newznab_media_type_is_accepted(database: Database, media_type: str) -> None:
    with database.transaction() as conn:
        _feed(conn, media_type)
        assert conn.execute("SELECT COUNT(*) FROM rss_feeds").fetchone()[0] == 1


def test_an_unknown_media_type_is_refused(database: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError), database.transaction() as conn:
        _feed(conn, "comics")
