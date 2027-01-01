"""Field mapping of a feed (ADR 0015): storage, refresh, API and test endpoint."""

import dataclasses
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import httpx2
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.config_store import ConfigStore
from app.rss_feeds import FeedService
from app.rss_items import ItemStore
from app.rss_mapping import default_mapping
from app.rss_models import FeedWrite
from app.rss_refresh import FeedRefresher
from app.services import ServiceOptions
from tests.api_support import CSRF_HEADER, login
from tests.db_support import disk_bytes, raw_execute, raw_query
from tests.rss_support import (
    NAMESPACED_MAPPING,
    NAMESPACED_PASSWORD,
    NEWZNAB_MAPPING,
    NEWZNAB_PASSWORD,
    mapping_with,
    namespaced_feed,
    newznab_feed,
    sample_feed,
)
from tests.test_rss_refresh import Clock, FakeFetch

URL = "https://forum.example.invalid/rss"
Factory = Callable[..., TestClient]
Api = tuple[TestClient, dict[str, str]]


# --- service level: storage and refresh ------------------------------------------------------------


class Env:
    def __init__(self, tmp_path: Path) -> None:
        self.data = tmp_path / "data"
        self.store = ConfigStore(self.data, Fernet.generate_key().decode())
        self.clock = Clock()
        self.fetch = FakeFetch()
        self.feeds = FeedService(self.store.database, self.store.box, self.fetch, self.clock)
        self.items = ItemStore(self.store.database, self.store.box)
        self.refresher = FeedRefresher(self.feeds, self.items, self.fetch, self.clock)


@pytest.fixture
async def env(tmp_path: Path) -> AsyncIterator[Env]:
    e = Env(tmp_path)
    yield e
    e.store.close()


async def test_a_feed_created_without_mapping_has_the_default_one(env: Env) -> None:
    feed = await env.feeds.create(FeedWrite(name="F", url=URL))
    assert feed.mapping == default_mapping()


async def test_a_default_mapping_is_stored_as_null(env: Env) -> None:
    await env.feeds.create(FeedWrite(name="F", url=URL, mapping=default_mapping()))
    assert raw_query(env.data, "SELECT mapping FROM rss_feeds")[0]["mapping"] is None


async def test_a_given_mapping_is_stored_and_returned(env: Env) -> None:
    feed = await env.feeds.create(FeedWrite(name="F", url=URL, mapping=NAMESPACED_MAPPING))
    assert feed.mapping == NAMESPACED_MAPPING
    assert (await env.feeds.get(feed.id)).mapping == NAMESPACED_MAPPING


async def test_an_update_without_mapping_keeps_the_stored_one(env: Env) -> None:
    feed = await env.feeds.create(FeedWrite(name="F", url=URL, mapping=NAMESPACED_MAPPING))
    updated = await env.feeds.update(feed.id, FeedWrite(name="Renamed"))
    assert updated.mapping == NAMESPACED_MAPPING


async def test_an_update_with_a_mapping_replaces_it_entirely(env: Env) -> None:
    feed = await env.feeds.create(FeedWrite(name="F", url=URL, mapping=NAMESPACED_MAPPING))
    updated = await env.feeds.update(feed.id, FeedWrite(mapping=NEWZNAB_MAPPING))
    assert updated.mapping == NEWZNAB_MAPPING


async def test_a_row_with_an_unreadable_mapping_reads_as_the_defaults(env: Env) -> None:
    feed = await env.feeds.create(FeedWrite(name="F", url=URL))
    raw_execute(env.data, "UPDATE rss_feeds SET mapping = ?", ("{not json",))
    assert (await env.feeds.get(feed.id)).mapping == default_mapping()


async def test_a_refresh_reads_the_items_with_the_mapping_of_the_feed(env: Env) -> None:
    env.fetch.body = namespaced_feed()
    feed = await env.feeds.create(FeedWrite(name="F", url=URL, mapping=NAMESPACED_MAPPING))
    await env.refresher.refresh_feed(feed)
    (stored,) = [i for i, _ in await env.items.search(query="Phare")]
    assert (stored.filename, stored.groups) == (
        "NSFICTIF01",
        ["alt.binaries.fictif", "alt.binaries.autre"],
    )
    assert env.items.reveal_password(stored) == NAMESPACED_PASSWORD


