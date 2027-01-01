"""GET /api/queue/{id}/download: progress of a sent NZB (fake NZBGet transport, ADR 0013)."""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.config_store import ConfigStore
from app.download_service import CACHE_SECONDS
from app.services import ServiceOptions
from app.settings_models import AppSettings
from tests.api_support import ADMIN_PASSWORD, FakeClock
from tests.conftest import NZBGET_PASSWORD, REFERENCE_PASSWORD, FakeBinary
from tests.net_fakes import FakeHttpServer
from tests.nzbget_fakes import FakeNzbget, history_item, queue_item
from tests.queue_support import (
    Factory,
    FakePusher,
    Indexer,
    Upstream,
    build_indexer,
    launch,
)

NOW = datetime(2026, 1, 12, 21, 0, tzinfo=UTC)
NZBGET_ID = 41  # what the fake NZBGet pusher answers
DOWNLOAD_ID = str(NZBGET_ID)  # the id as the API gives it (text, ADR 0022)
PROGRESS_KEYS = {
    "client", "download_id", "phase", "client_status", "total_bytes", "downloaded_bytes", "remaining_bytes",
    "percent", "download_rate_bps", "eta_seconds", "health_permille", "post_stage",
    "post_stage_progress_permille", "post_info", "final_status", "messages", "checked_at", "saved",
}  # fmt: skip


@pytest.fixture
def nzbget(service_options: ServiceOptions) -> FakeNzbget:
    fake = FakeNzbget(queue=[queue_item(NZBGET_ID)])
    service_options.now = lambda: NOW
    return fake


@pytest.fixture
def indexer(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    stored_settings: AppSettings,
    fake_binary: FakeBinary,
    nzbget: FakeNzbget,
) -> Indexer:
    return build_indexer(
        client_factory, service_options, upstream, pusher, fake_binary, worker=True, nzbget=nzbget
    )


def _sent(indexer: Indexer) -> int:
    item_id: int = launch(indexer)["id"]
    indexer.wait_status(item_id, "sent_to_client")
    return item_id


def _url(item_id: int | str) -> str:
    return f"/api/queue/{item_id}/download"


# --- contract ---------------------------------------------------------------------------------


def test_the_progress_has_exactly_the_contract_shape(indexer: Indexer) -> None:
    response = indexer.client.get(_url(_sent(indexer)))
    assert response.status_code == 200
    assert set(response.json()) == PROGRESS_KEYS


def test_the_progress_values_of_a_downloading_nzb(indexer: Indexer, nzbget: FakeNzbget) -> None:
    nzbget.queue = [queue_item(NZBGET_ID, FileSizeLo=10_000, RemainingSizeLo=2_500, Health=990)]
    nzbget.status = {"DownloadRateLo": 500}
    body = indexer.client.get(_url(_sent(indexer))).json()
    assert body["download_id"] == DOWNLOAD_ID
    assert (body["phase"], body["client_status"]) == ("downloading", "DOWNLOADING")
    assert (body["total_bytes"], body["remaining_bytes"]) == (10_000, 2_500)
    assert (body["percent"], body["download_rate_bps"], body["eta_seconds"]) == (75.0, 500, 5)
    assert (body["health_permille"], body["final_status"], body["messages"]) == (990, None, [])
    assert body["checked_at"] == "2026-01-12T21:00:00Z"


def test_a_finished_download_comes_from_the_history(indexer: Indexer, nzbget: FakeNzbget) -> None:
    nzbget.queue = []
    nzbget.history = [history_item(NZBGET_ID, "SUCCESS/UNPACK")]
    body = indexer.client.get(_url(_sent(indexer))).json()
    assert (body["phase"], body["final_status"], body["percent"]) == (
        "completed",
        "SUCCESS/UNPACK",
        100.0,
    )


def test_messages_are_returned_in_the_contract_shape(indexer: Indexer, nzbget: FakeNzbget) -> None:
    nzbget.queue = [queue_item(NZBGET_ID, Status="PAUSED", MessageCount=1)]
    nzbget.log = [{"ID": 1, "Kind": "ERROR", "Time": 1_768_000_000, "Text": "boom"}]
    body = indexer.client.get(_url(_sent(indexer))).json()
    assert body["messages"] == [{"kind": "error", "time": "2026-01-09T23:06:40Z", "text": "boom"}]


def test_the_rpc_calls_use_the_nzbid_of_the_send_and_the_saved_settings(
    indexer: Indexer, nzbget: FakeNzbget
) -> None:
    nzbget.queue = []
    nzbget.history = [history_item(NZBGET_ID, "FAILURE/PAR", MessageCount=1)]
    item_id = _sent(indexer)
    indexer.client.get(_url(item_id))
    assert nzbget.calls == [
        ("version", []),  # read before the send, for the API profile (ADR 0024)
        ("listgroups", [0]),
        ("history", [False]),
        ("loadlog", [NZBGET_ID, 0, 50]),
    ]
    assert nzbget.settings_seen[0].username == "nzbget-user-fictif"


# --- access -----------------------------------------------------------------------------------


def test_the_progress_needs_a_session(indexer: Indexer) -> None:
    item_id = _sent(indexer)
    indexer.client.cookies.clear()
    assert indexer.client.get(_url(item_id)).status_code == 401


