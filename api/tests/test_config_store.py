"""Encrypted settings store."""

import sqlite3
import stat
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app.config_store import (
    ConfigStore,
    ConfigStoreError,
    ConfigUnreadableError,
    SecretKeyInvalidError,
    SecretKeyMissingError,
)
from app.db import Database, StorageError, io_failure_message
from app.settings_models import (
    AppSettings,
    NzbgetUpdate,
    SettingsUpdate,
    UsenetSettings,
    UsenetUpdate,
)
from tests.db_support import disk_bytes, raw_execute

USENET_SECRET = "usenet-secret-fictif-123"
NZBGET_SECRET = "nzbget-secret-fictif-456"


@pytest.fixture
def key() -> str:
    return Fernet.generate_key().decode()


@pytest.fixture
def store(tmp_path: Path, key: str) -> ConfigStore:
    return ConfigStore(tmp_path / "data", key)


def _full_settings() -> AppSettings:
    return AppSettings(
        usenet=UsenetSettings(
            host="news.example.invalid", username="u-fictif", password=SecretStr(USENET_SECRET)
        )
    )


def test_empty_database_returns_the_defaults(store: ConfigStore) -> None:
    assert store.load() == AppSettings()


def test_round_trip(store: ConfigStore, tmp_path: Path, key: str) -> None:
    settings = _full_settings()
    store.save(settings)
    reopened = ConfigStore(tmp_path / "data", key)
    loaded = reopened.load()
    assert loaded == settings
    assert loaded.usenet.password is not None
    assert loaded.usenet.password.get_secret_value() == USENET_SECRET


def test_secrets_are_encrypted_at_rest_in_the_database(store: ConfigStore) -> None:
    store.update(
        SettingsUpdate(
            usenet=UsenetUpdate(host="news.example.invalid", password=SecretStr(USENET_SECRET)),
            nzbget=NzbgetUpdate(password=SecretStr(NZBGET_SECRET)),
        )
    )
    content = disk_bytes(store.path.parent)
    assert USENET_SECRET.encode() not in content
    assert NZBGET_SECRET.encode() not in content


def test_file_mode_is_0600_and_directory_0700(store: ConfigStore) -> None:
    store.save(_full_settings())
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
    assert stat.S_IMODE(store.path.parent.stat().st_mode) == 0o700


def test_existing_loose_directory_is_tightened(tmp_path: Path, key: str) -> None:
    data = tmp_path / "data"
    data.mkdir(mode=0o755)
    data.chmod(0o755)
    ConfigStore(data, key).save(AppSettings())
    assert stat.S_IMODE(data.stat().st_mode) == 0o700


def test_the_data_directory_only_holds_the_database_files(store: ConfigStore) -> None:
    store.save(_full_settings())
    store.save(AppSettings())
    names = {p.name for p in store.path.parent.iterdir()}
    assert names <= {"monkarr.db", "monkarr.db-wal", "monkarr.db-shm"}


