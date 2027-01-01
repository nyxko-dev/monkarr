"""Refresh of the feeds: fetch, parse, upsert, with one fetch at a time per feed.

Callers that arrive while a refresh of the same feed is running share its result (one task
per feed); a feed checked less than `max_age` seconds ago is not fetched again. A failed
refresh keeps the cached items and records the error in `last_status` (and counts as a check,
so a broken site is not hammered). Logs hold ids, counts and codes only.
"""

import asyncio
import logging
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

from app.parse_settings import ExclusionSettings
from app.rss_feeds import FeedService
from app.rss_fetch import Fetch
from app.rss_items import ItemStore
from app.rss_load import load_feed
from app.rss_mapping import Mapping
from app.rss_models import FeedStatus, StoredFeed
from app.timefmt import from_iso

MAX_PARALLEL_FEEDS = 4
log = logging.getLogger("monkarr.rss")


@dataclass(frozen=True)
class RefreshResult:
    feed_id: int
    refreshed: bool
    """False when the cache was still fresh and nothing was fetched."""
    ok: bool
    item_count: int = 0
    new_items: int = 0
    error_code: str | None = None


class FeedRefresher:
    def __init__(
        self,
        feeds: FeedService,
        items: ItemStore,
        fetch: Fetch,
        now: Callable[[], datetime],
        exclusions: Callable[[], ExclusionSettings] | None = None,
    ) -> None:
        self._feeds = feeds
        self._items = items
        self._fetch = fetch
        self._now = now
        self._inflight: dict[int, asyncio.Task[RefreshResult]] = {}
        self._checked: dict[int, datetime] = {}
        self._checked_mapping: dict[int, Mapping] = {}
        self._exclusions = exclusions
        self._checked_exclusions: dict[int, ExclusionSettings | None] = {}

    def forget(self, feed_id: int) -> None:
        """Drop what is remembered of a deleted feed (its last check, mapping and exclusions)."""
        self._checked.pop(feed_id, None)
        self._checked_mapping.pop(feed_id, None)
        self._checked_exclusions.pop(feed_id, None)

    def _current_exclusions(self) -> ExclusionSettings | None:
        return self._exclusions() if self._exclusions is not None else None

    def _last_check(self, feed: StoredFeed) -> datetime | None:
        known = self._checked.get(feed.id)
        if known is not None:
            if self._checked_mapping.get(feed.id) != feed.mapping:
                return None  # the mapping changed since: read the feed again, cache or not
            if self._checked_exclusions.get(feed.id) != self._current_exclusions():
                return None  # same for the exclusions (ADR 0016)
            return known
        return from_iso(feed.last_checked_at) if feed.last_checked_at else None

    async def refresh_feed(self, feed: StoredFeed, max_age: float = 0.0) -> RefreshResult:
        """Refresh one feed unless it was checked less than `max_age` seconds ago."""
        task = self._inflight.get(feed.id)
        if task is None:  # no await between this check and the registration below
            last = self._last_check(feed)
            if max_age > 0 and last is not None and (self._now() - last).total_seconds() < max_age:
                return RefreshResult(feed.id, False, ok=True)
            task = asyncio.create_task(self._refresh(feed))
            self._inflight[feed.id] = task
            task.add_done_callback(lambda _t, fid=feed.id: self._inflight.pop(fid, None))  # type: ignore[misc]
        return await asyncio.shield(task)

    async def refresh_feeds(
        self, feeds: Sequence[StoredFeed], max_age: float
    ) -> list[RefreshResult]:
        """Refresh the ENABLED feeds of `feeds` (at most a few in parallel)."""
        gate = asyncio.Semaphore(MAX_PARALLEL_FEEDS)

        async def one(feed: StoredFeed) -> RefreshResult:
            async with gate:
                return await self.refresh_feed(feed, max_age)

        return list(await asyncio.gather(*(one(f) for f in feeds if f.enabled)))

    async def _refresh(self, feed: StoredFeed) -> RefreshResult:
        started = self._now()
        exclusions = self._current_exclusions()
        try:
            load = await load_feed(
                self._fetch, self._feeds.source_of(feed), feed.mapping, exclusions
            )
            if load.ok and load.parsed is not None:
                try:
                    new = await self._items.upsert(feed.id, load.parsed.items, started)
                except sqlite3.IntegrityError:  # the feed was deleted while it was fetched
                    return RefreshResult(feed.id, True, False, error_code="feed_deleted")
                await self._items.purge_stale(started)
                count = len(load.parsed.items)
                status = FeedStatus(ok=True, http_status=load.http_status, item_count=count)
                result = RefreshResult(feed.id, True, True, count, new)
                log.info("feed %s refreshed: %d items, %d new", feed.id, count, new)
            else:
                status = FeedStatus(
                    ok=False,
                    http_status=load.http_status,
                    error_code=load.error_code,
                    message=load.message,
                )
                result = RefreshResult(feed.id, True, False, error_code=load.error_code)
                log.warning("feed %s refresh failed: %s", feed.id, load.error_code)
            await self._feeds.record_status(feed.id, status, started)
            return result
        finally:
            self._checked[feed.id] = started
            self._checked_mapping[feed.id] = feed.mapping
            self._checked_exclusions[feed.id] = exclusions