def test_an_unknown_entry_is_a_404(indexer: Indexer) -> None:
    response = indexer.client.get(_url(987654))
    assert (response.status_code, response.json()["error"]["code"]) == (404, "queue_item_not_found")


def test_an_entry_not_sent_yet_is_a_404_download_not_found(
    indexer: Indexer, nzbget: FakeNzbget
) -> None:
    indexer.binary.configure(no_nzb=True)
    item_id = launch(indexer)["id"]
    indexer.wait_status(item_id, "error")
    response = indexer.client.get(_url(item_id))
    assert (response.status_code, response.json()["error"]["code"]) == (404, "download_not_found")
    assert nzbget.calls == []


# --- errors -----------------------------------------------------------------------------------


@pytest.mark.parametrize("diagnostic", ["connection_refused", "auth_failed", "timeout"])
def test_an_unreachable_nzbget_is_a_502_with_the_diagnostic(
    indexer: Indexer, nzbget: FakeNzbget, diagnostic: str
) -> None:
    item_id = _sent(indexer)
    nzbget.failures = {"listgroups": diagnostic}  # type: ignore[dict-item]
    response = indexer.client.get(_url(item_id))
    assert response.status_code == 502
    error = response.json()["error"]
    assert error["code"] == "client_failed"
    assert error["details"] == {"diagnostic": diagnostic}


def test_a_failed_read_is_not_cached(indexer: Indexer, nzbget: FakeNzbget) -> None:
    item_id = _sent(indexer)
    nzbget.failures = {"listgroups": "timeout"}
    assert indexer.client.get(_url(item_id)).status_code == 502
    nzbget.failures = {}
    assert indexer.client.get(_url(item_id)).status_code == 200


# --- cache ------------------------------------------------------------------------------------


def test_two_reads_within_a_second_call_nzbget_once(indexer: Indexer, nzbget: FakeNzbget) -> None:
    item_id = _sent(indexer)
    first = indexer.client.get(_url(item_id))
    nzbget.queue = [queue_item(NZBGET_ID, Status="PAUSED")]
    second = indexer.client.get(_url(item_id))
    assert second.json() == first.json()
    assert nzbget.methods.count("listgroups") == 1


def test_a_read_after_the_cache_delay_asks_nzbget_again(
    indexer: Indexer, nzbget: FakeNzbget, clock: FakeClock
) -> None:
    item_id = _sent(indexer)
    indexer.client.get(_url(item_id))
    clock.advance(CACHE_SECONDS + 0.1)
    nzbget.queue = [queue_item(NZBGET_ID, Status="PAUSED")]
    assert indexer.client.get(_url(item_id)).json()["phase"] == "paused"
    assert nzbget.methods.count("listgroups") == 2


def test_the_cache_is_per_entry(indexer: Indexer, nzbget: FakeNzbget) -> None:
    first, second = _sent(indexer), _sent(indexer)
    indexer.client.get(_url(first))
    indexer.client.get(_url(second))
    assert nzbget.methods.count("listgroups") == 2


# --- secrets ----------------------------------------------------------------------------------


def test_no_credential_reaches_the_response_or_the_logs(
    indexer: Indexer, nzbget: FakeNzbget, clock: FakeClock, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    nzbget.queue = [queue_item(NZBGET_ID, Status="PAUSED", MessageCount=1)]
    nzbget.log = [{"ID": 1, "Kind": "ERROR", "Time": 1, "Text": f"x {NZBGET_PASSWORD}"}]
    item_id = _sent(indexer)
    texts = [indexer.client.get(_url(item_id)).text]
    nzbget.failures = {"listgroups": "auth_failed"}
    nzbget.queue = []
    clock.advance(CACHE_SECONDS + 0.1)
    texts.append(indexer.client.get(_url(item_id)).text)
    for secret in (NZBGET_PASSWORD, "nzbget-user-fictif", REFERENCE_PASSWORD, ADMIN_PASSWORD):
        assert all(secret not in text for text in texts)
        assert secret not in caplog.text


# --- end to end with the real transport -------------------------------------------------------


def test_the_real_transport_reads_the_progress_from_a_fake_server(
    client_factory: Factory,
    service_options: ServiceOptions,
    data_dir: Path,
    secret_key: str,
    settings: AppSettings,
    pusher: FakePusher,
    upstream: Upstream,
    fake_binary: FakeBinary,
) -> None:
    reply = {"version": "1.1", "id": 0, "result": [queue_item(NZBGET_ID, Status="PAUSED")]}
    server = FakeHttpServer(body=json.dumps(reply).encode()).start()
    try:
        saved = settings.model_copy(
            update={
                "nzbget": settings.nzbget.model_copy(
                    update={"host": "127.0.0.1", "port": server.port}
                )
            }
        )
        ConfigStore(data_dir, secret_key).save(saved)
        real = build_indexer(  # no injected transport: the real post_jsonrpc
            client_factory, service_options, upstream, pusher, fake_binary, worker=True
        )
        item_id = _sent(real)
        body = real.client.get(_url(item_id)).json()
    finally:
        server.stop()
    assert body["phase"] == "paused"
    request = next(r for r in server.requests if json.loads(r["body"])["method"] == "listgroups")
    assert request["path"] == "/jsonrpc"
    assert request["authorization"].startswith("Basic ")
    assert json.loads(request["body"])["params"] == [0]
