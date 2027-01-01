"""NNTP connection test against local fake servers (plain and TLS). No real network."""

import asyncio
import socket
import ssl
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.nntp_check import check_nntp
from app.settings_models import UsenetSettings
from tests.net_fakes import FakeNntpServer, SelfSignedCert, free_port, make_self_signed_cert

Starter = Callable[..., FakeNntpServer]

USER = "nntp-user-fictif"
PASSWORD = "nntp-pass-fictif"


async def _commands(server: FakeNntpServer, count: int) -> list[str]:
    """Commands seen by the server (it handles them in its own thread: wait for the last)."""
    for _ in range(100):
        if len(server.commands) >= count:
            break
        await asyncio.sleep(0.02)
    return server.commands


def _settings(port: int, *, ssl_on: bool = False, host: str = "127.0.0.1") -> UsenetSettings:
    return UsenetSettings(
        host=host, port=port, ssl=ssl_on, username=USER, password=SecretStr(PASSWORD)
    )


@pytest.fixture
def servers() -> Iterator[list[FakeNntpServer]]:
    started: list[FakeNntpServer] = []
    yield started
    for server in started:
        server.stop()


@pytest.fixture
def start(servers: list[FakeNntpServer]) -> Starter:
    def make(**kwargs: Any) -> FakeNntpServer:
        server = FakeNntpServer(**kwargs).start()
        servers.append(server)
        return server

    return make


@pytest.fixture
def cert(tmp_path: Path) -> SelfSignedCert:
    return make_self_signed_cert(tmp_path / "tls")


async def test_user_then_password_accepted_is_ok(start: Starter) -> None:
    server = start()
    result = await check_nntp(_settings(server.port))
    assert result.ok is True
    assert result.diagnostic_code == "ok"
    assert await _commands(server, 3) == ["AUTHINFO", "AUTHINFO", "QUIT"]


async def test_user_accepted_without_password_is_ok(start: Starter) -> None:
    server = start(user_reply="281 welcome")
    assert (await check_nntp(_settings(server.port))).ok is True
    assert await _commands(server, 2) == ["AUTHINFO", "QUIT"]


async def test_greeting_201_posting_prohibited_is_accepted(start: Starter) -> None:
    server = start(greeting="201 no posting")
    assert (await check_nntp(_settings(server.port))).ok is True


async def test_authentication_failure_481(start: Starter) -> None:
    server = start(pass_reply="481 authentication failed")
    result = await check_nntp(_settings(server.port))
    assert (result.ok, result.diagnostic_code) == (False, "auth_failed")


async def test_greeting_502_is_the_too_many_connections_diagnostic(start: Starter) -> None:
    server = start(greeting="502 too many connections")
    result = await check_nntp(_settings(server.port))
    assert (result.ok, result.diagnostic_code) == (False, "too_many_connections")
    assert "502" in result.message


async def test_502_after_authinfo_is_also_too_many_connections(start: Starter) -> None:
    server = start(user_reply="502 max connections reached")
    assert (await check_nntp(_settings(server.port))).diagnostic_code == "too_many_connections"


async def test_other_greeting_code_is_reported_by_code_only(start: Starter) -> None:
    server = start(greeting="400 service unavailable")
    result = await check_nntp(_settings(server.port))
    assert result.diagnostic_code == "unexpected_greeting"
    assert "400" in result.message


async def test_garbage_greeting_is_a_protocol_error(start: Starter) -> None:
    server = start(greeting="hello there")
    assert (await check_nntp(_settings(server.port))).diagnostic_code == "protocol_error"


async def test_server_banner_text_is_never_returned(start: Starter) -> None:
    banner = "BANNER-TEXT-FICTIF account jane@example.invalid"
    for greeting, user_reply, pass_reply in [
        (f"400 {banner}", "381 x", "281 x"),
        ("200 ok", f"502 {banner}", "281 x"),
        ("200 ok", "381 x", f"481 {banner}"),
        ("200 ok", "381 x", f"999 {banner}"),
    ]:
        server = start(greeting=greeting, user_reply=user_reply, pass_reply=pass_reply)
        result = await check_nntp(_settings(server.port))
        assert "BANNER-TEXT-FICTIF" not in result.model_dump_json()
        assert "example.invalid" not in result.model_dump_json()


