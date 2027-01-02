"""Queue state of the RSS items (ADR 0012): every transition is ONE short transaction.

The `rss_items` table is the persistent queue. A transition is a conditional write (the
current status is part of the `WHERE`), so two concurrent callers (a double trigger, a cancel
racing the worker) can never both win: the loser sees `rowcount == 0` or the new status.
Nothing here logs or stores a secret; error messages are the fixed texts of `ERROR_MESSAGES`.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from app.db import Database
from app.download_models import DUPLICATE_DELETIONS, FINAL_PHASES, DownloadProgress
from app.download_snapshot import encode_snapshot
from app.rss_items import RssItem, item_from_row
from app.settings_models import ClientKind
from app.timefmt import to_iso

TRIGGERABLE = ("indexed", "error", "cancelled")
"""Statuses from which a trigger or a retry queues the item."""
RETRYABLE = ("error", "cancelled")
REMOVABLE = ("sent_to_client", "error", "cancelled")
IN_PROGRESS = ("queued", "searching", "sending")
MAX_QUEUE_ITEMS = 200
DOWNLOAD_FOLLOW_DAYS = 7
"""A download sent longer ago than this is no longer followed (ADR 0014)."""
_FINAL_MARKS = ", ".join("?" * len(FINAL_PHASES))
_SETTLED_SQL = (
    "(download_gone_at IS NOT NULL OR COALESCE(download_phase, '') IN (" + _FINAL_MARKS + "))"
)
"""A sent download is settled once its phase is final or its client forgot it (bound:
FINAL_PHASES)."""

ERROR_MESSAGES = {
    "item_incomplete": "The item has no file name or no group: it cannot be searched.",
    "no_post_date": "The item has no publication date: the search needs one.",
    "item_invalid": "The item data is not valid for a search.",
    "post_date_in_future": "The publication date of the item is in the future.",
    "nzb_not_found": "No NZB was found on Usenet for this item.",
    "search_failed": "The Usenet search failed.",
    "search_timeout": "The Usenet search timed out.",
    "client_failed": "The download client did not accept the NZB.",
    "client_not_configured": "The download client is not configured.",
    "usenet_not_configured": "The Usenet provider is not configured.",
    "interrupted": "The search was interrupted.",
    "internal_error": "Internal error while processing the item.",
}
"""Fixed, safe texts by error code (never built from item data or exception text)."""

_REQUEUE_SQL = (
    "UPDATE rss_items SET status = 'queued', attempts = attempts + 1, triggered_at = ?,"
    " updated_at = ?, started_at = NULL, sending_at = NULL, finished_at = NULL, error_code = NULL,"
    " error_message = NULL, download_client = NULL, download_id = NULL, run_id = NULL,"
    " hidden_at = NULL,"
    " download_phase = NULL, download_snapshot = NULL, download_checked_at = NULL,"
    " download_gone_at = NULL, download_final_status = NULL"
    " WHERE id = ? AND status IN "
)
"""Fixed text, followed by a literal list of statuses (values are bound)."""
_DUPLICATE_MARKS = ", ".join("?" * len(DUPLICATE_DELETIONS))
_REDOWNLOAD_SQL = (
    _REQUEUE_SQL.replace("SET status = 'queued',", "SET status = 'queued', force_duplicate = 1,")
    + "('sent_to_client') AND download_client = 'nzbget' AND download_final_status IN ("
    + _DUPLICATE_MARKS
    + ")"
)
"""Requeue a sent entry deleted by NZBGet's duplicate check (bound: DUPLICATE_DELETIONS); SABnzbd
has no way to bypass its duplicate detection (ADR 0021)."""
_CLEAR_SQL = (
    "UPDATE rss_items SET hidden_at = ?, updated_at = ? WHERE hidden_at IS NULL"  # noqa: S608
    " AND (status IN ('error', 'cancelled')"
    " OR (status = 'sent_to_client' AND " + _SETTLED_SQL + "))"
)
_FOLLOWED_SQL = (
    "SELECT id, download_client, download_id FROM rss_items WHERE status = 'sent_to_client'"  # noqa: S608
    " AND download_id IS NOT NULL AND finished_at >= ?"
    " AND NOT " + _SETTLED_SQL + " ORDER BY id"
)
_ITEM_COLUMNS = ", ".join(f"i.{name}" for name in RssItem.__dataclass_fields__)
"""Every column of an entry except the heavy ones (`raw_xml`, `download_snapshot`)."""
_ENTRY_SQL = (
    f"SELECT {_ITEM_COLUMNS}, f.name AS feed_name,"  # noqa: S608 - columns of a dataclass
    " COALESCE(i.category_target, f.category_target, 'none') AS feed_target,"
    " COALESCE(i.client_category, f.client_category) AS feed_client_category,"
    " (SELECT COUNT(*) FROM queue_logs l WHERE l.item_id = i.id) AS log_lines"
    " FROM rss_items i LEFT JOIN rss_feeds f ON f.id = i.feed_id"
    " WHERE i.status != 'indexed' AND i.hidden_at IS NULL"
)
"""A visible entry of either source: RSS items take their target and client category from their
feed, manual entries from their own columns."""

Transition = Literal["ok", "not_found", "refused"]


@dataclass(frozen=True)
class QueueEntry:
    """A visible queue entry with the settings of its feed (manual entries: their own)."""

    item: RssItem
    feed_name: str | None
    category_target: str
    feed_client_category: str | None
    log_lines: int = 0


@dataclass(frozen=True)
class TriggerResult:
    """`item` is None for an unknown id; `queued` is True only for the call that queued it."""

    item: RssItem | None
    queued: bool = False
    incomplete: bool = False


@dataclass(frozen=True)
class CancelResult:
    outcome: Transition
    previous_status: str | None = None
    run_id: str | None = None


def _entry(row: sqlite3.Row) -> QueueEntry:
    return QueueEntry(
        item_from_row(row),
        row["feed_name"],
        row["feed_target"],
        row["feed_client_category"],
        row["log_lines"],
    )


class QueueStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    # --- reads ------------------------------------------------------------------------------

    async def list_visible(self, limit: int = MAX_QUEUE_ITEMS) -> list[QueueEntry]:
        """Non-hidden, non-`indexed` items, most recently triggered first."""

        def work(conn: sqlite3.Connection) -> list[QueueEntry]:
            rows = conn.execute(
                f"{_ENTRY_SQL} ORDER BY COALESCE(i.triggered_at, i.updated_at) DESC, i.id DESC"
                " LIMIT ?",
                (limit,),
            )
            return [_entry(r) for r in rows]

        return await self._db.run(work)

    async def get_visible(self, item_id: int) -> QueueEntry | None:
        def work(conn: sqlite3.Connection) -> QueueEntry | None:
            row = conn.execute(f"{_ENTRY_SQL} AND i.id = ?", (item_id,)).fetchone()
            return _entry(row) if row else None

        return await self._db.run(work)

    async def status_of(self, item_id: int) -> str | None:
        def work(conn: sqlite3.Connection) -> str | None:
            row = conn.execute("SELECT status FROM rss_items WHERE id = ?", (item_id,)).fetchone()
            return str(row["status"]) if row else None

        return await self._db.run(work)

    async def get_item(self, item_id: int) -> RssItem | None:
        def work(conn: sqlite3.Connection) -> RssItem | None:
            row = conn.execute("SELECT * FROM rss_items WHERE id = ?", (item_id,)).fetchone()
            return item_from_row(row) if row else None

        return await self._db.run(work)

    # --- user and Prowlarr actions -----------------------------------------------------------

    async def trigger(self, item_id: int, now: datetime) -> TriggerResult:
        """Queue an item grabbed through the Newznab download link.

        `indexed`, `error` and `cancelled` items become `queued` (attempts + 1) in one
        conditional UPDATE; `queued`, `searching`, `sending` and `sent_to_client` items are
        left as they are. An item without a file name or a group cannot be searched: it is
        marked `item_incomplete` instead.
        """
        stamp = to_iso(now)

        def work(conn: sqlite3.Connection) -> TriggerResult:
            row = conn.execute(
                "SELECT * FROM rss_items WHERE id = ? AND source = 'rss'", (item_id,)
            ).fetchone()  # a manual entry is never reachable through Newznab
            if row is None:
                return TriggerResult(None)
            item = item_from_row(row)
            if item.status not in TRIGGERABLE:
                return TriggerResult(item)
            if not item.filename or not item.groups:
                conn.execute(
                    "UPDATE rss_items SET status = 'error', error_code = 'item_incomplete',"
                    " error_message = ?, finished_at = ?, triggered_at = ?, hidden_at = NULL,"
                    " updated_at = ? WHERE id = ? AND status IN ('indexed', 'error', 'cancelled')",
                    (ERROR_MESSAGES["item_incomplete"], stamp, stamp, stamp, item_id),
                )
                return TriggerResult(self._read(conn, item_id), incomplete=True)
            changed = conn.execute(
                _REQUEUE_SQL + "('indexed', 'error', 'cancelled')",
                (stamp, stamp, item_id),
            ).rowcount
            return TriggerResult(self._read(conn, item_id), queued=changed > 0)

        return await self._db.run(work)

    @staticmethod
    def _read(conn: sqlite3.Connection, item_id: int) -> RssItem:
        row = conn.execute("SELECT * FROM rss_items WHERE id = ?", (item_id,)).fetchone()
        return item_from_row(row)

    async def retry(self, item_id: int, now: datetime) -> Transition:
        """`error` or `cancelled` -> `queued`; any other visible status is refused."""
        stamp = to_iso(now)

        def work(conn: sqlite3.Connection) -> Transition:
            if conn.execute(f"{_ENTRY_SQL} AND i.id = ?", (item_id,)).fetchone() is None:
                return "not_found"
            changed = conn.execute(
                _REQUEUE_SQL + "('error', 'cancelled')",
                (stamp, stamp, item_id),
            ).rowcount
            return "ok" if changed else "refused"

        return await self._db.run(work)

    async def force_redownload(self, item_id: int, now: datetime) -> Transition:
        """Sent entry whose NZB NZBGet's duplicate check deleted -> `queued`, forced (ADR 0019).

        Only `sent_to_client` to NZBGet with a final status in `DUPLICATE_DELETIONS`: the entry is
        processed again like a retry (attempts + 1, download state cleared, priority kept), and
        its next send disables NZBGet's duplicate check. Any other visible entry is refused.
        """
        stamp = to_iso(now)

        def work(conn: sqlite3.Connection) -> Transition:
            if conn.execute(f"{_ENTRY_SQL} AND i.id = ?", (item_id,)).fetchone() is None:
                return "not_found"
            changed = conn.execute(
                _REDOWNLOAD_SQL, (stamp, stamp, item_id, *DUPLICATE_DELETIONS)
            ).rowcount
            return "ok" if changed else "refused"

        return await self._db.run(work)

    async def cancel(self, item_id: int, now: datetime) -> CancelResult:
        """`queued`, `searching` or `sending` -> `cancelled`; any other status is refused (a
        sent entry is stopped with `cancel_download`, ADR 0020).

        Returns the previous status and run id so the caller can stop the run of a
        `searching` item (the status is written first: the worker then sees it is cancelled).
        A `sending` entry is left to the worker: if the client accepts the NZB anyway, the worker
        cannot record it as sent and deletes it from the client.
        """
        stamp = to_iso(now)

        def work(conn: sqlite3.Connection) -> CancelResult:
            row = conn.execute(f"{_ENTRY_SQL} AND i.id = ?", (item_id,)).fetchone()
            if row is None:
                return CancelResult("not_found")
            item = item_from_row(row)
            if item.status not in IN_PROGRESS:
                return CancelResult("refused", item.status)
            changed = conn.execute(
                "UPDATE rss_items SET status = 'cancelled', finished_at = ?, updated_at = ?"
                " WHERE id = ? AND status IN ('queued', 'searching', 'sending')",
                (stamp, stamp, item_id),
            ).rowcount
            if not changed:
                return CancelResult("refused", item.status)
            return CancelResult("ok", item.status, item.run_id)

        return await self._db.run(work)

    async def cancel_download(self, item_id: int, download_id: str, now: datetime) -> bool:
        """`sent_to_client` -> `cancelled` once its download was stopped in its client (ADR 0020).

        Only for the same client id (a retry may have sent another one meanwhile); the client id
        and the stored download state are kept, so the details still show where it stopped.
        """
        return await self._update(
            item_id,
            ("sent_to_client",),
            "status = 'cancelled', finished_at = ?",
            (to_iso(now),),
            now,
            extra_where=" AND download_id = ?",
            extra_values=(download_id,),
        )

    async def hide(self, item_id: int, now: datetime) -> Transition:
        """Remove a finished item from the queue view (kept until the retention purge)."""
        stamp = to_iso(now)

        def work(conn: sqlite3.Connection) -> Transition:
            if conn.execute(f"{_ENTRY_SQL} AND i.id = ?", (item_id,)).fetchone() is None:
                return "not_found"
            changed = conn.execute(
                "UPDATE rss_items SET hidden_at = ?, updated_at = ? WHERE id = ?"
                " AND status IN ('sent_to_client', 'error', 'cancelled')",
                (stamp, stamp, item_id),
            ).rowcount
            return "ok" if changed else "refused"

        return await self._db.run(work)

    async def clear_finished(self, now: datetime) -> int:
        """Hide every finished entry (ADR 0014): `error`, `cancelled`, or `sent_to_client` with a
        settled download. Queued, searching, sending and still downloading entries stay.
        Returns the number of entries hidden.
        """
        stamp = to_iso(now)

        def work(conn: sqlite3.Connection) -> int:
            return conn.execute(
                _CLEAR_SQL,
                (stamp, stamp, *FINAL_PHASES),
            ).rowcount

        return await self._db.run(work)

    # --- download tracking (ADR 0014) --------------------------------------------------------

    async def followed_downloads(self, now: datetime) -> list[tuple[int, str | None, str]]:
        """`(item id, client, client id)` of the sent entries not settled and sent less than 7
        days ago."""
        cutoff = to_iso(now - timedelta(days=DOWNLOAD_FOLLOW_DAYS))

        def work(conn: sqlite3.Connection) -> list[tuple[int, str | None, str]]:
            rows = conn.execute(
                _FOLLOWED_SQL,
                (cutoff, *FINAL_PHASES),
            )
            return [(r["id"], r["download_client"], r["download_id"]) for r in rows]

        return await self._db.run(work)

    async def store_download(
        self, item_id: int, download_id: str, progress: DownloadProgress, now: datetime
    ) -> bool:
        """Keep the last progress read from the client; False if the entry lost that id."""
        stamp = to_iso(now)
        values = (progress.phase, encode_snapshot(progress), progress.final_status, stamp)

        def work(conn: sqlite3.Connection) -> bool:
            return (
                conn.execute(
                    "UPDATE rss_items SET download_phase = ?, download_snapshot = ?,"
                    " download_final_status = ?, download_checked_at = ?,"
                    " download_gone_at = NULL WHERE id = ?"
                    " AND status = 'sent_to_client' AND download_id = ?",
                    (*values, item_id, download_id),
                ).rowcount
                > 0
            )

        return await self._db.run(work)

    async def mark_download_gone(self, item_id: int, download_id: str, now: datetime) -> bool:
        """The client no longer knows the NZB: settle the entry, the last snapshot is kept."""
        stamp = to_iso(now)

        def work(conn: sqlite3.Connection) -> bool:
            return (
                conn.execute(
                    "UPDATE rss_items SET download_gone_at = ?, download_checked_at = ?"
                    " WHERE id = ? AND status = 'sent_to_client' AND download_id = ?"
                    " AND download_gone_at IS NULL",
                    (stamp, stamp, item_id, download_id),
                ).rowcount
                > 0
            )

        return await self._db.run(work)

    async def download_snapshot(self, item_id: int) -> str | None:
        """The stored JSON of the last known progress, if any."""

        def work(conn: sqlite3.Connection) -> str | None:
            row = conn.execute(
                "SELECT download_snapshot FROM rss_items WHERE id = ?", (item_id,)
            ).fetchone()
            return str(row[0]) if row and row[0] is not None else None

        return await self._db.run(work)

    # --- worker transitions -----------------------------------------------------------------

    async def recover_interrupted(self, now: datetime) -> int:
        """At startup: `searching` and `sending` items go back to `queued` (see ADR 0012 5)."""
        stamp = to_iso(now)

        def work(conn: sqlite3.Connection) -> int:
            return conn.execute(
                "UPDATE rss_items SET status = 'queued', started_at = NULL, sending_at = NULL,"
                " error_code = NULL, error_message = NULL, run_id = NULL, updated_at = ?"
                " WHERE status IN ('searching', 'sending')",
                (stamp,),
            ).rowcount

        return await self._db.run(work)

    async def claim_next(self, now: datetime) -> RssItem | None:
        """The next `queued` item, moved to `searching`.

        Order (ADR 0013): priority entries first, then the oldest `triggered_at`, then the id.
        """
        stamp = to_iso(now)

        def work(conn: sqlite3.Connection) -> RssItem | None:
            row = conn.execute(
                "SELECT id FROM rss_items WHERE status = 'queued'"
                " ORDER BY priority DESC, triggered_at, id LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE rss_items SET status = 'searching', started_at = ?, updated_at = ?,"
                " run_id = NULL WHERE id = ? AND status = 'queued'",
                (stamp, stamp, row["id"]),
            )
            return self._read(conn, row["id"])

        return await self._db.run(work)

    async def set_run(self, item_id: int, run_id: str, now: datetime) -> bool:
        """Record the run of a `searching` item; False if it was cancelled meanwhile."""
        return await self._update(item_id, ("searching",), "run_id = ?", (run_id,), now)

    async def mark_sending(self, item_id: int, now: datetime) -> bool:
        """`searching` -> `sending`, stamped `sending_at`; False if it was cancelled meanwhile."""
        return await self._update(
            item_id, ("searching",), "status = 'sending', sending_at = ?", (to_iso(now),), now
        )

    async def mark_sent(
        self, item_id: int, client: ClientKind, download_id: str, now: datetime
    ) -> bool:
        """`sending` -> `sent_to_client`, only once the client returned its id, recorded with the
        client (ADR 0021; a forced re-download is then done: the next send checks duplicates
        again)."""
        return await self._update(
            item_id,
            ("sending",),
            "status = 'sent_to_client', download_client = ?, download_id = ?, finished_at = ?,"
            " error_code = NULL, error_message = NULL, force_duplicate = 0",
            (client, download_id, to_iso(now)),
            now,
        )

    async def mark_error(self, item_id: int, code: str, now: datetime) -> bool:
        """`searching` or `sending` -> `error` with a safe code and its fixed message."""
        message = ERROR_MESSAGES.get(code, ERROR_MESSAGES["internal_error"])
        return await self._update(
            item_id,
            ("searching", "sending"),
            "status = 'error', error_code = ?, error_message = ?, finished_at = ?",
            (code, message, to_iso(now)),
            now,
        )

    async def _update(
        self,
        item_id: int,
        from_statuses: tuple[str, ...],
        assignments: str,
        values: tuple[object, ...],
        now: datetime,
        *,
        extra_where: str = "",
        extra_values: tuple[object, ...] = (),
    ) -> bool:
        """Conditional UPDATE; `assignments` and `extra_where` are literals of this module
        (values are bound)."""
        marks = ", ".join("?" * len(from_statuses))
        sql = (
            f"UPDATE rss_items SET {assignments}, updated_at = ?"  # noqa: S608
            f" WHERE id = ? AND status IN ({marks}){extra_where}"
        )
        params = (*values, to_iso(now), item_id, *from_statuses, *extra_values)

        def work(conn: sqlite3.Connection) -> bool:
            return conn.execute(sql, params).rowcount > 0

        return await self._db.run(work)