async def test_the_stored_raw_xml_never_holds_a_mapped_password(env: Env) -> None:
    env.fetch.body = newznab_feed()
    feed = await env.feeds.create(FeedWrite(name="F", url=URL, mapping=NEWZNAB_MAPPING))
    await env.refresher.refresh_feed(feed)
    assert NEWZNAB_PASSWORD.encode() not in disk_bytes(env.data)


async def test_a_mapping_change_makes_the_next_refresh_fetch_inside_the_cache_window(
    env: Env,
) -> None:
    env.fetch.body = namespaced_feed()
    feed = await env.feeds.create(FeedWrite(name="F", url=URL))
    await env.refresher.refresh_feed(feed, max_age=300)
    env.clock.advance(10)
    changed = await env.feeds.update(feed.id, FeedWrite(mapping=NAMESPACED_MAPPING))
    result = await env.refresher.refresh_feed(changed, max_age=300)
    assert (result.refreshed, env.fetch.calls) == (True, 2)


async def test_an_unchanged_mapping_keeps_the_cache(env: Env) -> None:
    feed = await env.feeds.create(FeedWrite(name="F", url=URL))
    await env.refresher.refresh_feed(feed, max_age=300)
    same = await env.feeds.update(feed.id, FeedWrite(name="Renamed", mapping=default_mapping()))
    result = await env.refresher.refresh_feed(same, max_age=300)
    assert (result.refreshed, env.fetch.calls) == (False, 1)


async def test_a_mapping_change_forces_the_refresh_after_a_restart_too(env: Env) -> None:
    feed = await env.feeds.create(FeedWrite(name="F", url=URL))
    await env.refresher.refresh_feed(feed, max_age=300)
    changed = await env.feeds.update(feed.id, FeedWrite(mapping=mapping_with(subject=["release"])))
    restarted = FeedRefresher(env.feeds, env.items, env.fetch, env.clock)
    assert (await restarted.refresh_feed(changed, max_age=300)).refreshed is True


async def test_a_mapping_change_re_reads_the_items_and_keeps_their_status(env: Env) -> None:
    env.fetch.body = namespaced_feed()
    feed = await env.feeds.create(FeedWrite(name="F", url=URL))
    await env.refresher.refresh_feed(feed, max_age=300)
    raw_execute(env.data, "UPDATE rss_items SET status = 'queued', attempts = 1")
    changed = await env.feeds.update(feed.id, FeedWrite(mapping=NAMESPACED_MAPPING))
    await env.refresher.refresh_feed(changed, max_age=300)
    rows = raw_query(env.data, "SELECT filename, status, attempts FROM rss_items ORDER BY id")
    assert [(r["filename"], r["status"], r["attempts"]) for r in rows] == [
        ("NSFICTIF01", "queued", 1),
        ("NSFICTIF02", "queued", 1),
    ]


# --- API ---------------------------------------------------------------------------------------


class Upstream:
    def __init__(self) -> None:
        self.calls = 0
        self.body = sample_feed()

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.calls += 1
        return httpx2.Response(200, content=self.body)


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture
def api(client_factory: Factory, service_options: ServiceOptions, upstream: Upstream) -> Api:
    options = dataclasses.replace(service_options, rss_transport=httpx2.MockTransport(upstream))
    client = client_factory(options=options)
    return client, {CSRF_HEADER: login(client)}


def _create(api: Api, **fields: object) -> dict[str, object]:
    client, csrf = api
    response = client.post(
        "/api/rss/feeds", json={"name": "Flux", "url": URL, **fields}, headers=csrf
    )
    assert response.status_code == 201, response.text
    created: dict[str, object] = response.json()
    return created


def test_a_created_feed_without_mapping_returns_the_default_one(api: Api) -> None:
    assert _create(api)["mapping"] == default_mapping()


def test_a_created_feed_returns_the_given_mapping(api: Api) -> None:
    assert _create(api, mapping=NAMESPACED_MAPPING)["mapping"] == NAMESPACED_MAPPING


def test_the_listing_returns_the_mapping(api: Api) -> None:
    _create(api, mapping=NEWZNAB_MAPPING)
    assert api[0].get("/api/rss/feeds").json()[0]["mapping"] == NEWZNAB_MAPPING


