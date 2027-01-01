"""Error envelope, no echo of user values, security headers, access log, body limits."""

import logging
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from app.security import CONTENT_SECURITY_POLICY
from tests.api_support import ADMIN_PASSWORD, login
from tests.conftest import REFERENCE_PASSWORD

Factory = Callable[..., TestClient]

REQUIRED_HEADERS = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "x-frame-options": "DENY",
}


# --- 422: nothing the user sent comes back -------------------------------------------------


def test_run_validation_error_never_echoes_the_reference_password(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = {
        "subject": "",
        "groups": ["not a group"],
        "reference_password": REFERENCE_PASSWORD,
        "post_date": "31.02.2026",
        "unexpected_field_name_fictif": REFERENCE_PASSWORD,
    }
    response = client.post("/api/queue", json=body, headers=csrf)
    assert response.status_code == 422
    assert REFERENCE_PASSWORD not in response.text
    assert "unexpected_field_name_fictif" not in response.text


def test_validation_error_details_only_hold_location_type_and_message(
    client: TestClient, csrf: dict[str, str]
) -> None:
    response = client.post("/api/queue", json={"subject": "SUJET-FICTIF-X"}, headers=csrf)
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"]
    for detail in error["details"]:
        assert set(detail) == {"loc", "type", "msg"}
    assert "SUJET-FICTIF-X" not in response.text


def test_malformed_json_never_echoes_its_content(client: TestClient, csrf: dict[str, str]) -> None:
    response = client.post(
        "/api/queue",
        content=f'{{"reference_password": "{REFERENCE_PASSWORD}", '.encode(),
        headers={**csrf, "Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert REFERENCE_PASSWORD not in response.text


def test_settings_validation_error_does_not_echo_the_value(
    client: TestClient, csrf: dict[str, str]
) -> None:
    response = client.put(
        "/api/settings", json={"usenet": {"host": "bad host SECRETVALUE"}}, headers=csrf
    )
    assert response.status_code == 422
    assert "SECRETVALUE" not in response.text


def test_login_validation_error_does_not_echo_the_password(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login",
        json={"username": "u", "password": ADMIN_PASSWORD, "extra": ADMIN_PASSWORD},
    )
    assert response.status_code == 422
    assert ADMIN_PASSWORD not in response.text


# --- 500 -----------------------------------------------------------------------------------


def test_unexpected_error_gives_a_generic_500_without_details(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    login(client)

    def boom() -> None:
        raise RuntimeError(f"internal detail {REFERENCE_PASSWORD}")

    monkeypatch.setattr(client.app.state.services.store, "load", boom)  # type: ignore[attr-defined]
    caplog.set_level(logging.DEBUG)
    response = client.get("/api/settings")
    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_error", "message": "Internal server error"}
    }
    assert "internal detail" not in response.text
    assert REFERENCE_PASSWORD not in caplog.text
    assert "internal detail" not in caplog.text


def test_500_response_still_carries_the_security_headers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    login(client)
    monkeypatch.setattr(
        client.app.state.services.store,  # type: ignore[attr-defined]
        "load",
        lambda: 1 / 0,
    )
    response = client.get("/api/settings")
    assert response.status_code == 500
    assert response.headers["x-content-type-options"] == "nosniff"


# --- headers -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path", ["/healthz", "/api/auth/session", "/api/unknown", "/some/page", "/api/settings"]
)
def test_security_headers_are_on_every_response(client: TestClient, path: str) -> None:
    response = client.get(path)
    for name, value in REQUIRED_HEADERS.items():
        assert response.headers[name] == value
    assert response.headers["content-security-policy"] == CONTENT_SECURITY_POLICY
    assert "camera=()" in response.headers["permissions-policy"]


def test_security_headers_are_on_a_refused_origin_response(client: TestClient) -> None:
    response = client.post("/api/auth/login", json={}, headers={"Origin": "https://x.invalid"})
    assert response.status_code == 403
    assert response.headers["x-frame-options"] == "DENY"


def test_api_responses_are_never_cached(client: TestClient) -> None:
    assert client.get("/api/auth/session").headers["cache-control"] == "no-store"
    assert client.get("/api/unknown").headers["cache-control"] == "no-store"


def test_csp_forbids_framing_and_base_tag_and_foreign_forms() -> None:
    for directive in ("frame-ancestors 'none'", "base-uri 'none'", "form-action 'self'"):
        assert directive in CONTENT_SECURITY_POLICY


def test_health_check_is_public_and_minimal(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_documentation_endpoints_are_not_exposed(client: TestClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


# --- access log ----------------------------------------------------------------------------


def test_access_log_has_method_route_template_status_and_duration_only(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    login(client)
    caplog.set_level(logging.INFO, logger="monkarr.access")
    caplog.clear()
    client.get(
        "/api/queue/424242/logs?after=1&token=QUERY-SECRET", headers={"X-Probe": "HEADER-VALUE"}
    )
    lines = [r.getMessage() for r in caplog.records if r.name == "monkarr.access"]
    assert len(lines) == 1
    line = lines[0]
    assert line.startswith("GET /api/queue/{item_id}/logs 404 ")
    assert line.endswith("ms")
    for leaked in ("424242", "QUERY-SECRET", "HEADER-VALUE"):
        assert leaked not in line


def test_access_log_does_not_record_request_bodies(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    client.post("/api/auth/login", json={"username": "u", "password": REFERENCE_PASSWORD})
    assert REFERENCE_PASSWORD not in caplog.text


# --- unknown API routes and body limits -------------------------------------------------------


@pytest.mark.parametrize("method", ["GET", "POST", "PUT", "DELETE"])
def test_unknown_api_path_is_a_json_404_whatever_the_method(
    client: TestClient, method: str
) -> None:
    response = client.request(method, "/api/does/not/exist")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["error"]["code"] == "not_found"


def test_declared_oversized_json_body_is_refused_with_413(
    client: TestClient, csrf: dict[str, str]
) -> None:
    response = client.put(
        "/api/settings",
        content=b"x" * (1024 * 1024 + 1),
        headers={**csrf, "Content-Type": "application/json"},
    )
    assert response.status_code == 413


def test_chunked_oversized_body_is_cut_at_the_limit(
    client: TestClient, csrf: dict[str, str]
) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(20):
            yield b" " * 100_000

    response = client.put(
        "/api/settings", content=chunks(), headers={**csrf, "Content-Type": "application/json"}
    )
    assert response.status_code == 413


def test_invalid_content_length_is_a_400(client: TestClient) -> None:
    response = client.post("/api/auth/login", content=b"{}", headers={"Content-Length": "abc"})
    assert response.status_code in (400, 422)
