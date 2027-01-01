"""SABnzbd API transport against a local fake HTTP server (ADR 0022). No real network."""

from collections.abc import Iterator
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import SecretStr

from app.sabnzbd_http import SabRequest, api_url, call_api
from app.settings_models import SabnzbdSettings
from tests.net_fakes import FakeHttpServer
from tests.sabnzbd_fakes import API_KEY


def _settings(port: int, **fields: object) -> SabnzbdSettings:
    values: dict[str, object] = {"host": "127.0.0.1", "port": port, "api_key": SecretStr(API_KEY)}
    values.update(fields)
    return SabnzbdSettings(**values)


@pytest.fixture
def server() -> Iterator[FakeHttpServer]:
    started = FakeHttpServer(body=b'{"version": "4.5.1"}').start()
    yield started
    started.stop()


def test_the_url_joins_scheme_host_port_and_base() -> None:
    settings = SabnzbdSettings(host="sab.example.invalid", port=9090, ssl=True, url_base="/sabnzbd")
    assert api_url(settings) == "https://sab.example.invalid:9090/sabnzbd/api"


def test_an_ipv6_host_is_bracketed() -> None:
    assert api_url(SabnzbdSettings(host="::1")) == "http://[::1]:8080/api"


async def test_a_call_asks_for_json_with_the_api_key(server: FakeHttpServer) -> None:
    reply = await call_api(_settings(server.port), SabRequest((("mode", "version"),)), 5.0)
    query = parse_qs(urlsplit(server.requests[0]["path"]).query)
    assert (reply.diagnostic, query) == (
        "ok",
        {"mode": ["version"], "output": ["json"], "apikey": [API_KEY]},
    )


async def test_the_url_base_prefixes_the_api_path(server: FakeHttpServer) -> None:
    await call_api(
        _settings(server.port, url_base="/sabnzbd"), SabRequest((("mode", "version"),)), 5.0
    )
    assert urlsplit(server.requests[0]["path"]).path == "/sabnzbd/api"


async def test_an_nzb_is_posted_as_a_multipart_file(server: FakeHttpServer) -> None:
    request = SabRequest(
        (("mode", "addfile"), ("nzbname", "T-FICTIF")), ("T-FICTIF.nzb", b"<nzb/>")
    )
    await call_api(_settings(server.port), request, 5.0)
    body = server.requests[0]["body"]
    assert 'name="name"; filename="T-FICTIF.nzb"' in body and "<nzb/>" in body
    assert 'name="mode"' in body and "addfile" in body


async def test_an_http_401_is_auth_failed(server: FakeHttpServer) -> None:
    server.status = 401
    reply = await call_api(_settings(server.port), SabRequest((("mode", "queue"),)), 5.0)
    assert reply.diagnostic == "auth_failed"


async def test_an_http_403_with_a_text_body_is_auth_failed(server: FakeHttpServer) -> None:
    # SABnzbd 5 answers a wrong (or NZB-only) API key with 403 "API Key Incorrect", in plain text.
    server.status = 403
    server.body = b"API Key Incorrect"
    reply = await call_api(_settings(server.port), SabRequest((("mode", "get_cats"),)), 5.0)
    assert reply.diagnostic == "auth_failed"


async def test_another_http_status_is_http_error(server: FakeHttpServer) -> None:
    server.status = 404
    reply = await call_api(_settings(server.port), SabRequest((("mode", "queue"),)), 5.0)
    assert (reply.diagnostic, reply.http_status, reply.body) == ("http_error", 404, None)


async def test_a_reply_over_the_cap_is_invalid(server: FakeHttpServer) -> None:
    server.body = b"x" * 2048
    reply = await call_api(
        _settings(server.port), SabRequest((("mode", "queue"),)), 5.0, max_bytes=1024
    )
    assert reply.diagnostic == "invalid_response"


async def test_a_closed_port_is_connection_refused() -> None:
    probe = FakeHttpServer().start()
    port = probe.port
    probe.stop()
    reply = await call_api(_settings(port), SabRequest((("mode", "version"),)), 5.0)
    assert reply.diagnostic == "connection_refused"


def test_the_request_repr_shows_only_its_mode() -> None:
    request = SabRequest((("mode", "addfile"), ("password", "MDP-FICTIF")), ("x.nzb", b"<nzb/>"))
    assert repr(request) == "SabRequest(mode='addfile')"
