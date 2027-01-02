"""API profiles through the API (ADR 0023): the setting, the test result and the entry logs."""

from typing import Any

import pytest
from pydantic import SecretStr

from app.services import ServiceOptions
from app.settings_models import AppSettings, SabnzbdSettings
from tests.conftest import FakeSearch
from tests.nzbget_fakes import FakeNzbget
from tests.queue_support import Factory, FakePusher, Indexer, Upstream, build_indexer, launch
from tests.sabnzbd_fakes import API_KEY, FakeSabnzbd

SETTINGS = "/api/settings"


@pytest.fixture
def nzbget() -> FakeNzbget:
    return FakeNzbget()


@pytest.fixture
def both_settings(settings: AppSettings) -> AppSettings:
    """NZBGet active (the fictitious settings) and SABnzbd configured too."""
    settings.sabnzbd = SabnzbdSettings(api_key=SecretStr(API_KEY))
    return settings


@pytest.fixture
def indexer(
    client_factory: Factory,
    service_options: ServiceOptions,
    upstream: Upstream,
    pusher: FakePusher,
    both_settings: AppSettings,
    stored_settings: AppSettings,
    fake_search: FakeSearch,
    nzbget: FakeNzbget,
) -> Indexer:
    service_options.download_poll_seconds = 3600.0  # no monitor read during the tests
    return build_indexer(
        client_factory,
        service_options,
        upstream,
        pusher,
        fake_search,
        worker=True,
        nzbget=nzbget,
        sabnzbd=FakeSabnzbd(),
    )


def _put(indexer: Indexer, body: dict[str, Any]) -> Any:
    return indexer.client.put(SETTINGS, json=body, headers=indexer.csrf)


# --- the setting ----------------------------------------------------------------------------------


def test_both_clients_follow_the_version_by_default(indexer: Indexer) -> None:
    body = indexer.client.get(SETTINGS).json()
    assert (body["nzbget"]["api_profile"], body["sabnzbd"]["api_profile"]) == ("auto", "auto")


@pytest.mark.parametrize(
    ("section", "profile"), [("nzbget", "nzbget-26"), ("sabnzbd", "sabnzbd-5")]
)
def test_a_profile_can_be_forced_and_back_to_auto(
    indexer: Indexer, section: str, profile: str
) -> None:
    assert (
        _put(indexer, {section: {"api_profile": profile}}).json()[section]["api_profile"] == profile
    )
    assert (
        _put(indexer, {section: {"api_profile": "auto"}}).json()[section]["api_profile"] == "auto"
    )


@pytest.mark.parametrize(
    ("section", "value"),
    [("nzbget", "sabnzbd-5"), ("nzbget", "nzbget-99"), ("sabnzbd", "PROFIL-FICTIF")],
)
def test_an_unknown_profile_is_refused_without_echo(
    indexer: Indexer, section: str, value: str
) -> None:
    response = _put(indexer, {section: {"api_profile": value}})
    assert response.status_code == 422
    assert value not in response.text
    assert indexer.client.get(SETTINGS).json()[section]["api_profile"] == "auto"


def test_another_update_keeps_the_forced_profile(indexer: Indexer) -> None:
    _put(indexer, {"nzbget": {"api_profile": "nzbget-26"}})
    assert _put(indexer, {"nzbget": {"port": 6790}}).json()["nzbget"]["api_profile"] == "nzbget-26"


# --- the connection test ------------------------------------------------------------------------


def test_the_sabnzbd_test_gives_the_profile_and_the_status(indexer: Indexer) -> None:
    body = indexer.client.post("/api/settings/sabnzbd/test", headers=indexer.csrf).json()
    assert (body["version"], body["api_profile"], body["version_status"]) == (
        "5.2.1",
        "sabnzbd-5",
        "tested",
    )


def test_a_failed_test_is_undetected(indexer: Indexer) -> None:
    _put(indexer, {"sabnzbd": {"clear_api_key": True}})
    body = indexer.client.post("/api/settings/sabnzbd/test", headers=indexer.csrf).json()
    assert (body["ok"], body["api_profile"], body["version_status"]) == (
        False,
        "sabnzbd-5",
        "undetected",
    )


# --- the entry logs -----------------------------------------------------------------------------


def _log(indexer: Indexer, item_id: int) -> list[str]:
    return [
        line["message"] for line in indexer.client.get(f"/api/queue/{item_id}/logs").json()["lines"]
    ]


def test_a_send_to_an_untested_version_is_logged(indexer: Indexer, nzbget: FakeNzbget) -> None:
    nzbget.version = "26.4"
    item_id = launch(indexer)["id"]
    indexer.wait_status(item_id, "sent_to_client")
    assert "NZBGet 26.4: version not tested, API profile NZBGet 26.x used" in _log(indexer, item_id)


def test_a_send_to_a_tested_version_logs_no_warning(indexer: Indexer, nzbget: FakeNzbget) -> None:
    item_id = launch(indexer)["id"]
    indexer.wait_status(item_id, "sent_to_client")
    assert not any("API profile" in line for line in _log(indexer, item_id))
