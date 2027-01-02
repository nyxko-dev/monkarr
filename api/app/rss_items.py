"""Items of the feeds: upsert, lookup, search, retention.

The `rss_items` table is also the download queue (part of the indexer, ADR 0012): statuses
`queued`, `searching`, `sending` are never purged. Passwords are stored encrypted
(`password_enc`); `raw_xml` never contains them.
"""

import json
import secrets
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.db import Database
from app.nzb_upload import pack_nzb, unpack_nzb
from app.rss_parser import ParsedItem
from app.secret_box import SecretBox
from app.timefmt import to_iso

RETENTION_DAYS = 30


def _feed_cutoffs(conn: sqlite3.Connection, now: datetime) -> list[tuple[int, str]]:
    """(feed id, oldest date kept) of every feed that does not keep its entries for ever."""
    rows = conn.execute("SELECT id, retention_days FROM rss_feeds WHERE retention_days > 0")
    return [(row[0], to_iso(now - timedelta(days=row[1]))) for row in rows]


_SEARCH_SQL = (
    "SELECT i.*, f.newznab_category AS feed_category FROM rss_items i"
    " JOIN rss_feeds f ON f.id = i.feed_id WHERE i.source = 'rss' AND {where}"
    " ORDER BY (i.pub_date IS NULL), i.pub_date DESC, i.id DESC LIMIT ? OFFSET ?"
)
"""Fixed text: `{where}` is only ever replaced by clauses built from literals (values are bound)."""
ItemStatus = str
"""`indexed`, `queued`, `searching`, `sending`, `sent_to_client`, `error`, `cancelled`."""


@dataclass(frozen=True)
class RssItem:
    """One stored item (the encrypted password stays encrypted: see `ItemStore.reveal_password`)."""

    id: int
    feed_id: int | None
    guid: str | None
    dedup_key: str
    title: str
    release_name: str
    filename: str | None
    groups: list[str]
    password_enc: str | None = field(repr=False)
    language: str | None
    subtitles: str | None
    category_label: str | None
    pub_date: str | None
    link: str | None
    status: str
    attempts: int
    triggered_at: str | None
    started_at: str | None
    finished_at: str | None
    error_code: str | None
    error_message: str | None
    download_id: str | None
    """The client's id of the sent NZB (NZBGet's NZBID as text, SABnzbd's `nzo_id`)."""
    run_id: str | None
    hidden_at: str | None
    created_at: str
    updated_at: str
    last_seen_at: str
    sending_at: str | None = None
    """When the item moved to `sending` (NZB found or provided, send to the client starting)."""
    download_client: str | None = None
    """`nzbget` or `sabnzbd`: the client that accepted the NZB (ADR 0021); None until sent."""
    source: str = "rss"
    """`rss` (a feed item) or `manual` (a search launched from the search page, ADR 0013)."""
    priority: int = 0
    post_date: str | None = None
    """Manual entries: the post day, `DD.MM.YYYY`."""
    post_timestamp: int | None = None
    category_target: str | None = None
    """Manual entries: the chosen destination (RSS items use their feed's)."""
    client_category: str | None = None
    """Manual entries: a client category forced at launch (else resolved from the Settings)."""
    download_phase: str | None = None
    """Last known phase of the download in its client (ADR 0014); the snapshot is read apart."""
    download_checked_at: str | None = None
    download_gone_at: str | None = None
    """Set when the client no longer knew the NZB: the download is settled."""
    download_final_status: str | None = None
    """The client's final status of the download (NZBGet `SUCCESS/ALL`, `DELETED/COPY`...,
    SABnzbd `Completed`, `Failed`), once final."""
    force_duplicate: int = 0
    """1 once a forced re-download was asked: the next send disables NZBGet's duplicate check
    (ADR 0019); cleared when the entry is sent."""
    size: int | None = None
    """File size in bytes read from the feed (R14.24); None when unknown."""
    poster: str | None = None
    """Author of the post, from the feed mapping or typed by hand: a tie-breaker of the search
    (R1.7); None when unknown."""
    nzb_sha256: str | None = None
    """NZB file entries (ADR 0018): SHA-256 of the provided NZB; the NZB itself (`nzb_enc`) is
    read apart (`ItemStore.reveal_nzb`), never with the list."""


@dataclass(frozen=True, repr=False)
class ManualEntry:
    """A validated manual search to store in the queue. Holds the password: never log it."""

    subject: str
    release: str
    groups: tuple[str, ...]
    password: str | None
    post_date: str
    post_timestamp: int | None
    category_target: str
    category_label: str | None
    client_category: str | None
    priority: bool
    poster: str | None = None

    def __repr__(self) -> str:
        return "ManualEntry(...)"


@dataclass(frozen=True, repr=False)
class NzbEntry:
    """A validated NZB file to store in the queue (ADR 0018). Holds the password and the NZB."""

    release: str
    filename: str | None
    groups: tuple[str, ...]
    posted_at: str | None
    password: str | None
    category_target: str
    category_label: str | None
    client_category: str | None
    priority: bool
    nzb: bytes
    sha256: str

    def __repr__(self) -> str:
        return "NzbEntry(...)"


