"""Helpers to look at the raw SQLite file the way an attacker with the disk would."""

import sqlite3
from pathlib import Path
from typing import Any

from app.db import DB_FILENAME


def raw_query(data_dir: Path, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
    """Run a query on a separate connection (the application's own one is not used)."""
    conn = sqlite3.connect(data_dir / DB_FILENAME)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def raw_execute(data_dir: Path, sql: str, params: tuple[Any, ...] = ()) -> None:
    conn = sqlite3.connect(data_dir / DB_FILENAME)
    try:
        with conn:
            conn.execute(sql, params)
    finally:
        conn.close()


def disk_bytes(data_dir: Path) -> bytes:
    """Every byte of every file in the data directory (database, WAL, shared memory...)."""
    return b"".join(p.read_bytes() for p in sorted(data_dir.iterdir()) if p.is_file())
