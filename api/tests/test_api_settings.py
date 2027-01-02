"""Settings routes (write-only secrets) and the connection test routes."""

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api_models import ClientTestResult, ConnectionTestResult
from app.config_store import ConfigStore
from app.services import ServiceOptions
from app.settings_models import AppSettings, NzbgetSettings, UsenetSettings
from tests.api_support import CSRF_HEADER, login
from tests.conftest import NZBGET_PASSWORD, USENET_PASSWORD
from tests.db_support import disk_bytes, raw_execute
from tests.net_fakes import FakeHttpServer, FakeNntpServer, nzbget_version_body

NEW_SECRET = "nouveau-secret-fictif-42"
Factory = Callable[..., TestClient]


def _store(data_dir: Path, secret_key: str) -> ConfigStore:
    return ConfigStore(data_dir, secret_key)


# --- GET -------------------------------------------------------------------------------------


def test_get_returns_the_defaults_when_nothing_is_saved(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = client.get("/api/settings").json()
    assert body["usenet"]["port"] == 563
    assert body["usenet"]["password"] == {"configured": False}
    assert body["nzbget"]["host"] == "nzbget"
    assert body["categories"]["sonarr_category"] == "tv"


def test_get_never_returns_a_secret_value(
    client: TestClient, csrf: dict[str, str], stored_settings: AppSettings
) -> None:
    response = client.get("/api/settings")
    body = response.json()
    assert body["usenet"]["password"] == {"configured": True}
    assert body["nzbget"]["password"] == {"configured": True}
    for secret in (USENET_PASSWORD, NZBGET_PASSWORD):
        assert secret not in response.text


# --- PUT -------------------------------------------------------------------------------------


def test_put_without_password_keeps_the_stored_secret(
    client: TestClient,
    csrf: dict[str, str],
    stored_settings: AppSettings,
    data_dir: Path,
    secret_key: str,
) -> None:
    response = client.put(
        "/api/settings", json={"usenet": {"host": "autre.example.invalid"}}, headers=csrf
    )
    assert response.status_code == 200
    assert response.json()["usenet"]["host"] == "autre.example.invalid"
    assert response.json()["usenet"]["password"] == {"configured": True}
    saved = _store(data_dir, secret_key).load()
    assert saved.usenet.password is not None
    assert saved.usenet.password.get_secret_value() == USENET_PASSWORD


def test_put_with_a_password_replaces_it_and_never_echoes_it(
    client: TestClient,
    csrf: dict[str, str],
    stored_settings: AppSettings,
    data_dir: Path,
    secret_key: str,
) -> None:
    response = client.put("/api/settings", json={"usenet": {"password": NEW_SECRET}}, headers=csrf)
    assert response.status_code == 200
    assert NEW_SECRET not in response.text
    saved = _store(data_dir, secret_key).load()
    assert saved.usenet.password is not None
    assert saved.usenet.password.get_secret_value() == NEW_SECRET


def test_put_with_clear_password_removes_the_secret(
    client: TestClient, csrf: dict[str, str], stored_settings: AppSettings
) -> None:
    response = client.put("/api/settings", json={"nzbget": {"clear_password": True}}, headers=csrf)
    assert response.json()["nzbget"]["password"] == {"configured": False}
    assert response.json()["usenet"]["password"] == {"configured": True}


def test_password_and_clear_password_together_are_a_422(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = {"usenet": {"password": NEW_SECRET, "clear_password": True}}
    response = client.put("/api/settings", json=body, headers=csrf)
    assert response.status_code == 422
    assert NEW_SECRET not in response.text


def test_only_the_fields_sent_are_modified(
    client: TestClient, csrf: dict[str, str], stored_settings: AppSettings
) -> None:
    response = client.put("/api/settings", json={"usenet": {"connections": 7}}, headers=csrf)
    usenet = response.json()["usenet"]
    assert usenet["connections"] == 7
    assert usenet["host"] == "news.example.invalid"
    assert usenet["username"] == "usenet-user-fictif"
    assert usenet["port"] == 563


def test_categories_can_be_replaced(client: TestClient, csrf: dict[str, str]) -> None:
    body = {
        "categories": {
            "radarr_category": "films",
            "rules": [{"pattern": "Docs*", "target": "radarr"}],
        }
    }
    response = client.put("/api/settings", json=body, headers=csrf)
    categories = response.json()["categories"]
    assert categories["radarr_category"] == "films"
    assert [rule["pattern"] for rule in categories["rules"]] == ["Docs*"]


@pytest.mark.parametrize(
    "update",
    [
        {"usenet": {"host": "http://news.example.invalid"}},
        {"usenet": {"host": "bad host"}},
        {"usenet": {"host": "news.example.invalid:563"}},
        {"usenet": {"port": 0}},
        {"usenet": {"port": 70000}},
        {"usenet": {"port": "563"}},
        {"usenet": {"connections": 0}},
        {"nzbget": {"host": ""}},
        {"nzbget": {"port": -1}},
        {"usenet": {"unknown": 1}},
        {"unknown_section": {}},
    ],
)
def test_invalid_settings_are_a_422_and_change_nothing(
    client: TestClient,
    csrf: dict[str, str],
    stored_settings: AppSettings,
    update: dict[str, object],
) -> None:
    before = client.get("/api/settings").json()
    assert client.put("/api/settings", json=update, headers=csrf).status_code == 422
    assert client.get("/api/settings").json() == before


def test_settings_are_saved_encrypted(
    client: TestClient, csrf: dict[str, str], data_dir: Path
) -> None:
    client.put("/api/settings", json={"usenet": {"password": NEW_SECRET}}, headers=csrf)
    assert NEW_SECRET.encode() not in disk_bytes(data_dir)
    assert (data_dir / "monkarr.db").stat().st_mode & 0o777 == 0o600


def test_unreadable_store_is_a_503_with_a_safe_message(
    client: TestClient, csrf: dict[str, str], data_dir: Path
) -> None:
    client.put("/api/settings", json={"usenet": {"password": NEW_SECRET}}, headers=csrf)
    raw_execute(
        data_dir,
        "UPDATE app_settings SET value = 'not a fernet token' WHERE is_secret = 1",
    )
    response = client.get("/api/settings")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "settings_unavailable"


# --- connection tests (stubbed checkers) -----------------------------------------------------


def test_usenet_test_receives_the_saved_settings_and_returns_the_sanitized_result(
    client_factory: Factory, stored_settings: AppSettings, service_options: ServiceOptions
) -> None:
    seen: list[UsenetSettings] = []

    async def checker(settings: UsenetSettings) -> ConnectionTestResult:
        seen.append(settings)
        return ConnectionTestResult(ok=False, diagnostic_code="auth_failed", message="Nope.")

    service_options.nntp_checker = checker
    client = client_factory(options=service_options)
    csrf = {CSRF_HEADER: login(client)}
    response = client.post("/api/settings/usenet/test", headers=csrf)
    assert response.status_code == 200
    assert response.json() == {"ok": False, "diagnostic_code": "auth_failed", "message": "Nope."}
    assert seen[0].host == "news.example.invalid"
    assert USENET_PASSWORD not in response.text


def test_nzbget_test_receives_the_saved_settings(
    client_factory: Factory, stored_settings: AppSettings, service_options: ServiceOptions
) -> None:
    seen: list[NzbgetSettings] = []

    async def checker(settings: NzbgetSettings) -> ClientTestResult:
        seen.append(settings)
        return ClientTestResult(ok=True, diagnostic_code="ok", message="Fine.", version="21.1")

    service_options.nzbget_checker = checker
    client = client_factory(options=service_options)
    csrf = {CSRF_HEADER: login(client)}
    response = client.post("/api/settings/nzbget/test", headers=csrf)
    assert response.json()["version"] == "21.1"
    assert seen[0].username == "nzbget-user-fictif"
    assert NZBGET_PASSWORD not in response.text


def test_usenet_test_without_saved_settings_says_not_configured(
    client: TestClient, csrf: dict[str, str]
) -> None:
    response = client.post("/api/settings/usenet/test", headers=csrf)
    assert response.status_code == 200
    assert response.json()["diagnostic_code"] == "not_configured"


# --- connection tests against local fake servers (real checkers, real route) ------------------------


def test_usenet_test_route_against_a_fake_nntp_server(
    client: TestClient, csrf: dict[str, str], data_dir: Path, secret_key: str
) -> None:
    server = FakeNntpServer().start()
    try:
        _store(data_dir, secret_key).save(
            AppSettings(
                usenet=UsenetSettings(
                    host="127.0.0.1",
                    port=server.port,
                    ssl=False,
                    username="u-fictif",
                    password=SecretStr("p-fictif"),
                )
            )
        )
        response = client.post("/api/settings/usenet/test", headers=csrf)
    finally:
        server.stop()
    assert response.json()["ok"] is True
    assert set(response.json()) == {"ok", "diagnostic_code", "message"}


def test_usenet_test_route_reports_a_502(
    client: TestClient, csrf: dict[str, str], data_dir: Path, secret_key: str
) -> None:
    server = FakeNntpServer(greeting="502 too many connections BANNER-FICTIF").start()
    try:
        _store(data_dir, secret_key).save(
            AppSettings(
                usenet=UsenetSettings(
                    host="127.0.0.1",
                    port=server.port,
                    ssl=False,
                    username="u-fictif",
                    password=SecretStr("p-fictif"),
                )
            )
        )
        response = client.post("/api/settings/usenet/test", headers=csrf)
    finally:
        server.stop()
    assert response.json()["diagnostic_code"] == "too_many_connections"
    assert "BANNER-FICTIF" not in response.text


def test_nzbget_test_route_against_a_fake_http_server(
    client: TestClient, csrf: dict[str, str], data_dir: Path, secret_key: str
) -> None:
    server = FakeHttpServer(body=nzbget_version_body("23.0")).start()
    try:
        _store(data_dir, secret_key).save(
            AppSettings(
                nzbget=NzbgetSettings(
                    host="127.0.0.1",
                    port=server.port,
                    username="u-fictif",
                    password=SecretStr("p-fictif"),
                )
            )
        )
        response = client.post("/api/settings/nzbget/test", headers=csrf)
    finally:
        server.stop()
    assert response.json() == {
        "ok": True,
        "diagnostic_code": "ok",
        "message": "NZBGet answered and the credentials are accepted.",
        "version": "23.0",
        "api_profile": "nzbget-26",  # no profile for 23: the nearest one (ADR 0023)
        "version_status": "unknown_major",
    }


def test_nzbget_test_route_maps_401(
    client: TestClient, csrf: dict[str, str], data_dir: Path, secret_key: str
) -> None:
    server = FakeHttpServer(status=401, body=b"RAW-BODY-FICTIF").start()
    try:
        _store(data_dir, secret_key).save(
            AppSettings(nzbget=NzbgetSettings(host="127.0.0.1", port=server.port))
        )
        response = client.post("/api/settings/nzbget/test", headers=csrf)
    finally:
        server.stop()
    assert response.json()["diagnostic_code"] == "auth_failed"
    assert "RAW-BODY-FICTIF" not in response.text


# --- Search window (R4.9, R4.10) ---------------------------------------------------------------


def test_get_returns_the_default_search_window(client: TestClient, csrf: dict[str, str]) -> None:
    assert client.get("/api/settings").json()["search_window"] == {
        "timestamp_hours_back": 1,
        "timestamp_hours_forward": 1,
        "day_hours_back": 6,
        "day_hours_forward": 6,
        "overview_timeout": 15,
        "overview_retries": 3,
        "post_time_utc": False,
    }


def test_a_partial_search_window_update_keeps_the_other_values(
    client: TestClient, csrf: dict[str, str]
) -> None:
    client.put("/api/settings", json={"search_window": {"day_hours_back": 12}}, headers=csrf)
    response = client.put(
        "/api/settings", json={"search_window": {"timestamp_hours_forward": 2}}, headers=csrf
    )
    assert response.json()["search_window"] == {
        "timestamp_hours_back": 1,
        "timestamp_hours_forward": 2,
        "day_hours_back": 12,
        "day_hours_forward": 6,
        "overview_timeout": 15,
        "overview_retries": 3,
        "post_time_utc": False,
    }


@pytest.mark.parametrize(
    "window",
    [
        {"day_hours_back": 0},
        {"timestamp_hours_back": 0},
        {"day_hours_forward": 0},
        {"timestamp_hours_forward": 0},
        {"day_hours_forward": 169},
        {"x": 1},
    ],
)
def test_invalid_search_window_is_a_422_and_changes_nothing(
    client: TestClient, csrf: dict[str, str], window: dict[str, int]
) -> None:
    before = client.get("/api/settings").json()
    response = client.put("/api/settings", json={"search_window": window}, headers=csrf)
    assert response.status_code == 422
    assert client.get("/api/settings").json() == before


def test_search_window_error_names_the_field_without_echoing_the_value(
    client: TestClient, csrf: dict[str, str]
) -> None:
    response = client.put(
        "/api/settings", json={"search_window": {"day_hours_back": 987654}}, headers=csrf
    )
    assert "987654" not in response.text
    assert "day_hours_back" in response.text


def test_overview_values_can_be_updated_alone(client: TestClient, csrf: dict[str, str]) -> None:
    response = client.put(
        "/api/settings", json={"search_window": {"overview_timeout": 45}}, headers=csrf
    )
    window = response.json()["search_window"]
    assert (window["overview_timeout"], window["overview_retries"]) == (45, 3)
    assert window["day_hours_back"] == 6


@pytest.mark.parametrize(
    "window",
    [
        {"overview_timeout": 0},
        {"overview_retries": 0},
        {"overview_timeout": 301},
        {"overview_retries": 11},
    ],
)
def test_invalid_overview_values_are_a_422_and_change_nothing(
    client: TestClient, csrf: dict[str, str], window: dict[str, int]
) -> None:
    before = client.get("/api/settings").json()
    response = client.put("/api/settings", json={"search_window": window}, headers=csrf)
    assert response.status_code == 422
    assert client.get("/api/settings").json() == before


# --- Post times in UTC by default (R4.9) ---------------------------------------------------------


def test_post_time_utc_is_off_by_default(client: TestClient, csrf: dict[str, str]) -> None:
    assert client.get("/api/settings").json()["search_window"]["post_time_utc"] is False


def test_post_time_utc_round_trips(client: TestClient, csrf: dict[str, str]) -> None:
    response = client.put(
        "/api/settings", json={"search_window": {"post_time_utc": True}}, headers=csrf
    )
    assert response.json()["search_window"]["post_time_utc"] is True
    assert client.get("/api/settings").json()["search_window"]["post_time_utc"] is True


def test_post_time_utc_update_keeps_the_other_values(
    client: TestClient, csrf: dict[str, str]
) -> None:
    client.put("/api/settings", json={"search_window": {"day_hours_back": 12}}, headers=csrf)
    window = client.put(
        "/api/settings", json={"search_window": {"post_time_utc": True}}, headers=csrf
    ).json()["search_window"]
    assert (window["day_hours_back"], window["post_time_utc"]) == (12, True)


def test_other_updates_keep_post_time_utc(client: TestClient, csrf: dict[str, str]) -> None:
    client.put("/api/settings", json={"search_window": {"post_time_utc": True}}, headers=csrf)
    window = client.put(
        "/api/settings", json={"search_window": {"day_hours_back": 12}}, headers=csrf
    ).json()["search_window"]
    assert window["post_time_utc"] is True


@pytest.mark.parametrize("bad", ["SECRET-FLAG-VALUE", 1, 0, "true", None])
def test_non_boolean_post_time_utc_is_a_422_without_echo(
    client: TestClient, csrf: dict[str, str], bad: object
) -> None:
    before = client.get("/api/settings").json()
    response = client.put(
        "/api/settings", json={"search_window": {"post_time_utc": bad}}, headers=csrf
    )
    assert response.status_code == 422
    assert "SECRET-FLAG-VALUE" not in response.text
    assert client.get("/api/settings").json() == before
