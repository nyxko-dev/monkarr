"""SQLite database `MONKARR_DATA_DIR/monkarr.db`: connection, pragmas, migrations.

Concurrency model: ONE connection (`check_same_thread=False`) guarded by a lock. Every
access is a short transaction (`BEGIN IMMEDIATE` ... commit/rollback) run under that lock,
from a worker thread when called from async code (`Database.run`, `asyncio.to_thread`) so
the event loop never waits on disk. Why not a connection per call or a pool: the process is
a single worker with small data; one serialized connection avoids cross-thread connection
sharing, "database is locked" races and half-visible writes, and WAL still gives crash
safety. Nothing here ever logs or raises a message containing stored data.
"""

import asyncio
import contextlib
import os
import sqlite3
import threading
import weakref
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TypeVar

from app.db_migrations import MIGRATIONS

DB_FILENAME = "monkarr.db"
DIR_MODE = 0o700
FILE_MODE = 0o600
BUSY_TIMEOUT_MS = 5000

T = TypeVar("T")


def io_failure_message(action: str, path: Path, error: BaseException) -> str:
    """Safe, actionable message for a storage failure: path + system reason, no data.

    A permission problem almost always means the data directory is not owned by the user
    Monkarr runs as (PUID/PGID in the container), so the message says so.
    """
    reason = (error.strerror if isinstance(error, OSError) else None) or str(error)
    reason = reason or type(error).__name__
    message = f"cannot {action} {path}: {reason}"
    lowered = reason.lower()
    if isinstance(error, PermissionError) or "readonly" in lowered or "unable to open" in lowered:
        message += " (the data directory must belong to the user Monkarr runs as: PUID/PGID)"
    return message


class StorageError(Exception):
    """The database cannot be opened, migrated or used; the message holds no stored data."""


def migrate(conn: sqlite3.Connection) -> int:
    """Bring the schema to the latest version; a no-op when it already is. Returns the version."""
    current = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if current > len(MIGRATIONS):
        raise StorageError(
            f"the database schema (v{current}) is newer than this version of Monkarr "
            f"(v{len(MIGRATIONS)}): update the application"
        )
    if current == len(MIGRATIONS):
        return current
    # A migration may rebuild a parent table (SQLite cannot alter a constraint): dropping it with
    # the foreign keys on would cascade to its rows' children. They are off during the migrations
    # (the pragma is a no-op inside a transaction) and checked before each commit, then restored.
    foreign_keys = int(conn.execute("PRAGMA foreign_keys").fetchone()[0])
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        for version in range(current, len(MIGRATIONS)):
            bump = f"PRAGMA user_version = {version + 1};"
            try:
                conn.executescript(f"BEGIN IMMEDIATE;\n{MIGRATIONS[version]}\n{bump}")
                if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise StorageError(f"migration to v{version + 1} broke a foreign key")
                conn.commit()
            except sqlite3.Error, StorageError:
                if conn.in_transaction:
                    conn.rollback()
                raise
    finally:
        conn.execute(f"PRAGMA foreign_keys = {'ON' if foreign_keys else 'OFF'}")
    return len(MIGRATIONS)


class Database:
    """Single serialized SQLite connection (see the module docstring)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        try:
            path.parent.mkdir(mode=DIR_MODE, parents=True, exist_ok=True)
            path.parent.chmod(DIR_MODE)
            # Create the file 0600 first: SQLite gives the -wal/-shm files the same mode.
            os.close(os.open(path, os.O_CREAT | os.O_RDWR, FILE_MODE))
            path.chmod(FILE_MODE)
            conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        except (OSError, sqlite3.Error) as error:
            raise StorageError(io_failure_message("open", path, error)) from None
        conn.row_factory = sqlite3.Row
        self._conn: sqlite3.Connection | None = conn
        weakref.finalize(self, conn.close)
        try:
            conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("PRAGMA foreign_keys = ON")
            migrate(conn)
        except sqlite3.Error as error:
            conn.close()
            raise StorageError(io_failure_message("initialize", path, error)) from None

    @classmethod
    def open(cls, data_dir: Path) -> Database:
        return cls(data_dir / DB_FILENAME)

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Exclusive write transaction: committed on success, rolled back on any exception."""
        with self._lock:
            conn = self._conn
            if conn is None:
                raise StorageError("the database is closed")
            try:
                conn.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as error:
                raise StorageError(io_failure_message("write", self.path, error)) from None
            try:
                yield conn
            except BaseException:
                conn.rollback()
                raise
            try:
                conn.commit()
            except sqlite3.OperationalError as error:
                conn.rollback()
                raise StorageError(io_failure_message("write", self.path, error)) from None

    async def run(self, work: Callable[[sqlite3.Connection], T]) -> T:
        """Run `work(conn)` in one transaction on a worker thread (never blocks the loop)."""

        def call() -> T:
            with self.transaction() as conn:
                return work(conn)

        return await asyncio.to_thread(call)

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None