def test_failed_write_rolls_back_and_keeps_the_previous_settings(
    store: ConfigStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.save(_full_settings())
    original = ConfigStore._store

    def half_then_fail(self: ConfigStore, conn: sqlite3.Connection, settings: AppSettings) -> None:
        original(self, conn, settings)
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(ConfigStore, "_store", half_then_fail)
    with pytest.raises(sqlite3.OperationalError):
        store.save(AppSettings())
    monkeypatch.undo()
    assert store.load() == _full_settings()


def test_wrong_key_gives_a_clear_error(store: ConfigStore, tmp_path: Path) -> None:
    store.save(_full_settings())
    other = ConfigStore(tmp_path / "data", Fernet.generate_key().decode())
    with pytest.raises(ConfigUnreadableError, match="MONKARR_SECRET_KEY"):
        other.load()


def test_tampered_secret_is_refused(store: ConfigStore) -> None:
    store.save(_full_settings())
    raw_execute(store.path.parent, "UPDATE app_settings SET value = 'garbage' WHERE is_secret = 1")
    with pytest.raises(ConfigUnreadableError):
        store.load()


@pytest.mark.parametrize("missing", [None, "", "   "])
def test_missing_key_is_a_clear_error(tmp_path: Path, missing: str | None) -> None:
    with pytest.raises(SecretKeyMissingError, match="MONKARR_SECRET_KEY"):
        ConfigStore(tmp_path, missing)


@pytest.mark.parametrize("bad", ["REPLACE_WITH_GENERATED_SECRET_KEY", "not-base64!!", "é" * 44])
def test_invalid_key_is_a_clear_error_that_does_not_echo_it(tmp_path: Path, bad: str) -> None:
    with pytest.raises(SecretKeyInvalidError) as excinfo:
        ConfigStore(tmp_path, bad)
    assert bad not in str(excinfo.value)


def test_from_env_reads_key_and_data_dir(tmp_path: Path, key: str) -> None:
    store = ConfigStore.from_env(
        {"MONKARR_DATA_DIR": str(tmp_path / "d"), "MONKARR_SECRET_KEY": key}
    )
    store.save(AppSettings())
    assert (tmp_path / "d" / "monkarr.db").exists()


def test_from_env_without_key_fails(tmp_path: Path) -> None:
    with pytest.raises(SecretKeyMissingError):
        ConfigStore.from_env({"MONKARR_DATA_DIR": str(tmp_path)})


def test_no_key_is_ever_generated_implicitly(tmp_path: Path) -> None:
    with pytest.raises(SecretKeyMissingError):
        ConfigStore.from_env({"MONKARR_DATA_DIR": str(tmp_path)})
    assert list(tmp_path.iterdir()) == []


def test_update_without_password_keeps_the_stored_secret(store: ConfigStore) -> None:
    store.save(_full_settings())
    store.update(SettingsUpdate(usenet=UsenetUpdate(connections=7)))
    loaded = store.load()
    assert loaded.usenet.connections == 7
    assert loaded.usenet.password is not None
    assert loaded.usenet.password.get_secret_value() == USENET_SECRET


def test_update_replaces_then_clears_the_secret(store: ConfigStore) -> None:
    store.save(_full_settings())
    store.update(SettingsUpdate(usenet=UsenetUpdate(password=SecretStr("replaced-fictif"))))
    password = store.load().usenet.password
    assert password is not None
    assert password.get_secret_value() == "replaced-fictif"
    store.update(SettingsUpdate(usenet=UsenetUpdate(clear_password=True)))
    assert store.load().usenet.password is None


def test_public_view_from_store_has_no_secret_value(store: ConfigStore) -> None:
    store.save(_full_settings())
    public = store.public_view()
    assert public.usenet.password.configured is True
    assert USENET_SECRET not in public.model_dump_json()


def _refuse_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate a data directory owned by another user (EACCES on every write)."""

    def denied(self: Database) -> None:
        raise StorageError(
            io_failure_message("write", self.path, PermissionError(13, "Permission denied"))
        )

    monkeypatch.setattr(Database, "transaction", denied)


def test_admin_write_error_names_file_and_reason(
    store: ConfigStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _refuse_writes(monkeypatch)
    with pytest.raises(ConfigStoreError) as caught:
        store.save_admin_hash("$argon2id$fictional")
    assert str(store.path) in str(caught.value)
    assert "Permission denied" in str(caught.value)


def test_permission_error_points_to_puid_pgid(
    store: ConfigStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _refuse_writes(monkeypatch)
    with pytest.raises(ConfigStoreError) as caught:
        store.save(AppSettings())
    assert "PUID/PGID" in str(caught.value)


def test_other_io_error_has_no_ownership_hint(
    store: ConfigStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(self: Database) -> None:
        raise StorageError(
            io_failure_message("write", self.path, OSError(28, "No space left on device"))
        )

    monkeypatch.setattr(Database, "transaction", full)
    with pytest.raises(ConfigStoreError) as caught:
        store.save(AppSettings())
    assert "No space left on device" in str(caught.value)
    assert "PUID/PGID" not in str(caught.value)


def test_store_error_never_contains_settings_data(
    store: ConfigStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _refuse_writes(monkeypatch)
    with pytest.raises(ConfigStoreError) as caught:
        store.save(_full_settings())
    for secret in (USENET_SECRET, NZBGET_SECRET):
        assert secret not in str(caught.value)
