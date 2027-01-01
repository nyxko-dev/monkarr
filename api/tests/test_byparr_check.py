"""Byparr connection test (R14.8): unit checks on a mock transport and the settings route."""

import dataclasses
import json
from collections.abc import Callable

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.byparr_check import ANSWER_MARGIN_SECONDS, check_byparr
from app.services import ServiceOptions
from tests.api_support import CSRF_HEADER, login

BYPARR = "http://byparr.example.invalid:8191"
Factory = Callable[..., TestClient]
Handler = Callable[[httpx2.Request], httpx2.Response]


def _transport(handler: Handler) -> httpx2.MockTransport:
    return httpx2.MockTransport(handler)


def _reply(status: str = "ok", page_status: int = 200, **fields: object) -> dict[str, object]:
    """A FlareSolverr-compatible Byparr reply to `request.get`."""
    reply: dict[str, object] = {
        "status": status,
        "message": "",
        "solution": {"url": "https://example.invalid/", "status": page_status, "response": "pong"},
        "version": "2.1.0",
    }
    reply.update(fields)
    return reply


def _ready(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(200, json=_reply())


async def test_byparr_opening_the_test_page_is_ok_and_its_version_is_shown() -> None:
    result = await check_byparr(BYPARR, transport=_transport(_ready))
    assert (result.ok, result.diagnostic_code, result.version) == (True, "ok", "2.1.0")


async def test_byparr_is_asked_to_open_prowlarr_s_ping_page_like_prowlarr() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return _ready(request)

    await check_byparr(BYPARR + "/", transport=_transport(handler))
    assert [(r.method, r.url.path) for r in seen] == [("POST", "/v1")]
    assert json.loads(seen[0].content) == {
        "cmd": "request.get",
        "url": "https://prowlarr.servarr.com/v1/ping",
        "maxTimeout": 60000,
    }


async def test_the_client_waits_longer_than_byparr_s_own_limit() -> None:
    assert ANSWER_MARGIN_SECONDS > 0


async def test_the_saved_timeout_is_byparr_s_max_timeout() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return _ready(request)

    await check_byparr(BYPARR, timeout_seconds=120, transport=_transport(handler))
    assert json.loads(seen[0].content)["maxTimeout"] == 120_000
    assert seen[0].extensions["timeout"]["read"] == 120 + ANSWER_MARGIN_SECONDS


async def test_an_unset_url_is_not_configured_without_any_request() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("no request expected")

    result = await check_byparr(None, transport=_transport(handler))
    assert (result.ok, result.diagnostic_code) == (False, "not_configured")


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(200, json=_reply(status="error", solution=None)),
        httpx2.Response(500, json=_reply(status="error", solution=None)),
        httpx2.Response(200, json=_reply(page_status=403)),
    ],
)
async def test_a_page_byparr_could_not_open_is_challenge_failed(response: httpx2.Response) -> None:
    result = await check_byparr(BYPARR, transport=_transport(lambda r: response))
    assert (result.ok, result.diagnostic_code) == (False, "challenge_failed")


async def test_an_unexpected_status_is_an_http_error_with_the_status() -> None:
    result = await check_byparr(BYPARR, transport=_transport(lambda r: httpx2.Response(503)))
    assert result.diagnostic_code == "http_error"
    assert "503" in result.message


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(200, content=b"<html>not byparr</html>"),
        httpx2.Response(200, json=["status", "ok"]),
        httpx2.Response(200, json={"status": "ok"}),
        httpx2.Response(200, content=b"x" * (2 * 1024 * 1024 + 1)),
    ],
)
async def test_an_answer_that_is_not_a_byparr_reply_is_invalid(
    response: httpx2.Response,
) -> None:
    result = await check_byparr(BYPARR, transport=_transport(lambda r: response))
    assert result.diagnostic_code == "invalid_response"


async def test_a_suspicious_version_is_not_exposed() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=_reply(version="<script>alert(1)</script>"))

    result = await check_byparr(BYPARR, transport=_transport(handler))
    assert (result.ok, result.version) == (True, None)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (httpx2.ReadTimeout("slow"), "timeout"),
        (httpx2.ConnectError("refused"), "host_unreachable"),
        (httpx2.ReadError("reset"), "connection_closed"),
    ],
)
async def test_network_failures_are_fixed_codes(error: Exception, code: str) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise error

    result = await check_byparr(BYPARR, transport=_transport(handler))
    assert result.diagnostic_code == code


async def test_the_result_never_echoes_the_url_or_the_body() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        page = "secret-body-fictif " + BYPARR
        return httpx2.Response(200, json=_reply(solution={"status": 200, "response": page}))

    result = await check_byparr(BYPARR, transport=_transport(handler))
    assert "secret-body-fictif" not in result.model_dump_json()
    assert "byparr.example.invalid" not in result.model_dump_json()


@pytest.fixture
def api(
    client_factory: Factory, service_options: ServiceOptions
) -> tuple[TestClient, dict[str, str]]:
    options = dataclasses.replace(service_options, rss_transport=_transport(_ready))
    client = client_factory(options=options)
    return client, {CSRF_HEADER: login(client)}


def test_the_route_tests_the_saved_url(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    client.put("/api/settings", json={"byparr": {"url": BYPARR}}, headers=csrf)
    body = client.post("/api/settings/byparr/test", headers=csrf).json()
    assert (body["ok"], body["diagnostic_code"], body["version"]) == (True, "ok", "2.1.0")


def test_the_route_without_a_saved_url_says_not_configured(
    api: tuple[TestClient, dict[str, str]],
) -> None:
    client, csrf = api
    body = client.post("/api/settings/byparr/test", headers=csrf).json()
    assert (body["ok"], body["diagnostic_code"]) == (False, "not_configured")


def test_the_route_needs_a_session_and_a_csrf_token(
    api: tuple[TestClient, dict[str, str]], client_factory: Factory
) -> None:
    client, _ = api
    assert client.post("/api/settings/byparr/test").status_code in (401, 403)
    assert client_factory().post("/api/settings/byparr/test").status_code == 401


def test_the_route_sends_the_saved_timeout(
    client_factory: Factory, service_options: ServiceOptions
) -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return _ready(request)

    client = client_factory(
        options=dataclasses.replace(service_options, rss_transport=_transport(handler))
    )
    csrf = {CSRF_HEADER: login(client)}
    client.put(
        "/api/settings", json={"byparr": {"url": BYPARR, "timeout_seconds": 90}}, headers=csrf
    )
    client.post("/api/settings/byparr/test", headers=csrf)
    assert json.loads(seen[0].content)["maxTimeout"] == 90_000
