"""Migration to v5 (R16.8): entries get a sending time, empty for the existing ones."""

import sqlite3
from pathlib import Path

from app.db import migrate
from app.db_migrations import MIGRATIONS

NOW = "2026-01-10T12:00:00Z"


def test_existing_entries_have_no_sending_time(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "v4.db")
    for version, script in enumerate(MIGRATIONS[:4]):
        conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {version + 1};\nCOMMIT;")
    conn.execute(
        "INSERT INTO rss_items (source, dedup_key, title, release_name, status,"
        " created_at, updated_at, last_seen_at)"
        " VALUES ('manual', 'k', 'T', 'R', 'sent_to_nzbget', ?, ?, ?)",
        (NOW, NOW, NOW),
    )
    conn.commit()
    migrate(conn)
    assert conn.execute("SELECT sending_at FROM rss_items").fetchone()[0] is None
