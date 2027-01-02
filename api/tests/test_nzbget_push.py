"""NZBGet `append`: exact parameters, success rule and diagnostics (local fake server only)."""

import base64
import json
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from pydantic import SecretStr

from app.nzbget_push import AppendRequest, build_append_body, push_nzb
from app.settings_models import NzbgetSettings
from tests.net_fakes import FakeHttpServer, free_port

USER = "nzbget-user-fictif"
PASSWORD = "nzbget-pass-fictif"
REFERENCE = "MDP-FICTIF"
NZB = b'<?xml version="1.0"?><nzb>\xc3\xa9</nzb>'


def _request(category: str | None = "tv") -> AppendRequest:
    return AppendRequest(
        title="T-FICTIF", nzb=NZB, category=category, password=SecretStr(REFERENCE)
    )


def _settings(port: int) -> NzbgetSettings:
    return NzbgetSettings(host="127.0.0.1", port=port, username=USER, password=SecretStr(PASSWORD))


@pytest.fixture
def start() -> Iterator[Callable[..., FakeHttpServer]]:
    started: list[FakeHttpServer] = []

    def make(**kwargs: Any) -> FakeHttpServer:
        server = FakeHttpServer(**kwargs).start()
        started.append(server)
        return server

    yield make
    for server in started:
        server.stop()


def test_the_append_parameters_are_exactly_those_of_the_nzbget_api() -> None:
    body = json.loads(build_append_body(_request()))
    assert body == {
        "version": "1.1",
        "id": 0,
        "method": "append",
        "params": [
            "T-FICTIF.nzb",
            base64.b64encode(NZB).decode(),
            "tv",
            0,
            False,
            False,
            "",
            0,
            "ALL",
            {"*unpack:password": REFERENCE},
        ],
    }


def test_no_category_is_an_empty_string() -> None:
    assert json.loads(build_append_body(_request(None)))["params"][2] == ""


def test_the_request_repr_hides_the_nzb_and_the_password() -> None:
    assert REFERENCE not in repr(_request())


async def test_a_positive_result_is_the_nzbget_id(start: Callable[..., FakeHttpServer]) -> None:
    server = start(body=b'{"version": "1.1", "result": 42, "id": 0}')
    result = await push_nzb(_settings(server.port), _request())
    assert (result.diagnostic, result.nzbget_id) == ("ok", 42)


async def test_the_call_goes_to_jsonrpc_with_basic_auth(
    start: Callable[..., FakeHttpServer],
) -> None:
    server = start(body=b'{"result": 1}')
    await push_nzb(_settings(server.port), _request())
    sent = server.requests[0]
    assert sent["path"] == "/jsonrpc"
    expected = base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
    assert sent["authorization"] == f"Basic {expected}"
    assert json.loads(sent["body"])["method"] == "append"


@pytest.mark.parametrize("result", [0, -1])
async def test_a_result_of_zero_or_less_is_rejected(
    start: Callable[..., FakeHttpServer], result: int
) -> None:
    server = start(body=json.dumps({"result": result}).encode())
    outcome = await push_nzb(_settings(server.port), _request())
    assert (outcome.diagnostic, outcome.nzbget_id) == ("rejected", None)


@pytest.mark.parametrize("body", [b'{"result": true}', b'{"result": "7"}', b"[1]", b"not json"])
async def test_an_unexpected_reply_is_an_invalid_response(
    start: Callable[..., FakeHttpServer], body: bytes
) -> None:
    server = start(body=body)
    assert (await push_nzb(_settings(server.port), _request())).diagnostic == "invalid_response"


async def test_401_is_authentication_failed(start: Callable[..., FakeHttpServer]) -> None:
    server = start(status=401)
    assert (await push_nzb(_settings(server.port), _request())).diagnostic == "auth_failed"


async def test_another_http_status_is_an_http_error(start: Callable[..., FakeHttpServer]) -> None:
    server = start(status=500, body=b"traceback")
    assert (await push_nzb(_settings(server.port), _request())).diagnostic == "http_error"


async def test_a_redirect_is_not_followed(start: Callable[..., FakeHttpServer]) -> None:
    server = start(status=302)
    assert (await push_nzb(_settings(server.port), _request())).diagnostic == "http_error"


async def test_a_slow_server_is_a_timeout(start: Callable[..., FakeHttpServer]) -> None:
    server = start(body=b'{"result": 1}', delay=2.0)
    result = await push_nzb(_settings(server.port), _request(), timeout=0.3)
    assert result.diagnostic == "timeout"


async def test_a_refused_connection_is_reported() -> None:
    assert (await push_nzb(_settings(free_port()), _request())).diagnostic == "connection_refused"


def test_without_a_password_the_pp_parameters_are_an_empty_object() -> None:
    request = AppendRequest(title="T-FICTIF", nzb=NZB, category="tv", password=None)
    params = json.loads(build_append_body(request))["params"]
    assert params[9] == {}


def test_without_a_password_the_other_parameters_keep_their_order() -> None:
    request = AppendRequest(title="T-FICTIF", nzb=NZB, category="tv", password=None)
    params = json.loads(build_append_body(request))["params"]
    assert params[:9] == [
        "T-FICTIF.nzb",
        base64.b64encode(NZB).decode(),
        "tv",
        0,
        False,
        False,
        "",
        0,
        "ALL",
    ]
    assert len(params) == 10


def test_the_duplicate_mode_is_all_by_default() -> None:
    request = AppendRequest(title="T-FICTIF", nzb=NZB, category="tv", password=None)
    assert json.loads(build_append_body(request))["params"][8] == "ALL"


def test_a_forced_redownload_disables_the_duplicate_check() -> None:
    request = AppendRequest(
        title="T-FICTIF", nzb=NZB, category="tv", password=None, force_duplicate=True
    )
    assert json.loads(build_append_body(request))["params"][8] == "FORCE"
