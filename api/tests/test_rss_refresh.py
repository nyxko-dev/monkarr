"""Refresh of feeds and storage of items: dedup, status kept, concurrency, failure, retention."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app.config_store import ConfigStore
from app.rss_feeds import FeedService
from app.rss_fetch import FeedSource, FetchResult
from app.rss_items import ItemStore
from app.rss_models import FeedWrite
from app.rss_refresh import FeedRefresher
from app.settings_models import ByparrSettings
from tests.db_support import disk_bytes, raw_execute, raw_query
from tests.rss_support import FICTIONAL_PASSWORD, feed_with, item, sample_feed

T0 = datetime(2026, 1, 10, 12, 0, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.moment = T0

    def __call__(self) -> datetime:
        return self.moment

    def advance(self, seconds: float) -> None:
        self.moment += timedelta(seconds=seconds)


class FakeFetch:
    def __init__(self) -> None:
        self.calls = 0
        self.sources: list[FeedSource] = []
        self.body: bytes | None = sample_feed()
        self.error: str | None = None
        self.gate: asyncio.Event | None = None

    async def __call__(self, source: FeedSource) -> FetchResult:
        self.calls += 1
        self.sources.append(source)
        if self.gate is not None:
            await self.gate.wait()
        if self.error is not None or self.body is None:
            return FetchResult(False, None, 503, self.error or "http_status", "fixe")
        return FetchResult(True, self.body, 200)


class Env:
    def __init__(self, tmp_path: Path) -> None:
        self.data = tmp_path / "data"
        self.store = ConfigStore(self.data, Fernet.generate_key().decode())
        self.db = self.store.database
        self.clock = Clock()
        self.fetch = FakeFetch()
        self.feeds = FeedService(self.db, self.store.box, self.fetch, self.clock)
        self.items = ItemStore(self.db, self.store.box)
        self.refresher = FeedRefresher(self.feeds, self.items, self.fetch, self.clock)

    async def feed(self, name: str = "Flux", **fields: object):  # type: ignore[no-untyped-def]
        return await self.feeds.create(
            FeedWrite(name=name, url="https://forum.example.invalid/rss", **fields)
        )


@pytest.fixture
async def env(tmp_path: Path) -> AsyncIterator[Env]:
    e = Env(tmp_path)
    yield e
    e.store.close()


def _statuses(env: Env) -> list[str]:
    return [r["status"] for r in raw_query(env.data, "SELECT status FROM rss_items ORDER BY id")]


async def test_a_refresh_stores_the_items_and_the_status(env: Env) -> None:
    feed = await env.feed()
    result = await env.refresher.refresh_feed(feed)
    assert (result.ok, result.refreshed, result.item_count, result.new_items) == (True, True, 2, 2)
    stored = await env.feeds.get(feed.id)
    assert stored.last_checked_at == "2026-01-10T12:00:00Z"
    assert stored.last_status is not None
    assert (stored.last_status.ok, stored.last_status.item_count) == (True, 2)


async def test_items_are_stored_with_their_fields(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed)
    (stored,) = [i for i, _ in await env.items.search(query="Fable")]
    assert (stored.filename, stored.groups, stored.status) == (
        "FICTIFSUBJ01",
        ["alt.binaries.fictif"],
        "indexed",
    )
    assert stored.pub_date == "2026-01-10T11:30:00Z"


async def test_the_item_password_is_stored_encrypted_and_can_be_revealed(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed)
    assert FICTIONAL_PASSWORD.encode() not in disk_bytes(env.data)
    (stored,) = [i for i, _ in await env.items.search(query="Fable")]
    assert env.items.reveal_password(stored) == FICTIONAL_PASSWORD


async def test_an_item_without_a_password_has_none(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed)
    (stored,) = [i for i, _ in await env.items.search(query="Dunes")]
    assert env.items.reveal_password(stored) is None


async def test_a_second_refresh_does_not_duplicate_items(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed)
    result = await env.refresher.refresh_feed(feed)
    assert (result.item_count, result.new_items) == (2, 0)
    assert len(raw_query(env.data, "SELECT 1 FROM rss_items")) == 2


async def test_a_refresh_keeps_the_status_and_queue_data_of_known_items(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed)
    raw_execute(
        env.data,
        "UPDATE rss_items SET status = 'sent_to_client', attempts = 2, download_client = 'nzbget', download_id = '7',"
        " triggered_at = 'x' WHERE filename = 'FICTIFSUBJ01'",
    )
    env.clock.advance(60)
    await env.refresher.refresh_feed(feed)
    (row,) = raw_query(
        env.data,
        "SELECT status, attempts, download_id FROM rss_items WHERE filename='FICTIFSUBJ01'",
    )
    assert (row["status"], row["attempts"], row["download_id"]) == ("sent_to_client", 2, "7")


async def test_a_refresh_updates_last_seen_at(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed)
    env.clock.advance(3600)
    await env.refresher.refresh_feed(feed)
    seen = {r["last_seen_at"] for r in raw_query(env.data, "SELECT last_seen_at FROM rss_items")}
    assert seen == {"2026-01-10T13:00:00Z"}


async def test_a_new_item_in_the_feed_is_added(env: Env) -> None:
    feed = await env.feed()
    env.fetch.body = feed_with(item(guid="a"))
    await env.refresher.refresh_feed(feed)
    env.fetch.body = feed_with(item(guid="a"), item(guid="b", title="Autre"))
    result = await env.refresher.refresh_feed(feed)
    assert result.new_items == 1


# --- freshness and concurrency ---------------------------------------------------------------------


async def test_a_fresh_feed_is_not_fetched_again(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed, max_age=300)
    env.clock.advance(100)
    result = await env.refresher.refresh_feed(feed, max_age=300)
    assert (result.refreshed, env.fetch.calls) == (False, 1)


async def test_a_stale_feed_is_fetched_again(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed, max_age=300)
    env.clock.advance(301)
    await env.refresher.refresh_feed(feed, max_age=300)
    assert env.fetch.calls == 2


async def test_freshness_survives_a_restart_through_last_checked_at(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed, max_age=300)
    fresh = await env.feeds.get(feed.id)
    other = FeedRefresher(env.feeds, env.items, env.fetch, env.clock)
    assert (await other.refresh_feed(fresh, max_age=300)).refreshed is False


async def test_concurrent_callers_share_one_fetch(env: Env) -> None:
    feed = await env.feed()
    env.fetch.gate = asyncio.Event()
    callers = [
        asyncio.create_task(env.refresher.refresh_feed(feed, max_age=300)) for _ in range(10)
    ]
    await asyncio.sleep(0.05)
    env.fetch.gate.set()
    results = await asyncio.gather(*callers)
    assert env.fetch.calls == 1
    assert all(r.ok and r.item_count == 2 for r in results)


async def test_a_cancelled_caller_does_not_cancel_the_shared_fetch(env: Env) -> None:
    feed = await env.feed()
    env.fetch.gate = asyncio.Event()
    first = asyncio.create_task(env.refresher.refresh_feed(feed))
    second = asyncio.create_task(env.refresher.refresh_feed(feed))
    await asyncio.sleep(0.05)
    first.cancel()
    env.fetch.gate.set()
    assert (await second).ok
    assert env.fetch.calls == 1


async def test_refresh_feeds_skips_disabled_feeds(env: Env) -> None:
    on = await env.feed("On")
    off = await env.feed("Off", enabled=False)
    results = await env.refresher.refresh_feeds([on, off], max_age=0)
    assert [r.feed_id for r in results] == [on.id]


async def test_refresh_feeds_refreshes_each_feed_once(env: Env) -> None:
    feeds = [await env.feed(f"F{n}") for n in range(3)]
    await env.refresher.refresh_feeds(feeds, max_age=300)
    await env.refresher.refresh_feeds(feeds, max_age=300)
    assert env.fetch.calls == 3


# --- failure ---------------------------------------------------------------------------------------


async def test_a_failure_keeps_the_cached_items_and_records_the_error(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed)
    env.clock.advance(400)
    env.fetch.error = "http_status"
    result = await env.refresher.refresh_feed(feed, max_age=300)
    assert (result.ok, result.error_code) == (False, "http_status")
    assert len(await env.items.search()) == 2
    status = (await env.feeds.get(feed.id)).last_status
    assert status is not None
    assert (status.ok, status.error_code, status.http_status) == (False, "http_status", 503)


async def test_a_failure_counts_as_a_check_so_the_site_is_not_hammered(env: Env) -> None:
    feed = await env.feed()
    env.fetch.error = "timeout"
    await env.refresher.refresh_feed(feed, max_age=300)
    await env.refresher.refresh_feed(feed, max_age=300)
    assert env.fetch.calls == 1


async def test_a_document_that_is_not_rss_is_a_failure_with_a_code(env: Env) -> None:
    feed = await env.feed()
    env.fetch.body = b"<html></html>"
    result = await env.refresher.refresh_feed(feed)
    assert (result.ok, result.error_code) == (False, "not_rss")


async def test_a_feed_deleted_during_the_refresh_does_not_break_it(env: Env) -> None:
    feed = await env.feed()
    env.fetch.gate = asyncio.Event()
    task = asyncio.create_task(env.refresher.refresh_feed(feed))
    await asyncio.sleep(0.05)
    await env.feeds.delete(feed.id)
    env.fetch.gate.set()
    result = await task
    assert (result.ok, result.error_code) == (False, "feed_deleted")


# --- search and retention --------------------------------------------------------------------------


async def test_search_only_returns_items_of_enabled_feeds(env: Env) -> None:
    on = await env.feed("On")
    off = await env.feed("Off")
    await env.refresher.refresh_feeds([on, off], 0)
    await env.feeds.update(off.id, FeedWrite(enabled=False))
    results = await env.items.search()
    assert {i.feed_id for i, _ in results} == {on.id}


async def test_search_filters_by_the_feed_category(env: Env) -> None:
    movies = await env.feed("Films", media_type="movie")
    shows = await env.feed("Series", media_type="tv")
    env.fetch.body = feed_with(item(guid="m"))
    await env.refresher.refresh_feed(movies)
    env.fetch.body = feed_with(item(guid="t"))
    await env.refresher.refresh_feed(shows)
    found = await env.items.search(categories=[5000])
    assert {i.feed_id for i, _ in found} == {shows.id}


async def test_search_query_is_a_case_insensitive_substring_with_wildcards_escaped(
    env: Env,
) -> None:
    feed = await env.feed()
    env.fetch.body = feed_with(
        item(guid="a", title="Rate 100% Vrai"), item(guid="b", title="Autre")
    )
    await env.refresher.refresh_feed(feed)
    assert [i.title for i, _ in await env.items.search(query="100%")] == ["Rate 100% Vrai"]
    assert len(await env.items.search(query="vrai")) == 1


async def test_search_orders_by_publication_date_then_paginates(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed)
    ordered = [i.filename for i, _ in await env.items.search()]
    assert ordered == ["FICTIFSUBJ02", "FICTIFSUBJ01"]
    assert [i.filename for i, _ in await env.items.search(limit=1, offset=1)] == ["FICTIFSUBJ01"]


async def test_purge_removes_old_indexed_items_only(env: Env) -> None:
    feed = await env.feed()
    env.fetch.body = feed_with(*(item(guid=f"g{n}", title=f"T{n}") for n in range(7)))
    await env.refresher.refresh_feed(feed)
    statuses = ["indexed", "queued", "searching", "sending", "sent_to_client", "error", "cancelled"]
    for n, status in enumerate(statuses):
        raw_execute(
            env.data,
            "UPDATE rss_items SET status = ? WHERE dedup_key = ?",
            (status, f"g{n}"),
        )
    raw_execute(env.data, "UPDATE rss_items SET last_seen_at = '2025-01-01T00:00:00Z'")
    removed = await env.items.purge_stale(T0)
    assert removed == 1
    assert sorted(_statuses(env)) == sorted(statuses[1:])


async def test_purge_keeps_recent_indexed_items(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed)
    raw_execute(env.data, "UPDATE rss_items SET last_seen_at = '2025-12-20T00:00:00Z'")
    assert await env.items.purge_stale(T0) == 0


async def test_purge_never_removes_queued_searching_or_sending_items(env: Env) -> None:
    feed = await env.feed()
    await env.refresher.refresh_feed(feed)
    raw_execute(
        env.data, "UPDATE rss_items SET status='searching', last_seen_at='2000-01-01T00:00:00Z'"
    )
    assert await env.items.purge_stale(T0) == 0


async def test_get_returns_none_for_an_unknown_item(env: Env) -> None:
    assert await env.items.get(999) is None


async def test_a_forgotten_feed_is_fetched_again_inside_the_cache_duration(env: Env) -> None:
    feed = await env.feed()  # never checked in the database: only the refresher remembers
    await env.refresher.refresh_feed(feed)
    env.refresher.forget(feed.id)
    result = await env.refresher.refresh_feed(feed, max_age=3600)
    assert (result.refreshed, env.fetch.calls) == (True, 2)


# --- size (R14.24) and Byparr URL (R14.8) --------------------------------------------------------


def _sized_feed(size: str) -> bytes:
    return feed_with(
        "<item><title>T</title><guid>g-s</guid><filename>S</filename><release>R.2026</release>"
        f"<group>alt.binaries.fictif</group><size>{size}</size></item>"
    )


async def test_a_refresh_stores_the_size_of_the_items(env: Env) -> None:
    env.fetch.body = _sized_feed("2 KB")
    await env.refresher.refresh_feed(await env.feed())
    assert [r["size"] for r in raw_query(env.data, "SELECT size FROM rss_items")] == [2048]


async def test_a_refresh_updates_the_size_of_a_known_item(env: Env) -> None:
    feed = await env.feed()
    env.fetch.body = _sized_feed("2 KB")
    await env.refresher.refresh_feed(feed)
    env.fetch.body = _sized_feed("inconnue")
    env.clock.advance(60)
    await env.refresher.refresh_feed(feed)
    assert [r["size"] for r in raw_query(env.data, "SELECT size FROM rss_items")] == [None]


async def test_a_refresh_fetches_through_the_byparr_url_of_the_settings(env: Env) -> None:
    url: list[str | None] = ["http://byparr.example.invalid:8191"]
    feeds = FeedService(
        env.db, env.store.box, env.fetch, env.clock, lambda: ByparrSettings(url=url[0])
    )
    refresher = FeedRefresher(feeds, env.items, env.fetch, env.clock)
    feed = await feeds.create(
        FeedWrite(name="F", url="https://forum.example.invalid/rss", use_byparr=True)
    )
    await refresher.refresh_feed(feed)
    url[0] = None  # cleared in the Settings afterwards: the feed keeps Byparr, without a URL
    env.clock.advance(60)
    await refresher.refresh_feed(feed)
    assert [(s.use_byparr, s.byparr_url) for s in env.fetch.sources] == [
        (True, "http://byparr.example.invalid:8191"),
        (True, None),
    ]