async def test_result_never_contains_the_credentials(start: Starter) -> None:
    server = start(pass_reply="481 no")
    dump = (await check_nntp(_settings(server.port))).model_dump_json()
    assert USER not in dump
    assert PASSWORD not in dump


async def test_result_only_has_the_three_documented_keys(start: Starter) -> None:
    server = start()
    result = await check_nntp(_settings(server.port))
    assert set(result.model_dump()) == {"ok", "diagnostic_code", "message"}


async def test_silent_server_gives_a_timeout(start: Starter) -> None:
    server = start(greeting=None)
    result = await check_nntp(_settings(server.port), timeout=0.3)
    assert (result.ok, result.diagnostic_code) == (False, "timeout")


async def test_refused_connection(start: Starter) -> None:
    result = await check_nntp(_settings(free_port()))
    assert (result.ok, result.diagnostic_code) == (False, "connection_refused")


async def test_unresolvable_host_is_host_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fail(*args: object, **kwargs: object) -> None:
        raise socket.gaierror("name resolution failed")

    monkeypatch.setattr("asyncio.open_connection", fail)
    result = await check_nntp(_settings(563, host="news.example.invalid"))
    assert result.diagnostic_code == "host_unreachable"


async def test_empty_greeting_line_is_a_protocol_error(start: Starter) -> None:
    server = start(greeting="")
    # An empty greeting line is a bare CRLF: not a reply code.
    assert (await check_nntp(_settings(server.port))).diagnostic_code == "protocol_error"


@pytest.mark.parametrize("missing", [{"host": None}, {"username": None}, {"password": None}])
async def test_incomplete_settings_are_not_tested(missing: dict[str, None]) -> None:
    base = {"host": "news.example.invalid", "username": USER, "password": SecretStr(PASSWORD)}
    settings = UsenetSettings(**{**base, **missing})
    assert (await check_nntp(settings)).diagnostic_code == "not_configured"


# --- TLS ------------------------------------------------------------------------------------


async def test_tls_handshake_with_a_trusted_certificate_succeeds(
    start: Starter, cert: SelfSignedCert
) -> None:
    server = start(tls=cert)
    context = ssl.create_default_context(cadata=cert.cert_pem)
    result = await check_nntp(_settings(server.port, ssl_on=True), ssl_context=context)
    assert result.ok is True
    assert await _commands(server, 3) == ["AUTHINFO", "AUTHINFO", "QUIT"]


async def test_untrusted_certificate_is_a_certificate_diagnostic(
    start: Starter, cert: SelfSignedCert
) -> None:
    server = start(tls=cert)
    result = await check_nntp(_settings(server.port, ssl_on=True))  # system trust store
    assert (result.ok, result.diagnostic_code) == (False, "tls_certificate")
    assert server.commands == []  # credentials were never sent


async def test_certificate_for_another_name_is_refused(
    start: Starter, cert: SelfSignedCert
) -> None:
    server = start(tls=cert)
    context = ssl.create_default_context(cadata=cert.cert_pem)
    result = await check_nntp(
        _settings(server.port, ssl_on=True, host="localhost"), ssl_context=context
    )
    assert result.diagnostic_code == "tls_certificate"
    assert server.commands == []


async def test_ssl_enabled_against_a_plain_server_is_a_tls_error(start: Starter) -> None:
    server = start()
    result = await check_nntp(_settings(server.port, ssl_on=True), timeout=3)
    assert result.diagnostic_code in ("tls_error", "connection_closed")
    assert "AUTHINFO" not in server.commands  # the handshake failed before any credential
