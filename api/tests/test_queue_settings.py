"""Settings section `queue` (history duration, ADR 0013)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config_store import ConfigStore
from app.settings_models import AppSettings, QueueUpdate, SettingsUpdate
from tests.db_support import raw_execute, raw_query

# --- model -----------------------------------------------------------------------------------


def test_the_history_lasts_30_days_by_default() -> None:
    assert AppSettings().queue.history_days == 30


def test_a_settings_document_without_queue_loads_with_the_default() -> None:
    assert AppSettings.model_validate({"usenet": {"host": "news.example.invalid"}}).queue == (
        AppSettings().queue
    )


@pytest.mark.parametrize("days", [1, 30, 365])
def test_history_days_within_1_to_365_are_accepted(days: int) -> None:
    assert QueueUpdate(history_days=days).history_days == days


@pytest.mark.parametrize("days", [0, -1, 366, 10_000])
def test_history_days_outside_1_to_365_are_refused(days: int) -> None:
    with pytest.raises(ValueError):
        QueueUpdate(history_days=days)


@pytest.mark.parametrize("days", ["30", 30.5, True, None])
def test_history_days_must_be_a_whole_number(days: object) -> None:
    with pytest.raises(ValueError):
        QueueUpdate(history_days=days)


def test_an_unknown_queue_field_is_refused() -> None:
    with pytest.raises(ValueError):
        QueueUpdate.model_validate({"history_days": 5, "extra": 1})


# --- storage ---------------------------------------------------------------------------------


def test_the_value_survives_a_new_store(tmp_path: Path, secret_key: str) -> None:
    ConfigStore(tmp_path / "d", secret_key).update(
        SettingsUpdate(queue=QueueUpdate(history_days=7))
    )
    assert ConfigStore(tmp_path / "d", secret_key).load().queue.history_days == 7


def test_a_database_saved_before_the_section_existed_reads_the_default(
    tmp_path: Path, secret_key: str
) -> None:
    store = ConfigStore(tmp_path / "d", secret_key)
    store.update(SettingsUpdate(queue=QueueUpdate(history_days=7)))
    raw_execute(tmp_path / "d", "DELETE FROM app_settings WHERE section = 'queue'")
    assert store.load().queue.history_days == 30


def test_the_value_is_stored_in_clear_as_a_non_secret(tmp_path: Path, secret_key: str) -> None:
    ConfigStore(tmp_path / "d", secret_key).update(
        SettingsUpdate(queue=QueueUpdate(history_days=7))
    )
    rows = raw_query(
        tmp_path / "d",
        "SELECT value, is_secret FROM app_settings WHERE section = 'queue' AND key = 'history_days'",
    )
    assert [tuple(r) for r in rows] == [("7", 0)]


def test_another_section_update_keeps_the_history_days(tmp_path: Path, secret_key: str) -> None:
    store = ConfigStore(tmp_path / "d", secret_key)
    store.update(SettingsUpdate(queue=QueueUpdate(history_days=7)))
    store.update(SettingsUpdate.model_validate({"indexer": {"rss_cache_seconds": 60}}))
    assert store.load().queue.history_days == 7


# --- routes ----------------------------------------------------------------------------------


def test_the_public_view_shows_the_default(client: TestClient, csrf: dict[str, str]) -> None:
    assert client.get("/api/settings").json()["queue"] == {"history_days": 30}


def test_the_value_is_updated_through_put(client: TestClient, csrf: dict[str, str]) -> None:
    response = client.put("/api/settings", json={"queue": {"history_days": 90}}, headers=csrf)
    assert response.json()["queue"] == {"history_days": 90}
    assert client.get("/api/settings").json()["queue"] == {"history_days": 90}


@pytest.mark.parametrize("days", [0, 366, "abc", 1.5])
def test_an_invalid_value_is_a_422_that_changes_nothing(
    client: TestClient, csrf: dict[str, str], days: object
) -> None:
    client.put("/api/settings", json={"queue": {"history_days": 90}}, headers=csrf)
    response = client.put("/api/settings", json={"queue": {"history_days": days}}, headers=csrf)
    assert response.status_code == 422
    assert client.get("/api/settings").json()["queue"] == {"history_days": 90}


def test_an_invalid_value_is_not_echoed(client: TestClient, csrf: dict[str, str]) -> None:
    response = client.put(
        "/api/settings", json={"queue": {"history_days": "ECHO-FICTIF"}}, headers=csrf
    )
    assert "ECHO-FICTIF" not in response.text