@dataclass(frozen=True)
class DuplicateNzb:
    """An entry still stored that holds the same NZB (same SHA-256)."""

    item_id: int
    status: str
    triggered_at: str | None
    visible: bool


def item_from_row(row: sqlite3.Row) -> RssItem:
    keys = row.keys()
    return RssItem(
        **{
            name: (json.loads(row[name]) if name == "groups" else row[name])
            for name in RssItem.__dataclass_fields__
            if name in keys
        }
    )


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class ItemStore:
    def __init__(self, db: Database, box: SecretBox) -> None:
        self._db = db
        self._box = box

    def reveal_password(self, item: RssItem) -> str | None:
        """The reference password in clear (only for the search of this item; never logged)."""
        return self._box.open(item.password_enc) if item.password_enc else None

    async def upsert(self, feed_id: int, items: Sequence[ParsedItem], now: datetime) -> int:
        """Insert new items and refresh known ones (status and queue columns are kept).

        Returns the number of NEW items.
        """
        stamp = to_iso(now)

        def work(conn: sqlite3.Connection) -> int:
            known = {
                r["dedup_key"]
                for r in conn.execute(
                    "SELECT dedup_key FROM rss_items WHERE feed_id = ?", (feed_id,)
                )
            }
            for item in items:
                conn.execute(
                    "INSERT INTO rss_items (feed_id, guid, dedup_key, title, release_name,"
                    " filename,"
                    " groups, password_enc, language, subtitles, category_label, pub_date, link,"
                    " raw_xml, size, poster, created_at, updated_at, last_seen_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT(feed_id, dedup_key) DO UPDATE SET guid = excluded.guid,"
                    " title = excluded.title, release_name = excluded.release_name,"
                    " filename = excluded.filename, groups = excluded.groups,"
                    " password_enc = excluded.password_enc, language = excluded.language,"
                    " subtitles = excluded.subtitles, category_label = excluded.category_label,"
                    " pub_date = excluded.pub_date, link = excluded.link,"
                    " raw_xml = excluded.raw_xml, size = excluded.size, poster = excluded.poster,"
                    " updated_at = excluded.updated_at,"
                    " last_seen_at = excluded.last_seen_at",
                    (
                        feed_id, item.guid, item.dedup_key, item.title, item.release_name,
                        item.filename, json.dumps(list(item.groups)),
                        self._box.seal(item.password) if item.password else None,
                        item.language, item.subtitles, item.category_label, item.pub_date,
                        item.link, item.raw_xml, item.size, item.poster, stamp, stamp, stamp,
                    ),
                )  # fmt: skip
            return sum(1 for i in items if i.dedup_key not in known)

        return await self._db.run(work)

    async def add_manual(self, entry: ManualEntry, now: datetime) -> int:
        """Store a manual search as a `queued` entry (attempt 1) and return its id.

        The password is sealed with the secret key like an RSS item password; the entry has no
        feed and a random dedup key. `pub_date` shows the post time when one was given.
        """
        stamp = to_iso(now)
        sealed = self._box.seal(entry.password) if entry.password else None
        published = (
            to_iso(datetime.fromtimestamp(entry.post_timestamp, UTC))
            if entry.post_timestamp is not None
            else None
        )

        def work(conn: sqlite3.Connection) -> int:
            cursor = conn.execute(
                "INSERT INTO rss_items (feed_id, source, priority, dedup_key, title, release_name,"
                " filename, groups, password_enc, category_label, pub_date, post_date,"
                " post_timestamp, category_target, client_category, poster, status, attempts,"
                " triggered_at, created_at, updated_at, last_seen_at)"
                " VALUES (NULL, 'manual', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', 1,"
                " ?, ?, ?, ?)",
                (
                    int(entry.priority), f"manual-{secrets.token_hex(12)}", entry.release,
                    entry.release, entry.subject, json.dumps(list(entry.groups)), sealed,
                    entry.category_label, published, entry.post_date, entry.post_timestamp,
                    entry.category_target, entry.client_category, entry.poster, stamp, stamp, stamp,
                    stamp,
                ),
            )  # fmt: skip
            assert cursor.lastrowid is not None  # noqa: S101 - an INSERT always has a row id
            return cursor.lastrowid

        return await self._db.run(work)

    async def add_nzb(self, entry: NzbEntry, now: datetime) -> int:
        """Store an NZB file as a `queued` manual entry (attempt 1) and return its id.

        The NZB is compressed then sealed with the secret key, like the password; the entry has
        no feed, no post day to search and a random dedup key. `filename` keeps the provided
        file name (display only) and `pub_date` the date of the oldest post of the NZB.
        """
        stamp = to_iso(now)
        sealed = self._box.seal(entry.password) if entry.password else None
        nzb_enc = self._box.seal_bytes(pack_nzb(entry.nzb))

        def work(conn: sqlite3.Connection) -> int:
            cursor = conn.execute(
                "INSERT INTO rss_items (feed_id, source, priority, dedup_key, title, release_name,"
                " filename, groups, password_enc, category_label, pub_date, category_target,"
                " client_category, nzb_enc, nzb_sha256, status, attempts, triggered_at,"
                " created_at, updated_at, last_seen_at)"
                " VALUES (NULL, 'manual', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', 1,"
                " ?, ?, ?, ?)",
                (
                    int(entry.priority), f"nzb-{secrets.token_hex(12)}", entry.release,
                    entry.release, entry.filename, json.dumps(list(entry.groups)), sealed,
                    entry.category_label, entry.posted_at, entry.category_target,
                    entry.client_category, nzb_enc, entry.sha256, stamp, stamp, stamp, stamp,
                ),
            )  # fmt: skip
            assert cursor.lastrowid is not None  # noqa: S101 - an INSERT always has a row id
            return cursor.lastrowid

        return await self._db.run(work)

    async def reveal_nzb(self, item_id: int) -> bytes | None:
        """The NZB of an NZB file entry, decrypted and decompressed (None if it has none)."""

        def work(conn: sqlite3.Connection) -> str | None:
            row = conn.execute("SELECT nzb_enc FROM rss_items WHERE id = ?", (item_id,)).fetchone()
            return row["nzb_enc"] if row else None

        token = await self._db.run(work)
        if token is None:
            return None
        return unpack_nzb(self._box.open_bytes(token))

    async def find_nzb(self, sha256: str) -> DuplicateNzb | None:
        """The most recent stored entry holding this NZB, hidden or not (R22.7)."""

        def work(conn: sqlite3.Connection) -> DuplicateNzb | None:
            row = conn.execute(
                "SELECT id, status, triggered_at, hidden_at FROM rss_items WHERE nzb_sha256 = ?"
                " ORDER BY id DESC LIMIT 1",
                (sha256,),
            ).fetchone()
            if row is None:
                return None
            return DuplicateNzb(
                item_id=row["id"],
                status=row["status"],
                triggered_at=row["triggered_at"],
                visible=row["hidden_at"] is None,
            )

        return await self._db.run(work)

    async def get(self, item_id: int) -> RssItem | None:
        def work(conn: sqlite3.Connection) -> RssItem | None:
            row = conn.execute("SELECT * FROM rss_items WHERE id = ?", (item_id,)).fetchone()
            return item_from_row(row) if row else None

        return await self._db.run(work)

    async def search(
        self,
        *,
        categories: Sequence[int] | None = None,
        query: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[tuple[RssItem, int]]:
        """Items of ENABLED feeds, newest publication first, as (item, feed newznab category).

        `categories` filters on the feed's Newznab category (exact match; the caller expands
        parent categories); `query` is a case-insensitive substring of title or release.
        """
        clauses = ["f.enabled = 1"]
        params: list[object] = []
        if categories is not None:
            clauses.append(f"f.newznab_category IN ({','.join('?' * len(categories))})")
            params += list(categories)
        if query:
            like = f"%{_like_escape(query)}%"
            clauses.append("(i.title LIKE ? ESCAPE '\\' OR i.release_name LIKE ? ESCAPE '\\')")
            params += [like, like]

        def work(conn: sqlite3.Connection) -> list[tuple[RssItem, int]]:
            sql = _SEARCH_SQL.replace("{where}", " AND ".join(clauses))
            rows = conn.execute(sql, (*params, limit, offset))
            return [(item_from_row(r), r["feed_category"]) for r in rows]

        return await self._db.run(work)

    async def purge_finished(self, now: datetime, days: int = RETENTION_DAYS) -> int:
        """Delete the finished entries (sent, error, cancelled; hidden or not).

        A manual or NZB file entry (no feed) goes `days` days after it finished (Settings >
        Queue); an RSS entry goes after the `retention_days` of its feed, never when that is 0.
        A purged item still present in its feed comes back as `indexed` at the next refresh.
        """
        cutoff = to_iso(now - timedelta(days=days))

        def work(conn: sqlite3.Connection) -> int:
            removed = conn.execute(
                "DELETE FROM rss_items WHERE status IN ('sent_to_client', 'error', 'cancelled')"
                " AND feed_id IS NULL AND COALESCE(finished_at, updated_at) < ?",
                (cutoff,),
            ).rowcount
            for feed_id, feed_cutoff in _feed_cutoffs(conn, now):
                removed += conn.execute(
                    "DELETE FROM rss_items WHERE status IN ('sent_to_client', 'error', 'cancelled')"
                    " AND feed_id = ? AND COALESCE(finished_at, updated_at) < ?",
                    (feed_id, feed_cutoff),
                ).rowcount
            return removed

        return await self._db.run(work)

    async def purge_stale(self, now: datetime) -> int:
        """Delete `indexed` items not seen in their feed for its `retention_days` (never when
        that is 0); the queue and history are kept."""

        def work(conn: sqlite3.Connection) -> int:
            return sum(
                conn.execute(
                    "DELETE FROM rss_items WHERE status = 'indexed' AND feed_id = ?"
                    " AND last_seen_at < ?",
                    (feed_id, feed_cutoff),
                ).rowcount
                for feed_id, feed_cutoff in _feed_cutoffs(conn, now)
            )

        return await self._db.run(work)
