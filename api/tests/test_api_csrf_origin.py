"""Authentication required on every private route, CSRF token, strict Origin policy."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import ConfigError
from app.main import create_app
from app.services import ServiceOptions
from tests.api_support import (
    ADMIN_PASSWORD,
    ADMIN_USER,
    CSRF_HEADER,
    ORIGIN,
    login,
)

Factory = Callable[..., TestClient]

# (method, path, json body) for every route that is not public.
PRIVATE_ROUTES: list[tuple[str, str, dict[str, Any] | None]] = [
    ("POST", "/api/auth/logout", None),
    ("POST", "/api/auth/password", {}),
    ("POST", "/api/parse", {"text": "x"}),
    ("POST", "/api/queue", {}),
    ("GET", "/api/queue/1/logs", None),
    ("POST", "/api/queue/1/cancel", None),
    ("GET", "/api/settings", None),
    ("PUT", "/api/settings", {}),
    ("POST", "/api/settings/usenet/test", None),
    ("POST", "/api/settings/nzbget/test", None),
]
UNSAFE_PRIVATE_ROUTES = [route for route in PRIVATE_ROUTES if route[0] != "GET"]


@pytest.mark.parametrize(("method", "path", "body"), PRIVATE_ROUTES)
def test_private_route_requires_a_session(
    client: TestClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    response = client.request(method, path, json=body)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


@pytest.mark.parametrize(("method", "path", "body"), UNSAFE_PRIVATE_ROUTES)
def test_state_changing_route_without_csrf_token_is_refused(
    client: TestClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    login(client)
    response = client.request(method, path, json=body)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_invalid"


@pytest.mark.parametrize(("method", "path", "body"), UNSAFE_PRIVATE_ROUTES)
def test_state_changing_route_with_a_wrong_csrf_token_is_refused(
    client: TestClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    login(client)
    response = client.request(method, path, json=body, headers={CSRF_HEADER: "wrong-token"})
    assert response.status_code == 403


def test_valid_csrf_token_is_accepted(client: TestClient) -> None:
    token = login(client)
    response = client.put("/api/settings", json={}, headers={CSRF_HEADER: token})
    assert response.status_code == 200


def test_csrf_token_of_another_session_is_refused(client: TestClient) -> None:
    first = login(client)
    client.cookies.clear()
    login(client)
    response = client.put("/api/settings", json={}, headers={CSRF_HEADER: first})
    assert response.status_code == 403


def test_safe_requests_do_not_need_the_csrf_token(client: TestClient) -> None:
    login(client)
    assert client.get("/api/settings").status_code == 200


def test_login_does_not_need_a_csrf_token(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    assert response.status_code == 200


def test_csrf_failure_comes_after_authentication_failure(client: TestClient) -> None:
    response = client.put("/api/settings", json={}, headers={CSRF_HEADER: "anything"})
    assert response.status_code == 401


# --- origin policy ------------------------------------------------------------------------


def test_foreign_origin_is_refused_on_an_authenticated_request(client: TestClient) -> None:
    token = login(client)
    response = client.put(
        "/api/settings",
        json={},
        headers={CSRF_HEADER: token, "Origin": "https://evil.example.invalid"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "origin_not_allowed"


def test_login_from_a_foreign_origin_is_refused(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login",
        json={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
        headers={"Origin": "https://evil.example.invalid"},
    )
    assert response.status_code == 403
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize("origin", ["null", "http://testserver:9999", "https://testserver"])
def test_origin_must_match_scheme_host_and_port(client: TestClient, origin: str) -> None:
    response = client.post(
        "/api/auth/login",
        json={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
        headers={"Origin": origin},
    )
    assert response.status_code == 403


def test_unsafe_request_without_origin_and_referer_is_refused(client_factory: Factory) -> None:
    client = client_factory(origin=None)
    response = client.post(
        "/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    assert response.status_code == 403


def test_same_origin_referer_is_accepted_when_origin_is_absent(client_factory: Factory) -> None:
    client = client_factory(origin=None)
    response = client.post(
        "/api/auth/login",
        json={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
        headers={"Referer": f"{ORIGIN}/login"},
    )
    assert response.status_code == 200


def test_foreign_referer_is_refused_when_origin_is_absent(client_factory: Factory) -> None:
    client = client_factory(origin=None)
    response = client.post(
        "/api/auth/login",
        json={"username": ADMIN_USER, "password": ADMIN_PASSWORD},
        headers={"Referer": "https://evil.example.invalid/page"},
    )
    assert response.status_code == 403


def test_safe_requests_are_not_subject_to_the_origin_check(client: TestClient) -> None:
    response = client.get("/healthz", headers={"Origin": "https://evil.example.invalid"})
    assert response.status_code == 200


def test_extra_allowed_origin_from_the_environment_is_accepted(client_factory: Factory) -> None:
    client = client_factory(
        env={"MONKARR_ALLOWED_ORIGINS": "https://monkarr.example.invalid, http://other.invalid:81"},
        origin="https://monkarr.example.invalid",
    )
    response = client.post(
        "/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    assert response.status_code == 200


def test_origin_outside_the_allowed_list_is_still_refused(client_factory: Factory) -> None:
    client = client_factory(
        env={"MONKARR_ALLOWED_ORIGINS": "https://monkarr.example.invalid"},
        origin="https://evil.example.invalid",
    )
    response = client.post(
        "/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    assert response.status_code == 403


def test_malformed_allowed_origins_setting_fails_at_startup(
    app_env: dict[str, str], service_options: ServiceOptions
) -> None:
    app_env["MONKARR_ALLOWED_ORIGINS"] = "monkarr.example.invalid/path"
    with pytest.raises(ConfigError):
        create_app(app_env, service_options)