def test_an_update_with_a_mapping_is_returned(api: Api) -> None:
    client, csrf = api
    feed = _create(api)
    response = client.put(
        f"/api/rss/feeds/{feed['id']}", json={"mapping": NAMESPACED_MAPPING}, headers=csrf
    )
    assert response.json()["mapping"] == NAMESPACED_MAPPING


def test_an_update_without_mapping_keeps_it(api: Api) -> None:
    client, csrf = api
    feed = _create(api, mapping=NAMESPACED_MAPPING)
    response = client.put(f"/api/rss/feeds/{feed['id']}", json={"name": "N"}, headers=csrf)
    assert response.json()["mapping"] == NAMESPACED_MAPPING


def test_a_required_field_without_source_is_a_422_with_code_and_location(api: Api) -> None:
    client, csrf = api
    body = {"name": "F", "url": URL, "mapping": mapping_with(groups=[])}
    response = client.post("/api/rss/feeds", json=body, headers=csrf)
    assert response.status_code == 422
    (detail,) = response.json()["error"]["details"]
    assert (detail["type"], detail["loc"]) == ("mapping_required", ["body", "mapping", "groups"])
    assert client.get("/api/rss/feeds").json() == []


def test_an_invalid_source_is_a_422_located_by_field_and_index(api: Api) -> None:
    client, csrf = api
    body = {"name": "F", "url": URL, "mapping": mapping_with(release=["release", "bad source"])}
    detail = client.post("/api/rss/feeds", json=body, headers=csrf).json()["error"]["details"][0]
    assert (detail["type"], detail["loc"]) == (
        "mapping_invalid_source",
        ["body", "mapping", "release", 1],
    )


def test_too_many_sources_is_a_422(api: Api) -> None:
    client, csrf = api
    body = {"name": "F", "url": URL, "mapping": mapping_with(title=list("abcdef"))}
    detail = client.post("/api/rss/feeds", json=body, headers=csrf).json()["error"]["details"][0]
    assert (detail["type"], detail["loc"]) == (
        "mapping_too_many_sources",
        ["body", "mapping", "title"],
    )


def test_a_partial_mapping_is_a_422(api: Api) -> None:
    client, csrf = api
    body = {"name": "F", "url": URL, "mapping": {"subject": ["filename"]}}
    assert client.post("/api/rss/feeds", json=body, headers=csrf).status_code == 422


def test_a_null_mapping_is_a_422(api: Api) -> None:
    client, csrf = api
    assert (
        client.post(
            "/api/rss/feeds", json={"name": "F", "url": URL, "mapping": None}, headers=csrf
        ).status_code
        == 422
    )


def test_an_invalid_mapping_on_update_changes_nothing(api: Api) -> None:
    client, csrf = api
    feed = _create(api, mapping=NAMESPACED_MAPPING)
    response = client.put(
        f"/api/rss/feeds/{feed['id']}", json={"mapping": mapping_with(subject=[])}, headers=csrf
    )
    assert response.status_code == 422
    assert client.get("/api/rss/feeds").json()[0]["mapping"] == NAMESPACED_MAPPING


# --- test endpoint -----------------------------------------------------------------------------


def _test(api: Api, **fields: object) -> dict[str, object]:
    client, csrf = api
    response = client.post("/api/rss/feeds/test", json={"url": URL, **fields}, headers=csrf)
    assert response.status_code == 200, response.text
    result: dict[str, object] = response.json()
    return result


def test_the_test_endpoint_reads_the_feed_with_the_mapping_of_the_form(
    api: Api, upstream: Upstream
) -> None:
    upstream.body = namespaced_feed()
    result = _test(api, mapping=NAMESPACED_MAPPING)
    items = result["items"]
    assert isinstance(items, list)
    assert items[0]["filename"] == "NSFICTIF01"
    assert items[0]["fields"]["groups"] == ["alt.binaries.fictif", "alt.binaries.autre"]


def test_the_test_endpoint_without_mapping_uses_the_defaults(api: Api, upstream: Upstream) -> None:
    upstream.body = namespaced_feed()
    items = _test(api)["items"]
    assert isinstance(items, list)
    assert items[0]["fields"]["subject"] is None
    assert items[0]["missing"] == ["subject", "groups", "pub_date"]


