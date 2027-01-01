"""The queue with SABnzbd as the active download client (ADR 0022), end to end through the API.

Fake nzb-monkey-go binary, fake NZBGet pusher and fake SABnzbd transport: no real network.
"""

import base64
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.config_store import ConfigStore
from app.services import ServiceOptions, Services
from app.settings_models import AppSettings, DownloadClientSettings, SabnzbdSettings
from tests.conftest import FakeBinary
from tests.db_support import raw_execute, raw_query
from tests.queue_support import (
    Factory,
    FakePusher,
    Indexer,
    Upstream,
    build_indexer,
    call_in_app,
    launch,
    manual_payload,
)
from tests.sabnzbd_fakes import API_KEY, NZO_ID, FakeSabnzbd, history_slot, queue_slot

NZB = b'<?xml version="1.0"?><nzb xmlns="http://www.newzbin.com/DTD/2003/nzb"><file poster="p" date="1768000000" subject="s"><groups><group>alt.binaries.example</group></groups><segments><segment bytes="10" number="1">a@example.invalid</segment></segments></file></nzb>'


@pytest.fixture
def sabnzbd() -> FakeSabnzbd:
    return FakeSabnzbd(queue=[queue_slot()])


@pytest.fixture
def sab_settings(settings: AppSettings) -> AppSettings:
    """The fictitious settings with SABnzbd active (NZBGet stays configured)."""
    settings.download_client = DownloadClientSettings(active="sabnzbd")
    settings.sabnzbd = SabnzbdSettings(api_key=SecretStr(API_KEY))
    return settings


def _indexer(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    fake_binary: FakeBinary,
    sabnzbd: FakeSabnzbd,
) -> Indexer:
    service_options.download_poll_seconds = 3600.0  # the tests poll by hand
    return build_indexer(
        client_factory,
        service_options,
        upstream,
        pusher,
        fake_binary,
        worker=True,
        sabnzbd=sabnzbd,
    )


@pytest.fixture
def indexer(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    sab_settings: AppSettings,
    stored_settings: AppSettings,
    fake_binary: FakeBinary,
    sabnzbd: FakeSabnzbd,
) -> Indexer:
    return _indexer(client_factory, service_options, upstream, pusher, fake_binary, sabnzbd)


def _services(indexer: Indexer) -> Services:
    services: Services = indexer.client.app.state.services  # type: ignore[attr-defined]
    return services


def _sent(indexer: Indexer) -> dict[str, Any]:
    return indexer.wait_status(launch(indexer)["id"], "sent_to_client")


def _poll(indexer: Indexer) -> int:
    updated: int = call_in_app(indexer, _services(indexer).download_monitor.poll_once)
    return updated


def _activate(indexer: Indexer, client: str) -> None:
    response = indexer.client.put(
        "/api/settings", json={"download_client": {"active": client}}, headers=indexer.csrf
    )
    assert response.status_code == 200, response.text


# --- send ---------------------------------------------------------------------------------------


def test_the_found_nzb_goes_to_sabnzbd_not_nzbget(indexer: Indexer, sabnzbd: FakeSabnzbd) -> None:
    _sent(indexer)
    assert (sabnzbd.modes.count("addfile"), len(indexer.pusher.calls)) == (1, 0)


def test_the_entry_records_sabnzbd_and_its_nzo_id(indexer: Indexer) -> None:
    sent = _sent(indexer)
    assert (sent["download_client"], sent["download_id"]) == ("sabnzbd", NZO_ID)


def test_sabnzbd_receives_the_release_category_and_password(
    indexer: Indexer, sabnzbd: FakeSabnzbd
) -> None:
    _sent(indexer)
    params = sabnzbd.params_of("addfile")[0]
    assert (params["nzbname"], params["cat"], params["password"]) == (
        "T-FICTIF",
        "tv",
        "MDP-FICTIF",
    )


def test_the_log_names_sabnzbd(indexer: Indexer) -> None:
    sent = _sent(indexer)
    lines = indexer.client.get(f"/api/queue/{sent['id']}/logs").json()["lines"]
    assert f"Sent to SABnzbd (id {NZO_ID})" in [line["message"] for line in lines]


def test_a_refused_nzb_is_client_failed(indexer: Indexer, sabnzbd: FakeSabnzbd) -> None:
    sabnzbd.add_reply = {"status": False, "nzo_ids": []}
    failed = indexer.wait_status(launch(indexer)["id"], "error")
    assert (failed["error_code"], failed["download_client"]) == ("client_failed", None)


def test_an_nzb_file_entry_is_sent_to_sabnzbd(indexer: Indexer, sabnzbd: FakeSabnzbd) -> None:
    body = {
        "nzb": base64.b64encode(NZB).decode(),
        "filename": "Serie.Fictive.S01E02.nzb",
        "title": "Serie.Fictive.S01E02",
        "category_target": "sonarr",
    }
    created = indexer.client.post("/api/queue/nzb", json=body, headers=indexer.csrf).json()
    sent = indexer.wait_status(created["id"], "sent_to_client")
    added = next(call for call in sabnzbd.calls if call.mode == "addfile")
    assert (sent["download_client"], added.file) == (
        "sabnzbd",
        ("Serie.Fictive.S01E02.nzb", NZB),
    )


# --- configuration ------------------------------------------------------------------------------


@pytest.fixture
def keyless(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    settings: AppSettings,
    data_dir: Path,
    secret_key: str,
    fake_binary: FakeBinary,
    sabnzbd: FakeSabnzbd,
) -> Indexer:
    """SABnzbd active but without its API key."""
    settings.download_client = DownloadClientSettings(active="sabnzbd")
    ConfigStore(data_dir, secret_key).save(settings)
    return _indexer(client_factory, service_options, upstream, pusher, fake_binary, sabnzbd)


