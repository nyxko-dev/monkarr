"""The NNTP client against the fake server: framing, errors, desynchronization (R26.9)."""

import asyncio
import ssl
from pathlib import Path

import pytest
from pydantic import SecretStr

from app.settings_models import UsenetSettings
from app.usenet.errors import (
    NntpAuthError,
    NntpCommandError,
    NntpLimitError,
    NntpTransportError,
)
from app.usenet.nntp_client import PART_BYTES, NntpConnection, split_block
from tests.net_fakes import make_self_signed_cert
from tests.usenet.corpus import PASSWORD, USER
from tests.usenet.fake_news import FakeArticle, FakeGroup, FakeNews, fake_server_for


def small_group(count: int = 50) -> FakeGroup:
    return FakeGroup(
        "alt.test",
        [
            FakeArticle(n, f"subject {n}", "p@example.invalid", 1_800_000_000 + n, f"id{n}@x")
            for n in range(100, 100 + count)
        ],
    )


def settings_for(
    server: FakeNews, *, password: str = PASSWORD, ssl_on: bool = False
) -> UsenetSettings:
    return UsenetSettings(
        host="127.0.0.1",
        port=server.port,
        ssl=ssl_on,
        username=USER,
        password=SecretStr(password),
    )


async def connect(
    server: FakeNews, *, timeout: float = 2.0, context: ssl.SSLContext | None = None, **kw: object
) -> NntpConnection:
    return await NntpConnection.open(
        settings_for(server, ssl_on=context is not None, **kw),  # type: ignore[arg-type]
        timeout=timeout,
        connect_timeout=2.0,
        ssl_context=context,
    )


async def test_open_reads_the_greeting_and_authenticates() -> None:
    async with fake_server_for(small_group()) as server:
        connection = await connect(server)
        assert server.commands == ["AUTHINFO USER", "AUTHINFO PASS"]
        assert not connection.closed
        await connection.close()


async def test_a_wrong_password_is_an_auth_error() -> None:
    async with fake_server_for(small_group()) as server:
        with pytest.raises(NntpAuthError):
            await connect(server, password="wrong")


async def test_a_502_greeting_is_a_limit_error() -> None:
    async with fake_server_for(small_group(), max_connections=0) as server:
        with pytest.raises(NntpLimitError):
            await connect(server)


async def test_an_unreachable_server_is_a_transport_error() -> None:
    server = fake_server_for(small_group())
    async with server:
        port = server.port
    server.port = port
    with pytest.raises(NntpTransportError):
        await connect(server)


async def test_group_returns_the_article_range_and_remembers_the_selection() -> None:
    async with fake_server_for(small_group(50)) as server:
        connection = await connect(server)
        info = await connection.group("alt.test")
        assert (info.count, info.low, info.high) == (50, 100, 149)
        await connection.ensure_group("alt.test")
        assert len(server.group_commands()) == 1


async def test_an_unknown_group_is_a_refusal_and_the_connection_stays_usable() -> None:
    async with fake_server_for(small_group()) as server:
        connection = await connect(server)
        with pytest.raises(NntpCommandError) as refused:
            await connection.group("alt.nope")
        assert refused.value.code == 411
        assert not connection.closed
        await connection.group("alt.test")


async def test_a_plain_block_is_returned_up_to_its_terminator() -> None:
    async with fake_server_for(small_group(10)) as server:
        connection = await connect(server)
        await connection.group("alt.test")
        block = await connection.fetch("XHDR Subject 100-104", compressed=False)
        assert split_block(block) == [f"{n} subject {n}".encode() for n in range(100, 105)]


async def test_a_range_without_articles_is_an_empty_block_not_an_error() -> None:
    async with fake_server_for(small_group(10)) as server:
        connection = await connect(server)
        await connection.group("alt.test")
        assert await connection.fetch("XHDR Subject 500-600", compressed=False) == b""
        assert not connection.closed


