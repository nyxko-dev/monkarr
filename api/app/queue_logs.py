"""Log of a queue entry: the redacted nzb-monkey-go output of each attempt (ADR 0013).

Lines are stored in `queue_logs(item_id, seq, attempt, at, level, message)`, deleted with their
entry. `seq` grows by one per line across the attempts of an entry (a retry keeps the previous
lines), so a client pages with `after=<last seq>`. At most `MAX_LINES_PER_ATTEMPT` lines are kept
per attempt, then one "log truncated" line. A line is only ever written AFTER redaction (the
runner redacts the output before it calls the sink); the texts added by the worker are fixed.
"""

import asyncio
import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from app.db import Database
from app.redaction import EventLevel
from app.timefmt import to_iso

log = logging.getLogger("monkarr.queue")

MAX_LINES_PER_ATTEMPT = 2000
TRUNCATION_MESSAGE = "Log truncated: the following lines are not kept"
MAX_PAGE_LINES = 5000
"""Most lines returned by one read (a client continues from the last `seq`)."""


def attempt_separator(attempt: int) -> str:
    return f"--- attempt {attempt} ---"


@dataclass(frozen=True)
class LogLine:
    seq: int
    at: str
    level: EventLevel
    message: str


@dataclass(frozen=True)
class PendingLine:
    at: str
    level: EventLevel
    message: str


class QueueLogStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def append(self, item_id: int, attempt: int, lines: list[PendingLine]) -> int:
        """Append lines to the entry's log, keeping the per-attempt cap. Returns lines written.

        One transaction: the sequence numbers are contiguous, and past the cap one truncation
        line is written once and every later line of that attempt is dropped.
        """

        def work(conn: sqlite3.Connection) -> int:
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS last,"
                " COALESCE(SUM(attempt = ?), 0) AS in_attempt FROM queue_logs WHERE item_id = ?",
                (attempt, item_id),
            ).fetchone()
            seq, count = int(row["last"]), int(row["in_attempt"])
            written = 0
            for line in lines:
                if count > MAX_LINES_PER_ATTEMPT:
                    break
                level, message = line.level, line.message
                if count == MAX_LINES_PER_ATTEMPT:
                    level, message = "warning", TRUNCATION_MESSAGE
                seq += 1
                count += 1
                written += 1
                conn.execute(
                    "INSERT INTO queue_logs (item_id, seq, attempt, at, level, message)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (item_id, seq, attempt, line.at, level, message),
                )
            return written

        return await self._db.run(work)

    async def start_attempt(self, item_id: int, attempt: int, now: datetime) -> None:
        """Write the "attempt N" separator of a retry (once: a restart resumes the same attempt)."""
        if attempt <= 1:
            return

        def has_lines(conn: sqlite3.Connection) -> bool:
            return (
                conn.execute(
                    "SELECT 1 FROM queue_logs WHERE item_id = ? AND attempt = ?", (item_id, attempt)
                ).fetchone()
                is not None
            )

        if not await self._db.run(has_lines):
            separator = PendingLine(to_iso(now), "info", attempt_separator(attempt))
            await self.append(item_id, attempt, [separator])

    async def read(self, item_id: int, after: int) -> list[LogLine]:
        """Lines with `seq > after`, oldest first, at most `MAX_PAGE_LINES`."""

        def work(conn: sqlite3.Connection) -> list[LogLine]:
            rows = conn.execute(
                "SELECT seq, at, level, message FROM queue_logs WHERE item_id = ? AND seq > ?"
                " ORDER BY seq LIMIT ?",
                (item_id, after, MAX_PAGE_LINES),
            )
            return [LogLine(r["seq"], r["at"], r["level"], r["message"]) for r in rows]

        return await self._db.run(work)

    async def has_more(self, item_id: int, after: int) -> bool:
        def work(conn: sqlite3.Connection) -> bool:
            row = conn.execute(
                "SELECT 1 FROM queue_logs WHERE item_id = ? AND seq > ? LIMIT 1", (item_id, after)
            ).fetchone()
            return row is not None

        return await self._db.run(work)


class LogWriter:
    """Collects the lines of one attempt (synchronous `add`) and writes them in order, live.

    A single background task writes the pending batches one after the other, so lines reach the
    database in order and a reader never sees a gap. A storage failure is logged (type only) and
    never stops the search.
    """

    def __init__(
        self, store: QueueLogStore, item_id: int, attempt: int, clock: Callable[[], datetime]
    ) -> None:
        self._store = store
        self._item_id = item_id
        self._attempt = attempt
        self._clock = clock
        self._pending: list[PendingLine] = []
        self._event = asyncio.Event()
        self._closed = False
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    def add(self, level: EventLevel, message: str) -> None:
        self._pending.append(PendingLine(to_iso(self._clock()), level, message))
        self._event.set()

    async def close(self) -> None:
        """Write what is still pending and stop the task."""
        self._closed = True
        self._event.set()
        task, self._task = self._task, None
        if task is not None:
            await asyncio.wait({task})

    async def _loop(self) -> None:
        while True:
            await self._event.wait()
            self._event.clear()
            await self._flush()
            if self._closed and not self._pending:
                return

    async def _flush(self) -> None:
        batch, self._pending = self._pending, []
        if not batch:
            return
        try:
            await self._store.append(self._item_id, self._attempt, batch)
        except Exception as error:  # never stop the search for a log
            log.error("item %d: log lines lost: %s", self._item_id, type(error).__name__)
