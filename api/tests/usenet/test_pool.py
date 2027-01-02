"""The connection pool: reuse, retries on another connection, limits (R26.9)."""

import asyncio

import pytest
from pydantic import SecretStr

from app.settings_models import UsenetSettings
from app.usenet.errors import NntpCommandError, RequestFailedError, SearchFailedError
from app.usenet.nntp_client import NntpConnection
from app.usenet.pool import ConnectionPool
from tests.usenet.corpus import PASSWORD, USER
from tests.usenet.fake_news import FakeArticle, FakeGroup, FakeNews, fake_server_for


def group() -> FakeGroup:
    return FakeGroup(
        "alt.test", [FakeArticle(n, f"s{n}", "p", 1_800_000_000, f"i{n}@x") for n in range(1, 101)]
    )


def pool_for(server: FakeNews, size: int = 3, retries: int = 3) -> ConnectionPool:
    settings = UsenetSettings(
        host="127.0.0.1", port=server.port, ssl=False, username=USER, password=SecretStr(PASSWORD)
    )

    async def factory() -> NntpConnection:
        return await NntpConnection.open(settings, timeout=0.5, connect_timeout=2.0)

    return ConnectionPool(factory, size, retries=retries, retry_delay=0)


async def fetch_block(connection: NntpConnection) -> bytes:
    await connection.ensure_group("alt.test")
    return await connection.fetch("XHDR Subject 1-10", compressed=False)


async def test_a_connection_is_reused_between_commands() -> None:
    async with fake_server_for(group()) as server:
        pool = pool_for(server)
        for _ in range(5):
            await pool.run(fetch_block)
        assert server.connections_opened == 1
        assert len(server.group_commands()) == 1  # the group stays selected
        await pool.close()


async def test_the_pool_never_opens_more_connections_than_its_size() -> None:
    async with fake_server_for(group(), delay=0.05) as server:
        pool = pool_for(server, size=3)
        await asyncio.gather(*(pool.run(fetch_block) for _ in range(12)))
        assert server.max_open <= 3
        assert server.connections_opened == 3
        await pool.close()


async def test_a_command_that_broke_its_connection_is_retried_on_another_one() -> None:
    async with fake_server_for(group(), drop_next=1) as server:
        pool = pool_for(server)
        block = await pool.run(fetch_block)
        assert block.count(b"\r\n") == 10
        assert server.connections_opened == 2
        await pool.close()


async def test_a_command_that_keeps_failing_fails_the_search_after_its_retries() -> None:
    async with fake_server_for(group(), drop_next=10) as server:
        pool = pool_for(server, retries=3)
        with pytest.raises(SearchFailedError):
            await pool.run(fetch_block)
        assert len(server.data_commands()) == 3
        await pool.close()


async def test_a_request_can_be_limited_to_fewer_attempts_than_the_retries() -> None:
    async with fake_server_for(group(), drop_next=10) as server:
        pool = pool_for(server, retries=3)
        with pytest.raises(RequestFailedError):
            await pool.run(fetch_block, attempts=1)
        assert len(server.data_commands()) == 1
        await pool.close()


async def test_more_attempts_than_the_retries_are_never_made() -> None:
    async with fake_server_for(group(), drop_next=10) as server:
        pool = pool_for(server, retries=2)
        with pytest.raises(RequestFailedError):
            await pool.run(fetch_block, attempts=9)
        assert len(server.data_commands()) == 2
        await pool.close()


async def test_a_refused_command_is_not_retried_and_keeps_its_connection() -> None:
    async with fake_server_for(group(), works={"XOVER"}) as server:
        pool = pool_for(server)
        with pytest.raises(NntpCommandError):
            await pool.run(fetch_block)
        await pool.run(lambda connection: connection.fetch("XOVER 1-3", compressed=False))
        assert server.connections_opened == 1
        await pool.close()


async def test_a_server_limit_lowers_the_pool_size_instead_of_failing() -> None:
    async with fake_server_for(group(), max_connections=2, delay=0.05) as server:
        pool = pool_for(server, size=5)
        await asyncio.gather(*(pool.run(fetch_block) for _ in range(10)))
        assert pool.size == 2
        assert server.max_open == 2
        await pool.close()


async def test_a_server_that_accepts_no_connection_fails_the_search() -> None:
    async with fake_server_for(group(), max_connections=0) as server:
        pool = pool_for(server)
        with pytest.raises(SearchFailedError):
            await pool.run(fetch_block)


async def test_a_cancelled_command_does_not_leave_its_connection_in_the_pool() -> None:
    hold = asyncio.Event()
    async with fake_server_for(group(), hold=hold) as server:
        pool = pool_for(server)
        task = asyncio.create_task(pool.run(fetch_block))
        await asyncio.sleep(0.1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        hold.set()
        await pool.run(fetch_block)
        assert server.connections_opened == 2
        await pool.close()


async def test_closing_the_pool_closes_every_connection() -> None:
    async with fake_server_for(group()) as server:
        pool = pool_for(server)
        await asyncio.gather(*(pool.run(fetch_block) for _ in range(3)))
        await pool.close()
        await asyncio.sleep(0.1)
        assert server.connections_open == 0


async def test_an_unreachable_server_is_retried_then_fails() -> None:
    server = fake_server_for(group())
    async with server:
        port = server.port
    server.port = port
    pool = pool_for(server, retries=2)
    with pytest.raises(SearchFailedError):
        await pool.run(fetch_block)
