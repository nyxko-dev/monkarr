"""SQLite database: pragmas, migrations, transactions, schema constraints."""

import asyncio
import sqlite3
import stat
from pathlib import Path

import pytest

from app.db import Database, StorageError, migrate
from app.db_migrations import MIGRATIONS, SCHEMA_VERSION

NOW = "2026-01-10T12:00:00Z"


def _feed(conn: sqlite3.Connection, name: str = "Flux fictif") -> int:
    cursor = conn.execute(
        "INSERT INTO rss_feeds (name, url, media_type, newznab_category, category_target,"
        " created_at, updated_at) VALUES (?, 'https://forum.example.invalid/rss', 'tv', 5000,"
        " 'sonarr', ?, ?)",
        (name, NOW, NOW),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def _item(conn: sqlite3.Connection, feed_id: int, key: str = "k1", status: str = "indexed") -> int:
    cursor = conn.execute(
        "INSERT INTO rss_items (feed_id, dedup_key, title, release_name, status, created_at,"
        " updated_at, last_seen_at) VALUES (?, ?, 'T', 'R', ?, ?, ?, ?)",
        (feed_id, key, status, NOW, NOW, NOW),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def test_a_new_database_is_at_the_latest_schema_version(database: Database) -> None:
    with database.transaction() as conn:
        assert (
            conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == len(MIGRATIONS)
        )


def test_the_database_uses_wal_and_foreign_keys(database: Database) -> None:
    with database.transaction() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_migrating_twice_changes_nothing(database: Database) -> None:
    with database.transaction() as conn:
        _feed(conn)
        migrate(conn)
        migrate(conn)
        assert conn.execute("SELECT COUNT(*) FROM rss_feeds").fetchone()[0] == 1
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_reopening_keeps_the_data(tmp_path: Path) -> None:
    first = Database.open(tmp_path)
    with first.transaction() as conn:
        _feed(conn)
    first.close()
    second = Database.open(tmp_path)
    with second.transaction() as conn:
        assert conn.execute("SELECT name FROM rss_feeds").fetchone()["name"] == "Flux fictif"
    second.close()


def test_a_database_from_a_newer_version_is_refused(tmp_path: Path) -> None:
    raw = sqlite3.connect(tmp_path / "monkarr.db")
    raw.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    raw.close()
    with pytest.raises(StorageError, match="newer"):
        Database.open(tmp_path)


def test_the_file_is_0600_and_the_directory_0700(tmp_path: Path) -> None:
    db = Database.open(tmp_path / "fresh")
    assert stat.S_IMODE(db.path.stat().st_mode) == 0o600
    assert stat.S_IMODE(db.path.parent.stat().st_mode) == 0o700
    db.close()


def test_a_failing_transaction_is_rolled_back(database: Database) -> None:
    with pytest.raises(RuntimeError), database.transaction() as conn:
        _feed(conn)
        raise RuntimeError("boom")
    with database.transaction() as conn:
        assert conn.execute("SELECT COUNT(*) FROM rss_feeds").fetchone()[0] == 0


async def test_run_executes_off_the_event_loop_thread(database: Database) -> None:
    import threading

    main = threading.get_ident()
    assert await database.run(lambda conn: threading.get_ident()) != main


async def test_concurrent_async_writers_are_serialized_without_loss(database: Database) -> None:
    with database.transaction() as conn:
        feed_id = _feed(conn)

    async def add(n: int) -> None:
        await database.run(lambda conn: _item(conn, feed_id, f"k{n}"))

    await asyncio.gather(*(add(n) for n in range(40)))
    with database.transaction() as conn:
        assert conn.execute("SELECT COUNT(*) FROM rss_items").fetchone()[0] == 40


def test_an_unknown_item_status_is_refused(database: Database) -> None:
    with database.transaction() as conn:
        feed_id = _feed(conn)
        with pytest.raises(sqlite3.IntegrityError):
            _item(conn, feed_id, status="bogus")


def test_every_documented_item_status_is_accepted(database: Database) -> None:
    statuses = ("indexed", "queued", "searching", "sending", "sent_to_nzbget", "error", "cancelled")
    with database.transaction() as conn:
        feed_id = _feed(conn)
        for n, status in enumerate(statuses):
            _item(conn, feed_id, f"k{n}", status)


def test_an_item_key_is_unique_per_feed_only(database: Database) -> None:
    with database.transaction() as conn:
        first, second = _feed(conn, "A"), _feed(conn, "B")
        _item(conn, first)
        _item(conn, second)  # same key, other feed: fine
        with pytest.raises(sqlite3.IntegrityError):
            _item(conn, first)


def test_an_item_needs_an_existing_feed(database: Database) -> None:
    with database.transaction() as conn, pytest.raises(sqlite3.IntegrityError):
        _item(conn, 999)


def test_deleting_a_feed_deletes_its_items(database: Database) -> None:
    with database.transaction() as conn:
        feed_id = _feed(conn)
        _item(conn, feed_id)
        conn.execute("DELETE FROM rss_feeds WHERE id = ?", (feed_id,))
        assert conn.execute("SELECT COUNT(*) FROM rss_items").fetchone()[0] == 0


def test_the_documented_indexes_exist(database: Database) -> None:
    with database.transaction() as conn:
        names = {
            r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")
        }
    assert {
        "idx_rss_feeds_enabled",
        "idx_rss_feeds_newznab_category",
        "idx_rss_items_status",
        "idx_rss_items_pub_date",
    } <= names


def test_using_a_closed_database_is_a_clear_error(tmp_path: Path) -> None:
    db = Database.open(tmp_path)
    db.close()
    with pytest.raises(StorageError, match="closed"), db.transaction():
        pass
