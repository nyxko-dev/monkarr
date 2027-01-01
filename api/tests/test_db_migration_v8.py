"""Schema v8 (R18.4): every feed gets `retention_days`, 30 by default, from 0 to 365."""

import sqlite3
from pathlib import Path

import pytest

from app.db_migrations import MIGRATIONS

NOW = "2026-12-10T08:00:00Z"


def _migrated(tmp_path: Path) -> sqlite3.Connection:
    """A v7 database with one feed, then the v8 script."""
    conn = sqlite3.connect(tmp_path / "v7.db")
    for version, script in enumerate(MIGRATIONS[:7]):
        conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {version + 1};\nCOMMIT;")
    conn.execute(
        "INSERT INTO rss_feeds (name, url, media_type, newznab_category, category_target,"
        " created_at, updated_at) VALUES ('F', 'https://x.invalid', 'tv', 5000, 'sonarr', ?, ?)",
        (NOW, NOW),
    )
    conn.commit()
    conn.executescript(f"BEGIN;\n{MIGRATIONS[7]}\nPRAGMA user_version = 8;\nCOMMIT;")
    return conn


def test_an_existing_feed_keeps_its_entries_30_days(tmp_path: Path) -> None:
    conn = _migrated(tmp_path)
    assert conn.execute("SELECT retention_days FROM rss_feeds").fetchone()[0] == 30


@pytest.mark.parametrize("days", [-1, 366])
def test_a_retention_out_of_bounds_is_refused_by_the_database(tmp_path: Path, days: int) -> None:
    conn = _migrated(tmp_path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE rss_feeds SET retention_days = ?", (days,))