def test_the_test_endpoint_without_mapping_uses_the_stored_one_of_the_feed(
    api: Api, upstream: Upstream
) -> None:
    upstream.body = namespaced_feed()
    feed = _create(api, mapping=NAMESPACED_MAPPING)
    items = _test(api, feed_id=feed["id"])["items"]
    assert isinstance(items, list)
    assert items[0]["fields"]["subject"] == "NSFICTIF01"


def test_the_test_endpoint_lists_the_available_sources(api: Api, upstream: Upstream) -> None:
    upstream.body = newznab_feed()
    sources = _test(api)["available_sources"]
    assert isinstance(sources, list)
    assert "newznab:attr[name=password]@value" in sources
    assert sources == sorted(sources)


def test_the_test_endpoint_reports_the_missing_required_fields_per_item(
    api: Api, upstream: Upstream
) -> None:
    upstream.body = newznab_feed()
    items = _test(api, mapping=NEWZNAB_MAPPING)["items"]
    assert isinstance(items, list)
    assert items[0]["missing"] == []
    assert items[1]["missing"] == []
    assert items[1]["fields"]["password"] is False


def test_the_test_endpoint_shows_the_password_only_as_a_boolean(
    api: Api, upstream: Upstream
) -> None:
    upstream.body = newznab_feed()
    result = _test(api, mapping=NEWZNAB_MAPPING)
    items = result["items"]
    assert isinstance(items, list)
    assert (items[0]["fields"]["password"], items[1]["fields"]["password"]) == (True, False)
    assert NEWZNAB_PASSWORD not in str(result)


def test_the_test_endpoint_never_returns_a_password_from_an_element(
    api: Api, upstream: Upstream
) -> None:
    upstream.body = namespaced_feed()
    assert NAMESPACED_PASSWORD not in str(_test(api, mapping=NAMESPACED_MAPPING))


def test_the_test_endpoint_keeps_the_existing_item_keys(api: Api) -> None:
    items = _test(api)["items"]
    assert isinstance(items, list)
    assert {
        "release_name",
        "filename",
        "groups",
        "password_set",
        "pub_date",
        "category_label",
    } <= set(items[0])


def test_the_test_endpoint_refuses_an_invalid_mapping(api: Api, upstream: Upstream) -> None:
    client, csrf = api
    response = client.post(
        "/api/rss/feeds/test",
        json={"url": URL, "mapping": mapping_with(subject=[])},
        headers=csrf,
    )
    assert response.status_code == 422
    assert upstream.calls == 0


def test_the_test_endpoint_does_not_save_the_mapping(api: Api, upstream: Upstream) -> None:
    feed = _create(api)
    _test(api, feed_id=feed["id"], mapping=NAMESPACED_MAPPING)
    assert api[0].get("/api/rss/feeds").json()[0]["mapping"] == default_mapping()


def test_the_test_endpoint_reports_the_fallback_source_used(api: Api, upstream: Upstream) -> None:
    upstream.body = namespaced_feed()
    items = _test(api, mapping=NAMESPACED_MAPPING)["items"]
    assert isinstance(items, list)
    assert items[1]["matched"]["link"] == "link"
    assert items[0]["matched"]["link"] == "enclosure@url"


def test_the_test_endpoint_reports_null_for_a_field_without_value(
    api: Api, upstream: Upstream
) -> None:
    upstream.body = newznab_feed()
    items = _test(api, mapping=NEWZNAB_MAPPING)["items"]
    assert isinstance(items, list)
    assert items[1]["matched"]["password"] is None
    assert set(items[1]["matched"]) == set(NEWZNAB_MAPPING)


def test_the_test_endpoint_reports_the_password_source_without_its_value(
    api: Api, upstream: Upstream
) -> None:
    upstream.body = newznab_feed()
    result = _test(api, mapping=NEWZNAB_MAPPING)
    items = result["items"]
    assert isinstance(items, list)
    assert items[0]["matched"]["password"] == "newznab:attr[name=password]@value"
    assert NEWZNAB_PASSWORD not in str(result)