@pytest.mark.parametrize(
    ("inside", "gzip_header"), [(True, False), (False, False), (True, True), (False, True)]
)
async def test_a_compressed_block_is_read_with_the_terminator_inside_or_after(
    inside: bool, gzip_header: bool
) -> None:
    async with fake_server_for(
        small_group(10), terminator_inside=inside, gzip_header=gzip_header
    ) as server:
        connection = await connect(server)
        await connection.group("alt.test")
        block = await connection.fetch("XZHDR Subject 100-104", compressed=True)
        assert len(split_block(block)) == 5
        # The connection is still in sync: a second command works.
        assert (
            len(split_block(await connection.fetch("XZHDR Subject 105-106", compressed=True))) == 2
        )


def big_group() -> FakeGroup:
    """About 1.5 MiB of header lines: several parts once decompressed."""
    return FakeGroup(
        "alt.test",
        [
            FakeArticle(n, f"subject {n} " + "x" * 200, "p@example.invalid", 1_800_000_000, f"i{n}")
            for n in range(1, 7001)
        ],
    )


@pytest.mark.parametrize("inside", [True, False], ids=["terminator-inside", "terminator-after"])
async def test_a_compressed_block_is_handed_to_the_sink_in_parts_and_not_kept(
    inside: bool,
) -> None:
    parts: list[bytes] = []
    async with fake_server_for(big_group(), terminator_inside=inside) as server:
        connection = await connect(server)
        await connection.group("alt.test")
        kept = await connection.fetch("XZHDR Subject 1-7000", compressed=True, sink=parts.append)
        whole = await connection.fetch("XZHDR Subject 1-7000", compressed=True)
        # The connection is in sync after both and the parts are the block, in order.
        assert kept == b""
        assert len(parts) > 3
        assert max(len(part) for part in parts) <= PART_BYTES
        assert b"".join(parts).startswith(whole)
        assert len(split_block(whole)) == 7000


async def test_a_plain_block_is_handed_to_the_sink_and_not_kept() -> None:
    parts: list[bytes] = []
    async with fake_server_for(small_group(10)) as server:
        connection = await connect(server)
        await connection.group("alt.test")
        kept = await connection.fetch("XHDR Subject 100-104", compressed=False, sink=parts.append)
    assert kept == b""
    assert split_block(b"".join(parts)) == [f"{n} subject {n}".encode() for n in range(100, 105)]


async def test_a_range_without_articles_never_calls_the_sink() -> None:
    parts: list[bytes] = []
    async with fake_server_for(small_group(10)) as server:
        connection = await connect(server)
        await connection.group("alt.test")
        await connection.fetch("XZHDR Subject 500-600", compressed=True, sink=parts.append)
    assert parts == []


async def test_after_xfeature_the_plain_commands_answer_compressed() -> None:
    async with fake_server_for(small_group(10)) as server:
        connection = await connect(server)
        await connection.group("alt.test")
        assert await connection.enable_compression()
        block = await connection.fetch("XHDR Subject 100-109", compressed=True)
        assert len(split_block(block)) == 10


async def test_a_refused_command_leaves_the_connection_usable() -> None:
    async with fake_server_for(small_group(10), works={"XHDR"}) as server:
        connection = await connect(server)
        await connection.group("alt.test")
        with pytest.raises(NntpCommandError) as refused:
            await connection.fetch("XZHDR Subject 100-104", compressed=True)
        assert refused.value.code == 400
        assert not connection.closed
        assert (
            len(split_block(await connection.fetch("XHDR Subject 100-101", compressed=False))) == 2
        )


async def test_a_corrupt_compressed_stream_closes_the_connection() -> None:
    async with fake_server_for(small_group(10), garbage_next=1) as server:
        connection = await connect(server)
        await connection.group("alt.test")
        with pytest.raises(NntpTransportError):
            await connection.fetch("XZHDR Subject 100-104", compressed=True)
        assert connection.closed


async def test_a_reply_cut_short_closes_the_connection() -> None:
    async with fake_server_for(small_group(10), drop_next=1) as server:
        connection = await connect(server)
        await connection.group("alt.test")
        with pytest.raises(NntpTransportError):
            await connection.fetch("XHDR Subject 100-104", compressed=False)
        assert connection.closed


