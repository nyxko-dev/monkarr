"""Settings of the download clients (ADR 0021): the active client and SABnzbd."""

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.config_store import ConfigStore
from app.settings_models import (
    AppSettings,
    DownloadClientSettings,
    SabnzbdSettings,
    SabnzbdUpdate,
    SettingsUpdate,
    apply_update,
    to_public,
)
from tests.db_support import disk_bytes

API_KEY = "sab-api-key-fictive-settings"
Factory = Callable[..., TestClient]


def _with_key() -> AppSettings:
    return AppSettings(sabnzbd=SabnzbdSettings(api_key=SecretStr(API_KEY)))


# --- models ------------------------------------------------------------------------------------


def test_nzbget_is_the_default_active_client() -> None:
    assert AppSettings().download_client.active == "nzbget"


def test_the_sabnzbd_defaults() -> None:
    sab = AppSettings().sabnzbd
    assert (sab.host, sab.port, sab.ssl, sab.url_base, sab.api_key) == (
        "sabnzbd",
        8080,
        False,
        "",
        None,
    )


def test_an_unknown_client_is_refused() -> None:
    with pytest.raises(ValidationError):
        DownloadClientSettings(active="deluge")


@pytest.mark.parametrize(
    ("value", "stored"),
    [("", ""), ("/sabnzbd", "/sabnzbd"), ("/sabnzbd/", "/sabnzbd"), ("/apps/sab-1", "/apps/sab-1")],
)
def test_a_url_base_path_is_accepted(value: str, stored: str) -> None:
    assert SabnzbdSettings(url_base=value).url_base == stored


@pytest.mark.parametrize(
    "value", ["sabnzbd", "/a/../b", "/sab?x=1", "/sab#x", "http://sab", "/sab nzbd", "//"]
)
def test_an_invalid_url_base_is_refused(value: str) -> None:
    with pytest.raises(ValidationError):
        SabnzbdSettings(url_base=value)


def test_the_api_key_never_shows_in_a_repr_or_a_dump() -> None:
    settings = _with_key()
    assert API_KEY not in repr(settings) and API_KEY not in settings.model_dump_json()


def test_the_public_view_only_says_the_api_key_is_configured() -> None:
    public = to_public(_with_key())
    assert public.sabnzbd.api_key.configured is True
    assert API_KEY not in public.model_dump_json()


def test_an_update_without_api_key_keeps_it() -> None:
    update = SettingsUpdate(sabnzbd=SabnzbdUpdate(host="sab.example.invalid"))
    updated = apply_update(_with_key(), update)
    assert updated.sabnzbd.api_key is not None
    assert updated.sabnzbd.api_key.get_secret_value() == API_KEY


def test_an_update_with_an_api_key_replaces_it() -> None:
    update = SettingsUpdate(sabnzbd=SabnzbdUpdate(api_key=SecretStr("nouvelle-cle-fictive")))
    updated = apply_update(_with_key(), update)
    assert updated.sabnzbd.api_key is not None
    assert updated.sabnzbd.api_key.get_secret_value() == "nouvelle-cle-fictive"


def test_clear_api_key_removes_it() -> None:
    updated = apply_update(_with_key(), SettingsUpdate(sabnzbd=SabnzbdUpdate(clear_api_key=True)))
    assert updated.sabnzbd.api_key is None


def test_an_api_key_and_clear_api_key_together_are_refused() -> None:
    with pytest.raises(ValidationError):
        SabnzbdUpdate(api_key=SecretStr("x"), clear_api_key=True)


def test_the_active_client_alone_can_be_changed() -> None:
    update = SettingsUpdate.model_validate({"download_client": {"active": "sabnzbd"}})
    updated = apply_update(_with_key(), update)
    assert (updated.download_client.active, updated.sabnzbd.host) == ("sabnzbd", "sabnzbd")


# --- storage and API ---------------------------------------------------------------------------


def test_the_api_key_is_stored_encrypted(data_dir: Path, secret_key: str) -> None:
    store = ConfigStore(data_dir, secret_key)
    store.save(_with_key())
    loaded = store.load().sabnzbd.api_key
    store.close()
    assert loaded is not None and loaded.get_secret_value() == API_KEY
    assert API_KEY.encode() not in disk_bytes(data_dir)


def test_the_api_saves_sabnzbd_and_never_echoes_the_key(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = {
        "download_client": {"active": "sabnzbd"},
        "sabnzbd": {"host": "sab.example.invalid", "url_base": "/sabnzbd", "api_key": API_KEY},
    }
    response = client.put("/api/settings", json=body, headers=csrf)
    assert response.status_code == 200
    assert API_KEY not in response.text
    shown = response.json()
    assert (shown["download_client"]["active"], shown["sabnzbd"]["api_key"]) == (
        "sabnzbd",
        {"configured": True},
    )


def test_an_invalid_url_base_is_a_422(client: TestClient, csrf: dict[str, str]) -> None:
    response = client.put("/api/settings", json={"sabnzbd": {"url_base": "../x"}}, headers=csrf)
    assert response.status_code == 422


def test_the_sabnzbd_test_without_a_key_says_not_configured(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = client.post("/api/settings/sabnzbd/test", headers=csrf).json()
    assert (body["ok"], body["diagnostic_code"]) == (False, "not_configured")
