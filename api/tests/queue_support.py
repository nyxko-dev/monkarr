"""Fixtures of the Newznab / queue tests: feed upstream, fake NZBGet / SABnzbd, a ready indexer.

Everything is fictional: `.invalid` hosts, made-up releases, a fake nzb-monkey-go binary and a
fake NZBGet transport (no real network).
"""

import asyncio
import dataclasses
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.nzbget_push import AppendRequest, PushResult
from app.services import ServiceOptions
from app.settings_models import AppSettings, NzbgetSettings
from tests.api_support import CSRF_HEADER, login
from tests.conftest import FakeBinary
from tests.rss_support import feed_with, item

FEED_URL = "https://forum.example.invalid/rss"
Factory = Callable[..., TestClient]


class Upstream:
    """Mock of the feed site: serves `body` for every request and counts them."""

    def __init__(self) -> None:
        self.body = feed_with(
            item(
                "Serie Fictive S01E02",
                guid="g-1",
                filename="SUJETFICTIF01",
                release="Serie.Fictive.S01E02.1080p",
                password="pw-fictif",
            ),
            item(
                "Serie Fictive S01E03",
                guid="g-2",
                filename="SUJETFICTIF02",
                release="Serie.Fictive.S01E03.1080p",
                pub_date="Sun, 11 Jan 2026 08:00:00 +0000",
            ),
            item(
                "Épopée Fictive 2025",
                guid="g-3",
                filename="SUJETFICTIF03",
                release="Epopee.Fictive.2025.720p",
                pub_date="Mon, 12 Jan 2026 08:00:00 +0000",
            ),
        )
        self.requests = 0

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests += 1
        return httpx2.Response(200, content=self.body)


@dataclass
class FakePusher:
    """Stands in for NZBGet: records the append requests, answers a scripted result."""

    result: PushResult = field(default_factory=lambda: PushResult("ok", 41))
    calls: list[tuple[NzbgetSettings, AppendRequest]] = field(default_factory=list)
    error: Exception | None = None
    """Raised by the next calls (an unexpected failure of the push)."""
    gate: threading.Event | None = None
    """When set, each push waits until the event is set (the entry stays `sending`)."""

    async def __call__(self, settings: NzbgetSettings, request: AppendRequest) -> PushResult:
        self.calls.append((settings, request))
        while self.gate is not None and not self.gate.is_set():
            await asyncio.sleep(0.01)
        if self.error is not None:
            raise self.error
        await asyncio.sleep(0)
        return self.result


@dataclass
class Indexer:
    """A started application with a key, a fake feed site, a fake NZBGet and the fake binary."""

    client: TestClient
    csrf: dict[str, str]
    key: str
    upstream: Upstream
    pusher: FakePusher
    binary: FakeBinary

    def newznab(self, **params: str) -> httpx2.Response:
        return self.client.get("/newznab/api", params={"apikey": self.key, **params})

    def add_feed(self, **fields: Any) -> dict[str, Any]:
        body = {"name": "Flux fictif", "url": FEED_URL, **fields}
        response = self.client.post("/api/rss/feeds", json=body, headers=self.csrf)
        assert response.status_code == 201, response.text
        created: dict[str, Any] = response.json()
        return created

    def item_ids(self, **params: str) -> dict[str, str]:
        """`{release name: item id}` of a search (also the way to refresh the feeds)."""
        root = ET.fromstring(self.newznab(t="search", **params).content)  # noqa: S314
        ids: dict[str, str] = {}
        for node in root.iter("item"):
            guid = node.findtext("guid") or ""
            ids[node.findtext("title") or ""] = guid.removeprefix("monkarr-")
        return ids

    def trigger(self, item_id: str | int) -> httpx2.Response:
        return self.client.get(f"/newznab/trigger/{item_id}", params={"apikey": self.key})

    def queue(self) -> list[dict[str, Any]]:
        response = self.client.get("/api/queue")
        assert response.status_code == 200
        items: list[dict[str, Any]] = response.json()["items"]
        return items

    def queue_item(self, item_id: str | int) -> dict[str, Any]:
        found = [i for i in self.queue() if i["id"] == int(item_id)]
        assert found, f"item {item_id} is not in the queue view"
        return found[0]

    def wait_status(
        self, item_id: str | int, *statuses: str, timeout: float = 15.0
    ) -> dict[str, Any]:
        """Poll the queue API until the item reaches one of `statuses` (fails after `timeout`)."""
        deadline = time.monotonic() + timeout
        current: dict[str, Any] = {}
        while time.monotonic() < deadline:
            current = self.queue_item(item_id)
            if current["status"] in statuses:
                return current
            time.sleep(0.03)
        raise AssertionError(f"item {item_id} stayed {current.get('status')}, wanted {statuses}")


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture
def pusher() -> FakePusher:
    return FakePusher()


def build_indexer(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    fake_binary: FakeBinary,
    *,
    worker: bool,
    env: dict[str, str] | None = None,
    nzbget: object | None = None,
    sabnzbd: object | None = None,
) -> Indexer:
    options = dataclasses.replace(
        service_options,
        rss_transport=httpx2.MockTransport(upstream),
        nzbget_pusher=pusher,
        worker_poll_seconds=0.05,
        worker_enabled=worker,
        nzbget_transport=nzbget,  # type: ignore[arg-type]
        sabnzbd_transport=sabnzbd,  # type: ignore[arg-type]
    )
    client = client_factory(env=env, options=options)
    csrf = {CSRF_HEADER: login(client)}
    key = client.post("/api/settings/indexer/api-key", headers=csrf).json()["api_key"]
    return Indexer(client, csrf, key, upstream, pusher, fake_binary)


@pytest.fixture
def indexer(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    stored_settings: AppSettings,
    fake_binary: FakeBinary,
) -> Indexer:
    """The indexer with its queue worker RUNNING."""
    return build_indexer(
        client_factory, service_options, upstream, pusher, fake_binary, worker=True
    )


@pytest.fixture
def idle_indexer(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    stored_settings: AppSettings,
    fake_binary: FakeBinary,
) -> Indexer:
    """The indexer WITHOUT its worker loop: queued items stay queued."""
    return build_indexer(
        client_factory, service_options, upstream, pusher, fake_binary, worker=False
    )


def call_in_app(indexer: Indexer, function: Callable[[], Any]) -> Any:
    """Run an async function of the application on its own event loop (the TestClient's)."""
    return indexer.client.portal.call(function)  # type: ignore[union-attr]


def manual_payload(**overrides: Any) -> dict[str, Any]:
    """A valid body of `POST /api/queue` (fictional values)."""
    body: dict[str, Any] = {
        "subject": "SUJET-FICTIF",
        "title": "T-FICTIF",
        "groups": ["a.b.example", "alt.binaries.example.series"],
        "reference_password": "MDP-FICTIF",
        "category_target": "sonarr",
        "post_date": "10.01.2026",
    }
    body.update(overrides)
    return body


def launch(indexer: Indexer, **overrides: Any) -> dict[str, Any]:
    """Launch a manual search through the API and return the created entry."""
    response = indexer.client.post(
        "/api/queue", json=manual_payload(**overrides), headers=indexer.csrf
    )
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created
