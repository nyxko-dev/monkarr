"""Settings and admin account in SQLite (ADR 0004): rows, encryption, key check."""

import json
import stat
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app.config_store import ConfigCorruptError, ConfigStore, ConfigUnreadableError
from app.settings_models import (
    AppSettings,
    IndexerUpdate,
    NzbgetSettings,
    SettingsUpdate,
    UsenetSettings,
    UsenetUpdate,
)
from tests.db_support import disk_bytes, raw_execute, raw_query

USENET_SECRET = "usenet-secret-fictif-123"
NZBGET_SECRET = "nzbget-secret-fictif-456"
HASH = "$argon2id$v=19$m=8,t=1,p=1$c29tZXNhbHQ$aGFzaGZpY3RpZg"


@pytest.fixture
def key() -> str:
    return Fernet.generate_key().decode()


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def store(data: Path, key: str) -> ConfigStore:
    return ConfigStore(data, key)


def _settings() -> AppSettings:
    return AppSettings(
        usenet=UsenetSettings(
            host="news.example.invalid", username="u-fictif", password=SecretStr(USENET_SECRET)
        ),
        nzbget=NzbgetSettings(password=SecretStr(NZBGET_SECRET)),
    )


# --- rows -----------------------------------------------------------------------------------


def test_secrets_are_encrypted_in_their_rows(store: ConfigStore, data: Path) -> None:
    store.save(_settings())
    rows = raw_query(data, "SELECT section, key, value, is_secret FROM app_settings")
    secrets = {(r["section"], r["key"]): r for r in rows if r["is_secret"]}
    assert set(secrets) == {("usenet", "password"), ("nzbget", "password")}
    for row in secrets.values():
        assert USENET_SECRET not in row["value"]
        assert NZBGET_SECRET not in row["value"]


def test_no_secret_is_readable_anywhere_on_disk(store: ConfigStore, data: Path) -> None:
    store.save(_settings())
    store.save_admin_hash(HASH)
    content = disk_bytes(data)
    assert USENET_SECRET.encode() not in content
    assert NZBGET_SECRET.encode() not in content


def test_non_secret_values_are_stored_readable(store: ConfigStore, data: Path) -> None:
    store.save(_settings())
    rows = raw_query(data, "SELECT value FROM app_settings WHERE section='usenet' AND key='host'")
    assert json.loads(rows[0]["value"]) == "news.example.invalid"
    flags = raw_query(data, "SELECT is_secret FROM app_settings WHERE key='host'")
    assert {r["is_secret"] for r in flags} == {0}


def test_a_cleared_secret_has_no_row(store: ConfigStore, data: Path) -> None:
    store.save(_settings())
    store.update(SettingsUpdate(usenet=UsenetUpdate(clear_password=True)))
    rows = raw_query(data, "SELECT 1 FROM app_settings WHERE section='usenet' AND key='password'")
    assert rows == []
    assert store.load().usenet.password is None


def test_settings_round_trip_through_a_new_store(store: ConfigStore, data: Path, key: str) -> None:
    store.save(_settings())
    assert ConfigStore(data, key).load() == _settings()


def test_a_partial_update_keeps_the_other_values_and_secrets(store: ConfigStore) -> None:
    store.save(_settings())
    store.update(SettingsUpdate(usenet=UsenetUpdate(connections=9)))
    loaded = store.load()
    assert loaded.usenet.connections == 9
    assert loaded.usenet.host == "news.example.invalid"
    assert loaded.usenet.password is not None
    assert loaded.usenet.password.get_secret_value() == USENET_SECRET
    assert loaded.nzbget.password is not None


def test_missing_sections_load_with_their_defaults(store: ConfigStore) -> None:
    store.update(SettingsUpdate(usenet=UsenetUpdate(host="news.example.invalid")))
    loaded = store.load()
    assert loaded.categories == AppSettings().categories
    assert loaded.indexer == AppSettings().indexer


def test_an_unknown_stored_key_is_reported_as_corrupt(store: ConfigStore, data: Path) -> None:
    store.save(_settings())
    raw_execute(
        data,
        "INSERT INTO app_settings (section, key, value, is_secret, updated_at)"
        " VALUES ('usenet', 'bogus', '1', 0, 'x')",
    )
    with pytest.raises(ConfigCorruptError):
        store.load()


def test_the_indexer_section_is_updated_partially(store: ConfigStore) -> None:
    store.update(
        SettingsUpdate(indexer=IndexerUpdate(public_url="https://monkarr.example.invalid/"))
    )
    store.update(SettingsUpdate(indexer=IndexerUpdate(rss_cache_seconds=600)))
    indexer = store.load().indexer
    assert (indexer.public_url, indexer.rss_cache_seconds) == (
        "https://monkarr.example.invalid",
        600,
    )


def test_the_database_file_and_directory_are_private(store: ConfigStore, data: Path) -> None:
    store.save(_settings())
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
    assert stat.S_IMODE(data.stat().st_mode) == 0o700


# --- wrong key ------------------------------------------------------------------------------


def test_a_wrong_key_fails_clearly_when_secrets_are_stored(store: ConfigStore, data: Path) -> None:
    store.save(_settings())
    with pytest.raises(ConfigUnreadableError, match="MONKARR_SECRET_KEY"):
        ConfigStore(data, Fernet.generate_key().decode()).load()


def test_a_wrong_key_fails_clearly_with_nothing_secret_stored(
    store: ConfigStore, data: Path
) -> None:
    store.save(AppSettings())
    with pytest.raises(ConfigUnreadableError, match="MONKARR_SECRET_KEY"):
        ConfigStore(data, Fernet.generate_key().decode()).load()
