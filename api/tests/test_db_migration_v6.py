"""Migration to v6: one Byparr URL in the Settings (R14.8), item sizes (R14.24)."""

import sqlite3
from pathlib import Path

from app.db import migrate
from app.db_migrations import MIGRATIONS

NOW = "2026-01-10T12:00:00Z"


def _v5(tmp_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(tmp_path / "v5.db")
    for version, script in enumerate(MIGRATIONS[:5]):
        conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {version + 1};\nCOMMIT;")
    return conn


def _feed(conn: sqlite3.Connection, name: str, use_byparr: int, byparr_url: str | None) -> None:
    conn.execute(
        "INSERT INTO rss_feeds (name, url, media_type, newznab_category, category_target,"
        " use_byparr, byparr_url, enabled, last_checked_at, created_at, updated_at)"
        " VALUES (?, 'https://f.example.invalid/rss', 'other', 8000, 'none', ?, ?, 1, ?, ?, ?)",
        (name, use_byparr, byparr_url, NOW, NOW, NOW),
    )


def _byparr_setting(conn: sqlite3.Connection) -> list[tuple[str, int]]:
    return conn.execute(
        "SELECT value, is_secret FROM app_settings WHERE section = 'byparr' AND key = 'url'"
    ).fetchall()


def test_the_url_of_the_first_feed_using_byparr_becomes_the_setting(tmp_path: Path) -> None:
    conn = _v5(tmp_path)
    _feed(conn, "A", 0, "http://unused.example.invalid")
    _feed(conn, "B", 1, "http://byparr-b.example.invalid:8191")
    _feed(conn, "C", 1, "http://byparr-c.example.invalid:8191")
    conn.commit()
    migrate(conn)
    assert _byparr_setting(conn) == [('"http://byparr-b.example.invalid:8191"', 0)]


def test_a_url_of_a_feed_not_using_byparr_is_taken_when_no_feed_uses_it(tmp_path: Path) -> None:
    conn = _v5(tmp_path)
    _feed(conn, "A", 0, None)
    _feed(conn, "B", 0, "http://byparr.example.invalid")
    conn.commit()
    migrate(conn)
    assert _byparr_setting(conn) == [('"http://byparr.example.invalid"', 0)]


def test_no_byparr_url_anywhere_sets_nothing(tmp_path: Path) -> None:
    conn = _v5(tmp_path)
    _feed(conn, "A", 0, None)
    conn.commit()
    migrate(conn)
    assert _byparr_setting(conn) == []


def test_an_existing_byparr_setting_is_kept(tmp_path: Path) -> None:
    conn = _v5(tmp_path)
    _feed(conn, "A", 1, "http://from-feed.example.invalid")
    conn.execute(
        "INSERT INTO app_settings (section, key, value, is_secret, updated_at)"
        " VALUES ('byparr', 'url', '\"http://kept.example.invalid\"', 0, ?)",
        (NOW,),
    )
    conn.commit()
    migrate(conn)
    assert _byparr_setting(conn) == [('"http://kept.example.invalid"', 0)]


def test_feeds_keep_their_byparr_choice_and_lose_their_url_column(tmp_path: Path) -> None:
    conn = _v5(tmp_path)
    _feed(conn, "A", 1, "http://byparr.example.invalid")
    _feed(conn, "B", 0, None)
    conn.commit()
    migrate(conn)
    assert conn.execute("SELECT use_byparr FROM rss_feeds ORDER BY id").fetchall() == [(1,), (0,)]
    columns = [row[1] for row in conn.execute("PRAGMA table_info(rss_feeds)")]
    assert "byparr_url" not in columns


def test_existing_items_have_no_size(tmp_path: Path) -> None:
    conn = _v5(tmp_path)
    _feed(conn, "A", 0, None)
    conn.execute(
        "INSERT INTO rss_items (feed_id, dedup_key, title, release_name, created_at, updated_at,"
        " last_seen_at) VALUES (1, 'k', 'T', 'R', ?, ?, ?)",
        (NOW, NOW, NOW),
    )
    conn.commit()
    migrate(conn)
    assert conn.execute("SELECT size FROM rss_items").fetchone() == (None,)


def test_every_feed_is_read_again_at_the_next_refresh(tmp_path: Path) -> None:
    conn = _v5(tmp_path)
    _feed(conn, "A", 0, None)
    conn.commit()
    migrate(conn)
    assert conn.execute("SELECT last_checked_at FROM rss_feeds").fetchall() == [(None,)]
