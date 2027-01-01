"""Migration to v4 (R4.10): a saved "hours after" margin of 0 becomes 1.

nzb-monkey-go v0.4.0 replaces `forward_hours = 0` by 12, so 0 is no longer a valid margin.
"""

import sqlite3
from pathlib import Path

from app.db import migrate
from app.db_migrations import MIGRATIONS

NOW = "2026-01-10T12:00:00Z"


def _v3_database(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    for version, script in enumerate(MIGRATIONS[:3]):
        conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {version + 1};\nCOMMIT;")
    return conn


def _save(conn: sqlite3.Connection, section: str, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO app_settings (section, key, value, is_secret, updated_at)"
        " VALUES (?, ?, ?, 0, ?)",
        (section, key, value, NOW),
    )
    conn.commit()


def _value(conn: sqlite3.Connection, section: str, key: str) -> str:
    row = conn.execute(
        "SELECT value FROM app_settings WHERE section = ? AND key = ?", (section, key)
    ).fetchone()
    return str(row[0])


def test_a_saved_zero_hours_after_becomes_one(tmp_path: Path) -> None:
    conn = _v3_database(tmp_path / "v3.db")
    _save(conn, "search_window", "timestamp_hours_forward", "0")
    _save(conn, "search_window", "day_hours_forward", "0")
    migrate(conn)
    assert (
        _value(conn, "search_window", "timestamp_hours_forward"),
        _value(conn, "search_window", "day_hours_forward"),
    ) == ("1", "1")


def test_other_margins_are_kept(tmp_path: Path) -> None:
    conn = _v3_database(tmp_path / "v3.db")
    _save(conn, "search_window", "day_hours_forward", "8")
    _save(conn, "search_window", "overview_timeout", "0")
    migrate(conn)
    assert (
        _value(conn, "search_window", "day_hours_forward"),
        _value(conn, "search_window", "overview_timeout"),
    ) == ("8", "0")
