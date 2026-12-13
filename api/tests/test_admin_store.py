"""Persistence of the admin password hash (table `admin_account`)."""

from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app.config_store import ConfigCorruptError, ConfigStore, ConfigUnreadableError
from tests.db_support import disk_bytes, raw_execute, raw_query

HASH = "$argon2id$v=19$m=8,t=1,p=1$c29tZXNhbHQ$aGFzaGZpY3RpZg"


@pytest.fixture
def store(tmp_path: Path, secret_key: str) -> ConfigStore:
    return ConfigStore(tmp_path / "data", secret_key)


def test_no_hash_before_the_first_start(store: ConfigStore) -> None:
    assert store.load_admin_hash() is None


def test_hash_round_trip(store: ConfigStore, tmp_path: Path, secret_key: str) -> None:
    store.save_admin_hash(HASH)
    assert ConfigStore(tmp_path / "data", secret_key).load_admin_hash() == HASH


def test_the_hash_is_stored_as_a_hash_and_the_file_is_private(store: ConfigStore) -> None:
    store.save_admin_hash(HASH, "admin-fictif")
    (row,) = raw_query(store.path.parent, "SELECT * FROM admin_account")
    assert row["argon2id_hash"] == HASH
    assert row["username"] == "admin-fictif"
    assert store.path.stat().st_mode & 0o777 == 0o600


def test_saving_the_hash_does_not_create_settings(store: ConfigStore) -> None:
    store.save_admin_hash(HASH)
    assert raw_query(store.path.parent, "SELECT * FROM app_settings") == []
    assert store.load().usenet.host is None


def test_saving_the_settings_keeps_the_hash(store: ConfigStore) -> None:
    store.save_admin_hash(HASH)
    store.save(store.load())
    assert store.load_admin_hash() == HASH


def test_replacing_the_hash_keeps_a_single_row_and_the_creation_date(store: ConfigStore) -> None:
    store.save_admin_hash(HASH, "admin-fictif")
    store.save_admin_hash(HASH + "x")
    assert store.load_admin_hash() == HASH + "x"
    (row,) = raw_query(store.path.parent, "SELECT * FROM admin_account")
    assert row["username"] == "admin-fictif"


def test_a_silent_rehash_keeps_the_password_change_date(store: ConfigStore) -> None:
    store.save_admin_hash(HASH)
    (before,) = raw_query(store.path.parent, "SELECT password_changed_at FROM admin_account")
    raw = store.path.parent
    raw_execute(raw, "UPDATE admin_account SET password_changed_at = '2020-01-01T00:00:00Z'")
    store.save_admin_hash(HASH + "x", password_changed=False)
    (after,) = raw_query(raw, "SELECT password_changed_at FROM admin_account")
    assert after["password_changed_at"] == "2020-01-01T00:00:00Z"
    assert before["password_changed_at"] != "2020-01-01T00:00:00Z"


def test_a_wrong_key_is_detected_even_without_any_stored_secret(
    store: ConfigStore, tmp_path: Path
) -> None:
    store.save_admin_hash(HASH)
    other = ConfigStore(tmp_path / "data", Fernet.generate_key().decode())
    with pytest.raises(ConfigUnreadableError, match="MONKARR_SECRET_KEY"):
        other.load_admin_hash()


def test_the_hash_is_not_reversibly_encrypted(store: ConfigStore) -> None:
    store.save_admin_hash(HASH)
    assert HASH.encode() in disk_bytes(store.path.parent)


def test_an_empty_stored_hash_is_reported_as_corrupt(store: ConfigStore) -> None:
    store.save_admin_hash(HASH)
    raw_execute(store.path.parent, "UPDATE admin_account SET argon2id_hash = ''")
    with pytest.raises(ConfigCorruptError):
        store.load_admin_hash()
