"""NZBGet connection test against a local fake HTTP server. No real network."""

import base64
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.nzbget_check import check_nzbget
from app.settings_models import NzbgetSettings
from tests.net_fakes import (
    FakeHttpServer,
    SelfSignedCert,
    free_port,
    make_self_signed_cert,
    nzbget_version_body,
)

Starter = Callable[..., FakeHttpServer]

USER = "nzbget-user-fictif"
PASSWORD = "nzbget-pass-fictif"


def _settings(port: int, *, auth: bool = True, ssl_on: bool = False) -> NzbgetSettings:
    return NzbgetSettings(
        host="127.0.0.1",
        port=port,
        ssl=ssl_on,
        username=USER if auth else None,
        password=SecretStr(PASSWORD) if auth else None,
    )


@pytest.fixture
def servers() -> Iterator[list[FakeHttpServer]]:
    started: list[FakeHttpServer] = []
    yield started
    for server in started:
        server.stop()


@pytest.fixture
def start(servers: list[FakeHttpServer]) -> Starter:
    def make(**kwargs: Any) -> FakeHttpServer:
        server = FakeHttpServer(**kwargs).start()
        servers.append(server)
        return server

    return make


async def test_version_reply_is_ok_and_returns_the_version(start: Starter) -> None:
    server = start(body=nzbget_version_body("21.1"))
    result = await check_nzbget(_settings(server.port))
    assert (result.ok, result.diagnostic_code, result.version) == (True, "ok", "21.1")


async def test_request_is_a_jsonrpc_version_call_with_basic_auth(start: Starter) -> None:
    server = start(body=nzbget_version_body())
    await check_nzbget(_settings(server.port))
    request = server.requests[0]
    assert request["path"] == "/jsonrpc"
    assert json.loads(request["body"])["method"] == "version"
    expected = base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
    assert request["authorization"] == f"Basic {expected}"


async def test_no_authorization_header_without_credentials(start: Starter) -> None:
    server = start(body=nzbget_version_body())
    await check_nzbget(_settings(server.port, auth=False))
    assert server.requests[0]["authorization"] == ""


async def test_401_is_authentication_failed(start: Starter) -> None:
    server = start(status=401, body=b"Unauthorized BODY-FICTIF")
    result = await check_nzbget(_settings(server.port))
    assert (result.ok, result.diagnostic_code) == (False, "auth_failed")
    assert "authentication failed" in result.message.lower()


async def test_other_http_status_is_reported_by_code_only(start: Starter) -> None:
    server = start(status=500, body=b"traceback BODY-FICTIF")
    result = await check_nzbget(_settings(server.port))
    assert result.diagnostic_code == "http_error"
    assert "500" in result.message
    assert "BODY-FICTIF" not in result.model_dump_json()


async def test_redirects_are_not_followed(start: Starter) -> None:
    server = start(status=302)
    assert (await check_nzbget(_settings(server.port))).diagnostic_code == "http_error"


async def test_invalid_json_is_an_invalid_response_and_is_not_echoed(start: Starter) -> None:
    server = start(body=b"<html>BODY-FICTIF</html>")
    result = await check_nzbget(_settings(server.port))
    assert result.diagnostic_code == "invalid_response"
    assert "BODY-FICTIF" not in result.model_dump_json()


@pytest.mark.parametrize(
    "body",
    [b'{"result": 12}', b'{"result": "<script>alert(1)</script>"}', b"[1, 2]", b'{"x": "1"}'],
)
async def test_unexpected_json_shape_or_version_text_is_refused(
    start: Starter, body: bytes
) -> None:
    server = start(body=body)
    result = await check_nzbget(_settings(server.port))
    assert result.diagnostic_code == "invalid_response"
    assert result.version is None
    assert "script" not in result.model_dump_json()


async def test_oversized_response_is_refused(start: Starter) -> None:
    server = start(body=b'{"result": "' + b"1" * 70_000 + b'"}')
    assert (await check_nzbget(_settings(server.port))).diagnostic_code == "invalid_response"


async def test_slow_server_gives_a_timeout(start: Starter) -> None:
    server = start(body=nzbget_version_body(), delay=2.0)
    result = await check_nzbget(_settings(server.port), timeout=0.3)
    assert (result.ok, result.diagnostic_code) == (False, "timeout")


async def test_refused_connection() -> None:
    result = await check_nzbget(_settings(free_port()))
    assert (result.ok, result.diagnostic_code) == (False, "connection_refused")


async def test_https_against_a_plain_server_is_a_tls_error(start: Starter) -> None:
    server = start(body=nzbget_version_body())
    result = await check_nzbget(_settings(server.port, ssl_on=True), timeout=3)
    assert result.ok is False
    assert result.diagnostic_code in ("tls_error", "connection_closed")


async def test_untrusted_certificate_is_a_certificate_diagnostic(
    start: Starter, tmp_path: Path
) -> None:
    cert: SelfSignedCert = make_self_signed_cert(tmp_path / "tls")
    server = start(body=nzbget_version_body(), tls=cert)
    result = await check_nzbget(_settings(server.port, ssl_on=True), timeout=3)
    assert result.diagnostic_code == "tls_certificate"
    assert server.requests == []


async def test_credentials_are_never_in_the_result(start: Starter) -> None:
    server = start(status=401)
    dump = (await check_nzbget(_settings(server.port))).model_dump_json()
    assert USER not in dump
    assert PASSWORD not in dump


async def test_result_has_only_the_documented_keys(start: Starter) -> None:
    server = start(body=nzbget_version_body())
    result = await check_nzbget(_settings(server.port))
    assert set(result.model_dump()) == {
        "ok", "diagnostic_code", "message", "version", "api_profile", "version_status",
    }  # fmt: skip
    assert (result.api_profile, result.version_status) == (None, None)  # set by the route
