"""The search engine in the application: wiring, run spec, queue worker (R16, R24)."""

import dataclasses
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.config_store import ConfigStore
from app.nzb_summary import summarize_nzb
from app.nzbget_push import AppendRequest
from app.services import ServiceOptions, Services
from app.settings_models import AppSettings, SearchWindowSettings, UsenetSettings
from app.usenet.engine import NativeSearchRunner, SearchConfig
from tests.conftest import FakeSearch
from tests.queue_support import Factory, FakePusher, Indexer, Upstream, build_indexer, launch
from tests.usenet.corpus import PASSWORD, USER, PostSpec, article_date, build_group
from tests.usenet.fake_news import FakeNews, fake_server_for

GROUP = "alt.binaries.fictive"
NEEDLE = "Fictive.Show.S01E01"


def test_the_queue_worker_searches_with_the_native_engine_by_default(
    client_factory: Factory, service_options: ServiceOptions
) -> None:
    client = client_factory(options=dataclasses.replace(service_options, search_runner=None))
    services: Services = client.app.state.services  # type: ignore[attr-defined]
    assert isinstance(services.worker._runner, NativeSearchRunner)


def test_the_run_time_limit_is_read_from_the_environment() -> None:
    assert SearchConfig.from_env({"MONKARR_RUN_TIMEOUT_SECONDS": "42"}).timeout_seconds == 42.0
    assert SearchConfig.from_env({}).timeout_seconds == 900.0


# --- the queue worker with the native engine ------------------------------------------------------


@pytest.fixture
def news() -> Iterator[FakeNews]:
    group = build_group(GROUP, 40_000, [PostSpec(tag=NEEDLE, start=19_800, files=4, segments=10)])
    with fake_server_for(group).in_thread() as server:
        yield server


@pytest.fixture
def native_indexer(
    news: FakeNews,
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    fake_search: FakeSearch,
    data_dir: Path,
    secret_key: str,
    settings: AppSettings,
) -> Callable[..., Indexer]:
    """Starts the application with the native engine and a Usenet provider on the fake server."""

    def start(password: str = PASSWORD) -> Indexer:
        usenet = UsenetSettings(
            host="127.0.0.1",
            port=news.port,
            ssl=False,
            username=USER,
            password=SecretStr(password),
            connections=2,
        )
        window = SearchWindowSettings(overview_timeout=5, overview_retries=2)
        saved = settings.model_copy(update={"usenet": usenet, "search_window": window})
        ConfigStore(data_dir, secret_key).save(saved)
        return build_indexer(
            client_factory,
            dataclasses.replace(service_options, search_runner=None),
            upstream,
            pusher,
            fake_search,
            worker=True,
        )

    return start


def manual(indexer: Indexer, **overrides: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "subject": NEEDLE,
        "title": "Fictive.Show.S01E01.1080p",
        "groups": [GROUP],
        "reference_password": "pw-fictif",
        "post_date": "25.12.2026",
        "post_timestamp": article_date(20_000),
    }
    fields.update(overrides)
    return launch(indexer, **fields)


def test_an_entry_is_searched_natively_and_its_nzb_is_sent_to_the_client(
    native_indexer: Callable[..., Indexer], pusher: FakePusher, fake_search: FakeSearch
) -> None:
    indexer = native_indexer()
    created = manual(indexer)
    done = indexer.wait_status(created["id"], "sent_to_client", "error")
    assert done["status"] == "sent_to_client"
    assert not fake_search.has_record  # the fake engine never ran
    request: AppendRequest = pusher.calls[0][1]
    assert summarize_nzb(request.nzb).segment_count == 40
    assert request.title == "Fictive.Show.S01E01.1080p"
    assert request.password is not None
    assert request.password.get_secret_value() == "pw-fictif"
    logs = indexer.client.get(f"/api/queue/{created['id']}/logs").json()["lines"]
    text = "\n".join(line["message"] for line in logs)
    assert "Post complete: 4 file(s), 40 segment(s)" in text
    for secret in (PASSWORD, "pw-fictif", NEEDLE):
        assert secret not in text


def test_an_entry_whose_post_is_not_there_fails_with_nzb_not_found(
    native_indexer: Callable[..., Indexer], pusher: FakePusher
) -> None:
    indexer = native_indexer()
    created = manual(indexer, subject="Another.Show.S09E09")
    done = indexer.wait_status(created["id"], "sent_to_client", "error")
    assert (done["status"], done["error_code"]) == ("error", "nzb_not_found")
    assert pusher.calls == []


def test_an_entry_with_refused_credentials_fails_with_search_failed(
    native_indexer: Callable[..., Indexer],
) -> None:
    indexer = native_indexer(password="wrong-password")
    created = manual(indexer)
    done = indexer.wait_status(created["id"], "sent_to_client", "error")
    assert (done["status"], done["error_code"]) == ("error", "search_failed")


def test_cancelling_an_entry_during_the_search_stops_the_native_run(
    native_indexer: Callable[..., Indexer], news: FakeNews, pusher: FakePusher
) -> None:
    news.delay = 0.5  # every header command is slow: the search lasts a few seconds
    indexer = native_indexer()
    created = manual(indexer)
    indexer.wait_status(created["id"], "searching")
    response = indexer.client.post(f"/api/queue/{created['id']}/cancel", headers=indexer.csrf)
    assert response.status_code == 200
    done = indexer.wait_status(created["id"], "cancelled")
    assert done["status"] == "cancelled"
    assert pusher.calls == []
