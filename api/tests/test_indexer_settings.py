"""Settings section `indexer` and the API key (ADR 0012)."""

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api_key import ApiKeyService, hash_api_key, key_matches
from app.config_store import ConfigStore
from app.settings_models import AppSettings, IndexerSettings, IndexerUpdate, SettingsUpdate
from tests.db_support import disk_bytes, raw_query


@pytest.fixture
def keys(tmp_path: Path, secret_key: str) -> ApiKeyService:
    return ApiKeyService(ConfigStore(tmp_path / "d", secret_key))


# --- model ---------------------------------------------------------------------------------------


def test_indexer_defaults() -> None:
    indexer = AppSettings().indexer
    assert (indexer.api_key_hash, indexer.public_url, indexer.rss_cache_seconds) == (
        None,
        None,
        300,
    )


def test_a_settings_document_without_indexer_loads_with_the_defaults() -> None:
    assert AppSettings.model_validate({"usenet": {"host": "news.example.invalid"}}).indexer == (
        IndexerSettings()
    )


@pytest.mark.parametrize("seconds", [29, 86_401, 0, -5])
def test_rss_cache_outside_30_to_86400_is_refused(seconds: int) -> None:
    with pytest.raises(ValueError):
        IndexerUpdate(rss_cache_seconds=seconds)


@pytest.mark.parametrize("seconds", [30, 86_400])
def test_rss_cache_bounds_are_accepted(seconds: int) -> None:
    assert IndexerUpdate(rss_cache_seconds=seconds).rss_cache_seconds == seconds


@pytest.mark.parametrize("seconds", ["300", 300.5, True])
def test_rss_cache_must_be_a_whole_number(seconds: object) -> None:
    with pytest.raises(ValueError):
        IndexerUpdate(rss_cache_seconds=seconds)


@pytest.mark.parametrize(
    "url",
    [
        "ftp://monkarr.example.invalid",
        "monkarr.example.invalid",
        "https://monkarr.example.invalid/?a=1",
        "https://monkarr.example.invalid/#x",
        "https://user:pw@monkarr.example.invalid",
        "https:///nohost",
        "https://monkarr.example.invalid:99999",
        "https://monkarr .example.invalid",
        "",
    ],
)
def test_an_invalid_public_url_is_refused(url: str) -> None:
    with pytest.raises(ValueError):
        IndexerUpdate(public_url=url)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://monkarr.example.invalid", "https://monkarr.example.invalid"),
        ("http://192.0.2.10:8484/", "http://192.0.2.10:8484"),
        ("https://example.invalid/monkarr/", "https://example.invalid/monkarr"),
    ],
)
def test_a_valid_public_url_is_normalized(url: str, expected: str) -> None:
    assert IndexerUpdate(public_url=url).public_url == expected


# --- key -----------------------------------------------------------------------------------------


def test_a_rotated_key_verifies(keys: ApiKeyService) -> None:
    key = keys.rotate()
    assert keys.verify_api_key(key)


def test_a_wrong_key_does_not_verify(keys: ApiKeyService) -> None:
    keys.rotate()
    assert not keys.verify_api_key("pas-la-bonne-cle")


def test_without_a_configured_key_nothing_verifies(keys: ApiKeyService) -> None:
    assert not keys.verify_api_key("anything")
    assert not keys.verify_api_key("")
    assert not keys.verify_api_key(None)


def test_rotating_invalidates_the_previous_key(keys: ApiKeyService) -> None:
    old = keys.rotate()
    new = keys.rotate()
    assert not keys.verify_api_key(old)
    assert keys.verify_api_key(new)


def test_keys_are_long_random_url_safe_strings(keys: ApiKeyService) -> None:
    first, second = keys.rotate(), keys.rotate()
    assert first != second
    assert len(first) >= 40
    assert first.replace("-", "").replace("_", "").isalnum()


def test_the_stored_value_is_the_sha256_of_the_key_never_the_key(
    keys: ApiKeyService, tmp_path: Path
) -> None:
    key = keys.rotate()
    stored = keys.store.load().indexer.api_key_hash
    assert stored == hashlib.sha256(key.encode()).hexdigest() == hash_api_key(key)
    assert key.encode() not in disk_bytes(tmp_path / "d")
    rows = raw_query(tmp_path / "d", "SELECT value FROM app_settings WHERE key='api_key_hash'")
    assert key not in rows[0]["value"]


def test_an_oversized_candidate_never_verifies() -> None:
    assert not key_matches("x" * 10_000, hash_api_key("x" * 10_000))


def test_rotating_keeps_the_other_settings(keys: ApiKeyService) -> None:
    keys.store.update(SettingsUpdate(indexer=IndexerUpdate(rss_cache_seconds=900)))
    keys.rotate()
    assert keys.store.load().indexer.rss_cache_seconds == 900


# --- routes --------------------------------------------------------------------------------------


def test_the_public_view_exposes_no_key_or_hash(client: TestClient, csrf: dict[str, str]) -> None:
    assert client.get("/api/settings").json()["indexer"] == {
        "api_key_configured": False,
        "public_url": None,
        "rss_cache_seconds": 300,
    }
    key = client.post("/api/settings/indexer/api-key", headers=csrf).json()["api_key"]
    response = client.get("/api/settings")
    assert response.json()["indexer"]["api_key_configured"] is True
    assert key not in response.text
    assert hash_api_key(key) not in response.text


def test_the_key_route_returns_the_key_once_and_replaces_it(
    client: TestClient, csrf: dict[str, str]
) -> None:
    first = client.post("/api/settings/indexer/api-key", headers=csrf).json()["api_key"]
    second = client.post("/api/settings/indexer/api-key", headers=csrf).json()["api_key"]
    services = client.app.state.services  # type: ignore[attr-defined]
    assert not services.api_keys.verify_api_key(first)
    assert services.api_keys.verify_api_key(second)


def test_the_key_route_needs_session_and_csrf(client: TestClient) -> None:
    assert client.post("/api/settings/indexer/api-key").status_code == 401


def test_the_key_route_needs_the_csrf_token(client: TestClient, csrf: dict[str, str]) -> None:
    assert client.post("/api/settings/indexer/api-key").status_code == 403


def test_the_indexer_section_is_updated_through_put(
    client: TestClient, csrf: dict[str, str]
) -> None:
    response = client.put(
        "/api/settings",
        json={
            "indexer": {"public_url": "https://monkarr.example.invalid/", "rss_cache_seconds": 60}
        },
        headers=csrf,
    )
    assert response.json()["indexer"] == {
        "api_key_configured": False,
        "public_url": "https://monkarr.example.invalid",
        "rss_cache_seconds": 60,
    }


def test_a_put_cannot_set_the_key_hash(client: TestClient, csrf: dict[str, str]) -> None:
    response = client.put(
        "/api/settings", json={"indexer": {"api_key_hash": "a" * 64}}, headers=csrf
    )
    assert response.status_code == 422


def test_an_invalid_indexer_update_is_a_422_and_changes_nothing(
    client: TestClient, csrf: dict[str, str]
) -> None:
    response = client.put("/api/settings", json={"indexer": {"rss_cache_seconds": 5}}, headers=csrf)
    assert response.status_code == 422
    assert client.get("/api/settings").json()["indexer"]["rss_cache_seconds"] == 300