def test_a_search_is_refused_while_the_active_client_is_not_configured(keyless: Indexer) -> None:
    response = keyless.client.post("/api/queue", json=manual_payload(), headers=keyless.csrf)
    assert (response.status_code, response.json()["error"]["code"]) == (
        409,
        "client_not_configured",
    )


def test_the_refusal_names_the_active_client(keyless: Indexer) -> None:
    response = keyless.client.post("/api/queue", json=manual_payload(), headers=keyless.csrf)
    assert "SABnzbd" in response.json()["error"]["message"]


def test_an_rss_grab_without_the_client_settings_fails_before_any_send(
    keyless: Indexer, sabnzbd: FakeSabnzbd
) -> None:
    keyless.add_feed()
    item_id = next(iter(keyless.item_ids(q="S01E02").values()))
    keyless.trigger(item_id)
    failed = keyless.wait_status(item_id, "error")
    assert (failed["error_code"], sabnzbd.calls) == ("client_not_configured", [])


# --- progress, monitor, stop --------------------------------------------------------------------


def test_the_progress_is_read_from_sabnzbd(indexer: Indexer) -> None:
    sent = _sent(indexer)
    body = indexer.client.get(f"/api/queue/{sent['id']}/download").json()
    assert (body["client"], body["download_id"], body["phase"]) == (
        "sabnzbd",
        NZO_ID,
        "downloading",
    )


def test_the_monitor_settles_a_completed_sabnzbd_job(
    indexer: Indexer, sabnzbd: FakeSabnzbd
) -> None:
    sent = _sent(indexer)
    sabnzbd.queue = []
    sabnzbd.history = [history_slot(status="Completed")]
    _poll(indexer)
    shown = indexer.queue_item(sent["id"])
    assert (shown["download_phase"], shown["download_final_status"]) == ("completed", "Completed")


def test_a_job_sabnzbd_forgot_is_gone(indexer: Indexer, sabnzbd: FakeSabnzbd) -> None:
    sent = _sent(indexer)
    sabnzbd.queue = []
    _poll(indexer)
    assert indexer.queue_item(sent["id"])["download_gone"] is True


def test_stop_deletes_the_job_in_sabnzbd(indexer: Indexer, sabnzbd: FakeSabnzbd) -> None:
    sent = _sent(indexer)
    response = indexer.client.post(f"/api/queue/{sent['id']}/cancel", headers=indexer.csrf)
    assert (response.status_code, response.json()["status"]) == (200, "cancelled")
    assert sabnzbd.params_of("queue")[-1] == {
        "mode": "queue",
        "name": "delete",
        "value": NZO_ID,
        "del_files": "1",
    }


def test_stop_during_post_processing_aborts_it(indexer: Indexer, sabnzbd: FakeSabnzbd) -> None:
    sent = _sent(indexer)
    sabnzbd.queue = []
    sabnzbd.history = [history_slot(status="Extracting")]
    indexer.client.post(f"/api/queue/{sent['id']}/cancel", headers=indexer.csrf)
    assert sabnzbd.params_of("cancel_pp") == [{"mode": "cancel_pp", "value": NZO_ID}]


def test_a_sabnzbd_entry_cannot_be_forced(indexer: Indexer, data_dir: Path) -> None:
    sent = _sent(indexer)
    raw_execute(
        data_dir,
        "UPDATE rss_items SET download_phase = 'deleted', download_final_status = 'DELETED/COPY'"
        " WHERE id = ?",
        (sent["id"],),
    )
    response = indexer.client.post(f"/api/queue/{sent['id']}/redownload", headers=indexer.csrf)
    assert (response.status_code, response.json()["error"]["code"]) == (
        409,
        "queue_item_not_redownloadable",
    )


# --- switching the active client ----------------------------------------------------------------


def test_after_a_switch_new_entries_go_to_the_new_client(
    indexer: Indexer, sabnzbd: FakeSabnzbd
) -> None:
    _activate(indexer, "nzbget")
    sent = _sent(indexer)
    assert (sent["download_client"], len(indexer.pusher.calls), sabnzbd.modes) == (
        "nzbget",
        1,
        [],
    )


def test_an_entry_sent_before_a_switch_is_still_followed_in_its_client(
    indexer: Indexer, sabnzbd: FakeSabnzbd
) -> None:
    sent = _sent(indexer)
    _activate(indexer, "nzbget")
    sabnzbd.queue = [queue_slot(status="Paused")]
    _poll(indexer)
    assert indexer.queue_item(sent["id"])["download_phase"] == "paused"


def test_an_entry_sent_before_a_switch_is_stopped_in_its_client(
    indexer: Indexer, sabnzbd: FakeSabnzbd
) -> None:
    sent = _sent(indexer)
    _activate(indexer, "nzbget")
    indexer.client.post(f"/api/queue/{sent['id']}/cancel", headers=indexer.csrf)
    assert sabnzbd.params_of("queue")[-1]["name"] == "delete"


def test_the_stored_client_is_kept_in_the_database(indexer: Indexer, data_dir: Path) -> None:
    sent = _sent(indexer)
    rows = raw_query(
        data_dir, "SELECT download_client, download_id FROM rss_items WHERE id = ?", (sent["id"],)
    )
    assert tuple(rows[0]) == ("sabnzbd", NZO_ID)


# --- settings test route ------------------------------------------------------------------------


def test_the_sabnzbd_test_route_checks_the_saved_settings(
    indexer: Indexer, sabnzbd: FakeSabnzbd
) -> None:
    body = indexer.client.post("/api/settings/sabnzbd/test", headers=indexer.csrf).json()
    assert (body["ok"], body["version"], sabnzbd.modes) == (True, "5.2.1", ["version", "get_cats"])
