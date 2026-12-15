"""Migration to v3 (ADR 0019): the NZBGet status of the downloads already followed is kept."""

import json
import sqlite3
from pathlib import Path

from app.db import migrate
from app.db_migrations import MIGRATIONS

NOW = "2026-01-10T12:00:00Z"


def _v2_database(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    for version, script in enumerate(MIGRATIONS[:2]):
        conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {version + 1};\nCOMMIT;")
    return conn


def _manual(conn: sqlite3.Connection, key: str, snapshot: str | None) -> None:
    conn.execute(
        "INSERT INTO rss_items (source, dedup_key, title, release_name, status, download_snapshot,"
        " created_at, updated_at, last_seen_at)"
        " VALUES ('manual', ?, 'T', 'R', 'sent_to_nzbget', ?, ?, ?, ?)",
        (key, snapshot, NOW, NOW, NOW),
    )
    conn.commit()


def _final_status(conn: sqlite3.Connection, key: str) -> object:
    row = conn.execute(
        "SELECT download_final_status FROM rss_items WHERE dedup_key = ?", (key,)
    ).fetchone()
    return row[0]


def test_the_status_is_read_from_the_stored_snapshot(tmp_path: Path) -> None:
    conn = _v2_database(tmp_path / "v2.db")
    _manual(conn, "copy", json.dumps({"final_status": "DELETED/COPY"}))
    migrate(conn)
    assert _final_status(conn, "copy") == "DELETED/COPY"


def test_an_entry_without_a_valid_snapshot_has_no_status(tmp_path: Path) -> None:
    conn = _v2_database(tmp_path / "v2.db")
    _manual(conn, "none", None)
    _manual(conn, "garbage", "not json")
    migrate(conn)
    assert (_final_status(conn, "none"), _final_status(conn, "garbage")) == (None, None)


def test_no_entry_is_forced_after_the_migration(tmp_path: Path) -> None:
    conn = _v2_database(tmp_path / "v2.db")
    _manual(conn, "copy", json.dumps({"final_status": "DELETED/COPY"}))
    migrate(conn)
    assert conn.execute("SELECT force_duplicate FROM rss_items").fetchone()[0] == 0
