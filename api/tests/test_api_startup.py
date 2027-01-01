"""Fail-fast startup and the web configuration."""

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import AdminPasswordMissingError
from app.config import AppConfig, ConfigError
from app.config_store import SecretKeyInvalidError, SecretKeyMissingError
from app.main import create_app
from app.services import ServiceOptions
from tests.api_support import ADMIN_PASSWORD, ADMIN_USER, ORIGIN, login


def _start(env: dict[str, str], options: ServiceOptions) -> None:
    with TestClient(create_app(env, options)):
        pass


def test_missing_secret_key_stops_the_startup_with_a_clear_message(
    app_env: dict[str, str], service_options: ServiceOptions
) -> None:
    del app_env["MONKARR_SECRET_KEY"]
    with pytest.raises(SecretKeyMissingError, match="MONKARR_SECRET_KEY is not set"):
        _start(app_env, service_options)


def test_invalid_secret_key_stops_the_startup_without_echoing_it(
    app_env: dict[str, str], service_options: ServiceOptions
) -> None:
    app_env["MONKARR_SECRET_KEY"] = "not-a-valid-key-SECRETVALUE"
    with pytest.raises(SecretKeyInvalidError) as info:
        _start(app_env, service_options)
    assert "SECRETVALUE" not in str(info.value)


def test_first_start_without_admin_password_fails_clearly(
    app_env: dict[str, str], service_options: ServiceOptions
) -> None:
    del app_env["MONKARR_ADMIN_PASSWORD"]
    with pytest.raises(AdminPasswordMissingError, match="MONKARR_ADMIN_PASSWORD"):
        _start(app_env, service_options)


def test_weak_initial_admin_password_fails_without_echoing_it(
    app_env: dict[str, str], service_options: ServiceOptions
) -> None:
    app_env["MONKARR_ADMIN_PASSWORD"] = "SECRETVALUE"[:4]
    with pytest.raises(AdminPasswordMissingError) as info:
        _start(app_env, service_options)
    assert "SECR" not in str(info.value)


def test_admin_password_is_not_needed_after_the_first_start(
    app_env: dict[str, str],
    service_options: ServiceOptions,
    client_factory: Callable[..., TestClient],
) -> None:
    client_factory()  # first start stores the hash
    del app_env["MONKARR_ADMIN_PASSWORD"]
    with TestClient(
        create_app(app_env, service_options), base_url=ORIGIN, headers={"Origin": ORIGIN}
    ) as client:
        assert login(client)


def test_default_admin_username_is_admin() -> None:
    assert AppConfig.from_env({}).admin_username == "admin"


def test_admin_username_comes_from_the_environment(
    client_factory: Callable[..., TestClient],
) -> None:
    client = client_factory(env={"MONKARR_ADMIN_USERNAME": "autre-admin"})
    assert login(client, username="autre-admin")
    assert client.get("/api/auth/session").json()["username"] == "autre-admin"


@pytest.mark.parametrize("value", ["", " admin", "bad\x00name"])
def test_invalid_admin_username_is_refused(value: str) -> None:
    with pytest.raises(ConfigError):
        AppConfig.from_env({"MONKARR_ADMIN_USERNAME": value})


def test_cookie_secure_mode_must_be_known() -> None:
    with pytest.raises(ConfigError, match="MONKARR_COOKIE_SECURE"):
        AppConfig.from_env({"MONKARR_COOKIE_SECURE": "sometimes"})


def test_cookie_secure_mode_is_case_insensitive() -> None:
    assert AppConfig.from_env({"MONKARR_COOKIE_SECURE": "TRUE"}).cookie_secure == "true"


def test_static_dir_defaults_to_app_static() -> None:
    assert AppConfig.from_env({}).static_dir == Path("/app/static")


def test_config_repr_hides_the_admin_password() -> None:
    config = AppConfig.from_env({"MONKARR_ADMIN_PASSWORD": ADMIN_PASSWORD})
    assert ADMIN_PASSWORD not in repr(config)


def test_the_plaintext_admin_password_is_not_kept_after_startup(
    client: TestClient,
) -> None:
    assert client.app.state.services.config.admin_password is None  # type: ignore[attr-defined]
    assert client.app.state.services.config.admin_username == ADMIN_USER  # type: ignore[attr-defined]
