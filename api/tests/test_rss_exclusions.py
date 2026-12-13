"""Exclusions applied to the RSS values after the field mapping (ADR 0016)."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app.config_store import ConfigStore
from app.parse_settings import ExclusionSettings
from app.rss_feeds import FeedService
from app.rss_items import ItemStore
from app.rss_models import FeedWrite
from app.rss_parser import ParsedItem, parse_feed
from app.rss_refresh import FeedRefresher
from tests.db_support import raw_execute, raw_query
from tests.parse_support import exclusions
from tests.rss_support import feed_with, item
from tests.test_rss_refresh import Clock, FakeFetch

URL = "https://forum.example.invalid/rss"
NOISY = item(
    "Titre [PUB] Fictif",
    filename="SUJET [PUB] FICTIF",
    release="Titre.[PUB].Fictif.1080p",
    groups=("alt.binaries.fictif", "alt.binaries.autre"),
    password="pw-[PUB]-fictif",
    link="https://forum.example.invalid/p/[PUB]",
    guid="g-[PUB]",
)
EXTRA = (
    "<category>Séries [PUB]</category><language>FR [PUB]</language><subtitles>EN [PUB]</subtitles>"
)


def parse(*entries: str | tuple[str, bool]) -> ParsedItem:
    document = feed_with(NOISY.replace("</item>", EXTRA + "</item>"))
    return parse_feed(document, exclusions=exclusions(*entries) if entries else None).items[0]


def test_the_subject_is_cleaned() -> None:
    assert parse("[PUB]").filename == "SUJET FICTIF"


def test_the_release_is_cleaned() -> None:
    assert parse("[PUB].").release_name == "Titre.Fictif.1080p"


def test_the_title_is_cleaned() -> None:
    assert parse("[PUB]").title == "Titre Fictif"


def test_each_group_is_cleaned() -> None:
    assert parse("fictif", "autre").groups == ()


def test_a_group_left_valid_is_kept_and_the_others_dropped() -> None:
    assert parse("-x", (r"^alt\.binaries\.autre$", True)).groups == ("alt.binaries.fictif",)


def test_the_category_is_cleaned() -> None:
    assert parse("[PUB]").category_label == "Séries"


def test_the_language_is_cleaned() -> None:
    assert parse("[PUB]").language == "FR"


def test_the_subtitles_are_cleaned() -> None:
    assert parse("[PUB]").subtitles == "EN"


def test_the_password_is_never_cleaned() -> None:
    assert parse("[PUB]").password == "pw-[PUB]-fictif"


def test_the_link_and_the_guid_are_never_cleaned() -> None:
    cleaned = parse("[PUB]")
    assert (cleaned.link, cleaned.guid) == ("https://forum.example.invalid/p/[PUB]", "g-[PUB]")


def test_the_publication_date_is_never_cleaned() -> None:
    assert parse("2026", "+0000").pub_date == parse().pub_date


def test_a_value_emptied_is_absent() -> None:
    document = feed_with(item("T-FICTIF", filename="[PUB]"))
    assert parse_feed(document, exclusions=exclusions("[PUB]")).items[0].filename is None


def test_an_item_whose_release_is_emptied_is_skipped() -> None:
    document = feed_with(item("T-FICTIF", release="[PUB]", filename="S"))
    document = document.replace(b"<title>T-FICTIF</title>", b"")
    feed = parse_feed(document, exclusions=exclusions("[PUB]"))
    assert (feed.items, [w.code for w in feed.warnings]) == ([], ["item_skipped"])


def test_the_identity_of_an_item_does_not_depend_on_the_exclusions() -> None:
    document = feed_with(item("T-[PUB]", guid=None, filename="S-[PUB]", link=None))
    assert parse_feed(document).items[0].dedup_key == (
        parse_feed(document, exclusions=exclusions("[PUB]")).items[0].dedup_key
    )


def test_without_exclusions_the_values_are_unchanged() -> None:
    assert parse().filename == "SUJET [PUB] FICTIF"


def test_empty_exclusions_change_nothing() -> None:
    document = feed_with(NOISY)
    assert parse_feed(document, exclusions=ExclusionSettings(entries=[])) == parse_feed(document)


# --- refresh: the stored items follow the exclusions -------------------------------------------


class Env:
    def __init__(self, tmp_path: Path) -> None:
        self.data = tmp_path / "data"
        self.store = ConfigStore(self.data, Fernet.generate_key().decode())
        self.clock = Clock()
        self.fetch = FakeFetch()
        self.fetch.body = feed_with(NOISY)
        self.feeds = FeedService(self.store.database, self.store.box, self.fetch, self.clock)
        self.items = ItemStore(self.store.database, self.store.box)
        self.excluded = ExclusionSettings(entries=[])
        self.refresher = FeedRefresher(
            self.feeds, self.items, self.fetch, self.clock, lambda: self.excluded
        )


@pytest.fixture
async def env(tmp_path: Path) -> AsyncIterator[Env]:
    e = Env(tmp_path)
    yield e
    e.store.close()


async def test_a_refresh_stores_the_cleaned_values(env: Env) -> None:
    env.excluded = exclusions("[PUB]")
    feed = await env.feeds.create(FeedWrite(name="F", url=URL))
    await env.refresher.refresh_feed(feed)
    assert raw_query(env.data, "SELECT filename FROM rss_items")[0]["filename"] == "SUJET FICTIF"


async def test_an_exclusions_change_makes_the_next_refresh_fetch_inside_the_cache_window(
    env: Env,
) -> None:
    feed = await env.feeds.create(FeedWrite(name="F", url=URL))
    await env.refresher.refresh_feed(feed, max_age=300)
    env.clock.advance(10)
    env.excluded = exclusions("[PUB]")
    result = await env.refresher.refresh_feed(feed, max_age=300)
    assert (result.refreshed, env.fetch.calls) == (True, 2)


async def test_unchanged_exclusions_keep_the_cache(env: Env) -> None:
    env.excluded = exclusions("[PUB]")
    feed = await env.feeds.create(FeedWrite(name="F", url=URL))
    await env.refresher.refresh_feed(feed, max_age=300)
    env.excluded = exclusions("[PUB]")
    result = await env.refresher.refresh_feed(feed, max_age=300)
    assert (result.refreshed, env.fetch.calls) == (False, 1)


async def test_an_exclusions_change_re_reads_the_items_and_keeps_their_status(env: Env) -> None:
    feed = await env.feeds.create(FeedWrite(name="F", url=URL))
    await env.refresher.refresh_feed(feed, max_age=300)
    raw_execute(env.data, "UPDATE rss_items SET status = 'queued', attempts = 1")
    env.excluded = exclusions("[PUB]")
    await env.refresher.refresh_feed(feed, max_age=300)
    rows = raw_query(env.data, "SELECT filename, status, attempts FROM rss_items")
    assert [(r["filename"], r["status"], r["attempts"]) for r in rows] == [
        ("SUJET FICTIF", "queued", 1)
    ]
