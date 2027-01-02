"""Migration to v7 (ADR 0021): generic download client columns, NZBGet kept for what was sent."""

import json
import sqlite3
from pathlib import Path

import pytest

from app.db import migrate
from app.db_migrations import MIGRATIONS
from app.download_snapshot import decode_snapshot

NOW = "2026-01-10T12:00:00Z"
OLD_SNAPSHOT = {
    "nzbget_id": 41,
    "phase": "completed",
    "nzbget_status": "SUCCESS/ALL",
    "total_bytes": 10,
    "downloaded_bytes": 10,
    "remaining_bytes": None,
    "percent": 100.0,
    "download_rate_bps": None,
    "eta_seconds": None,
    "health_permille": 1000,
    "post_stage": None,
    "post_stage_progress_permille": None,
    "post_info": None,
    "final_status": "SUCCESS/ALL",
    "messages": [],
    "checked_at": NOW,
    "saved": False,
}


def _v6(tmp_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(tmp_path / "v6.db")
    conn.row_factory = sqlite3.Row
    for version, script in enumerate(MIGRATIONS[:6]):
        conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {version + 1};\nCOMMIT;")
    return conn


def _item(
    conn: sqlite3.Connection,
    key: str,
    status: str,
    nzbget_id: int | None = None,
    **columns: object,
) -> None:
    names = ", ".join(["source", "dedup_key", "title", "release_name", "status", "nzbget_id"])
    extra = "".join(f", {name}" for name in columns)
    marks = ", ?" * len(columns)
    conn.execute(
        f"INSERT INTO rss_items ({names}{extra}, created_at, updated_at, last_seen_at)"  # noqa: S608
        f" VALUES ('manual', ?, 'T', 'R', ?, ?{marks}, ?, ?, ?)",
        (key, status, nzbget_id, *columns.values(), NOW, NOW, NOW),
    )
    conn.commit()


def _row(conn: sqlite3.Connection, key: str) -> sqlite3.Row:
    row: sqlite3.Row = conn.execute(
        "SELECT * FROM rss_items WHERE dedup_key = ?", (key,)
    ).fetchone()
    return row


def test_a_sent_entry_becomes_sent_to_client(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    _item(conn, "k", "sent_to_nzbget", 41)
    migrate(conn)
    assert _row(conn, "k")["status"] == "sent_to_client"


def test_the_nzbid_becomes_a_text_download_id_of_nzbget(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    _item(conn, "k", "sent_to_nzbget", 41)
    migrate(conn)
    row = _row(conn, "k")
    assert (row["download_client"], row["download_id"]) == ("nzbget", "41")


def test_an_entry_never_sent_has_no_client(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    _item(conn, "k", "queued")
    migrate(conn)
    row = _row(conn, "k")
    assert (row["status"], row["download_client"], row["download_id"]) == ("queued", None, None)


def test_the_old_error_codes_are_renamed(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    _item(conn, "a", "error", error_code="nzbget_failed")
    _item(conn, "b", "error", error_code="nzbget_not_configured")
    _item(conn, "c", "error", error_code="nzb_not_found")
    migrate(conn)
    codes = [_row(conn, key)["error_code"] for key in ("a", "b", "c")]
    assert codes == ["client_failed", "client_not_configured", "nzb_not_found"]


def test_the_forced_category_is_kept_as_client_category(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    _item(conn, "k", "queued", nzbget_category="series-hd")
    migrate(conn)
    assert _row(conn, "k")["client_category"] == "series-hd"


def test_the_feed_category_is_kept_as_client_category(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    conn.execute(
        "INSERT INTO rss_feeds (name, url, media_type, newznab_category, category_target,"
        " nzbget_category, created_at, updated_at)"
        " VALUES ('F', 'https://f.example.invalid/rss', 'tv', 5000, 'sonarr', 'tv-hd', ?, ?)",
        (NOW, NOW),
    )
    conn.commit()
    migrate(conn)
    assert conn.execute("SELECT client_category FROM rss_feeds").fetchone()[0] == "tv-hd"


def test_a_stored_snapshot_is_still_readable(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    _item(conn, "k", "sent_to_nzbget", 41, download_snapshot=json.dumps(OLD_SNAPSHOT))
    migrate(conn)
    progress = decode_snapshot(_row(conn, "k")["download_snapshot"])
    assert progress is not None
    assert (progress.client, progress.download_id, progress.client_status) == (
        "nzbget",
        "41",
        "SUCCESS/ALL",
    )


def test_the_other_columns_are_copied(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    _item(
        conn,
        "k",
        "sent_to_nzbget",
        41,
        download_final_status="DELETED/COPY",
        force_duplicate=1,
        sending_at=NOW,
        size=1234,
        nzb_sha256="ab" * 32,
    )
    migrate(conn)
    row = _row(conn, "k")
    assert (
        row["download_final_status"],
        row["force_duplicate"],
        row["sending_at"],
        row["size"],
        row["nzb_sha256"],
    ) == ("DELETED/COPY", 1, NOW, 1234, "ab" * 32)


def test_the_logs_of_an_entry_survive_the_rebuild(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    _item(conn, "k", "sent_to_nzbget", 41)
    item_id = _row(conn, "k")["id"]
    conn.execute(
        "INSERT INTO queue_logs (item_id, seq, attempt, at, level, message)"
        " VALUES (?, 1, 1, ?, 'info', 'ligne')",
        (item_id, NOW),
    )
    conn.commit()
    migrate(conn)
    assert conn.execute("SELECT COUNT(*) FROM queue_logs").fetchone()[0] == 1


def test_the_old_status_is_no_longer_accepted(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    migrate(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO rss_items (source, dedup_key, title, release_name, status, created_at,"
            " updated_at, last_seen_at) VALUES ('manual', 'k', 'T', 'R', 'sent_to_nzbget', ?, ?, ?)",
            (NOW, NOW, NOW),
        )


def _rules(conn: sqlite3.Connection, rules: list[dict[str, object]]) -> None:
    conn.execute(
        "INSERT INTO app_settings (section, key, value, is_secret, updated_at)"
        " VALUES ('categories', 'rules', ?, 0, ?)",
        (json.dumps(rules), NOW),
    )
    conn.commit()


def _stored_rules(conn: sqlite3.Connection) -> object:
    row = conn.execute(
        "SELECT value FROM app_settings WHERE section = 'categories' AND key = 'rules'"
    ).fetchone()
    return json.loads(row[0])


def test_the_category_of_a_rule_is_renamed(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    _rules(conn, [{"pattern": "*Séries*", "target": "sonarr", "nzbget_category": "tv-hd"}])
    migrate(conn)
    assert _stored_rules(conn) == [
        {"pattern": "*Séries*", "target": "sonarr", "client_category": "tv-hd"}
    ]


def test_a_rule_without_category_keeps_its_fields_and_order(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    _rules(
        conn,
        [
            {"pattern": "*Films*", "target": "radarr", "nzbget_category": None},
            {"pattern": "*Docs*", "target": "none"},
        ],
    )
    migrate(conn)
    assert _stored_rules(conn) == [
        {"pattern": "*Films*", "target": "radarr", "client_category": None},
        {"pattern": "*Docs*", "target": "none"},
    ]


def test_no_rule_saved_stays_empty(tmp_path: Path) -> None:
    conn = _v6(tmp_path)
    _rules(conn, [])
    migrate(conn)
    assert _stored_rules(conn) == []