async def test_a_command_the_server_never_answers_times_out_and_closes_the_connection() -> None:
    async with fake_server_for(small_group(10), silent={"XPAT", "XHDR"}) as server:
        connection = await connect(server, timeout=0.3)
        await connection.group("alt.test")
        with pytest.raises(NntpTransportError):
            await connection.fetch("XHDR Subject 100-104", compressed=False)
        assert connection.closed


async def test_a_cancelled_command_closes_the_connection() -> None:
    hold = asyncio.Event()
    async with fake_server_for(small_group(10), hold=hold) as server:
        connection = await connect(server, timeout=5)
        await connection.group("alt.test")
        task = asyncio.create_task(connection.fetch("XHDR Subject 100-104", compressed=False))
        await asyncio.sleep(0.1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert connection.closed
        hold.set()


async def test_a_closed_connection_refuses_further_commands() -> None:
    async with fake_server_for(small_group(10)) as server:
        connection = await connect(server)
        connection.abort()
        with pytest.raises(NntpTransportError):
            await connection.group("alt.test")


async def test_a_command_with_a_line_break_is_never_sent() -> None:
    async with fake_server_for(small_group(10)) as server:
        connection = await connect(server)
        with pytest.raises(NntpTransportError):
            await connection.group("alt.test\r\nQUIT")
        assert not any(command.startswith("QUIT") for command in server.commands)


async def test_a_session_lost_in_the_middle_is_a_transport_error() -> None:
    async with fake_server_for(small_group(10)) as server:
        connection = await connect(server)
        server.expire_next = 1
        with pytest.raises(NntpTransportError):
            await connection.group("alt.test")
        assert connection.closed


async def test_capabilities_are_the_upper_cased_labels() -> None:
    async with fake_server_for(small_group(), advertise=["hdr", "OVER MSGID"]) as server:
        connection = await connect(server)
        assert {"HDR", "OVER", "VERSION"} <= set(await connection.capabilities())


def test_split_block_removes_dot_stuffing() -> None:
    assert split_block(b"..dotted\r\nplain\r\n") == [b".dotted", b"plain"]
    assert split_block(b"") == []


async def test_a_large_plain_block_is_read_in_linear_time() -> None:
    group = FakeGroup(
        "alt.big",
        [FakeArticle(n, f"s{n}", "p", 1_800_000_000, f"i{n}@x") for n in range(1, 150_001)],
    )
    async with fake_server_for(group) as server:
        connection = await connect(server, timeout=10)
        await connection.group("alt.big")
        started = asyncio.get_running_loop().time()
        block = await connection.fetch("XHDR Subject 1-150000", compressed=False)
        assert len(split_block(block)) == 150_000
        assert asyncio.get_running_loop().time() - started < 5


async def test_the_tls_certificate_is_verified(tmp_path: Path) -> None:
    cert = make_self_signed_cert(tmp_path)
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(cert.cert_file, cert.key_file)
    async with fake_server_for(small_group(), tls=server_context) as server:
        trusting = ssl.create_default_context(cafile=str(cert.cert_file))
        connection = await connect(server, context=trusting)
        assert not connection.closed
        connection.abort()
        with pytest.raises(NntpTransportError):  # the default store does not know this CA
            await connect(server, context=ssl.create_default_context())


async def test_a_reply_line_over_the_limit_is_refused() -> None:
    async with fake_server_for(small_group(), long_group_reply=True) as server:
        connection = await connect(server)
        with pytest.raises(NntpTransportError):
            await connection.group("alt.test")
        assert connection.closed


async def test_a_block_that_inflates_over_the_limit_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.usenet.nntp_client.MAX_BLOCK_BYTES", 200)
    async with fake_server_for(small_group(50)) as server:
        connection = await connect(server)
        await connection.group("alt.test")
        with pytest.raises(NntpTransportError):
            await connection.fetch("XZHDR Subject 100-149", compressed=True)
        assert connection.closed
