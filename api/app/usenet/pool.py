"""Pool of NNTP connections with retries (R24.11).

The pool opens connections on demand up to the configured count and hands one out per
command. A command that fails because the connection broke (timeout, closed, refused
session) is retried on another connection, up to the configured number of attempts; only a
chunk that keeps failing makes the search fail. A connection is only returned to the pool
when its last reply was read to the end: any other connection is closed.

A server that refuses more connections (502) lowers the pool size to the number of
connections it accepted, as long as one works.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TypeVar

from app.usenet.errors import (
    NntpAuthError,
    NntpCommandError,
    NntpLimitError,
    NntpTransportError,
    RequestFailedError,
    SearchFailedError,
)
from app.usenet.nntp_client import NntpConnection

log = logging.getLogger("monkarr.usenet")

T = TypeVar("T")
ConnectionFactory = Callable[[], Awaitable[NntpConnection]]

DEFAULT_RETRY_DELAY_SECONDS = 0.25


class ConnectionPool:
    def __init__(
        self,
        factory: ConnectionFactory,
        size: int,
        *,
        retries: int,
        retry_delay: float = DEFAULT_RETRY_DELAY_SECONDS,
        compressed_factory: ConnectionFactory | None = None,
    ) -> None:
        self._factory = factory
        self._compressed_factory = compressed_factory
        self._limit = max(1, size)
        self._retries = max(1, retries)
        self._retry_delay = retry_delay
        self._idle: list[NntpConnection] = []
        self._open = 0
        self._changed = asyncio.Condition()
        self._closed = False

    @property
    def size(self) -> int:
        """Connections the pool may use at once (lowered when the server refuses more)."""
        return self._limit

    def adopt(self, connection: NntpConnection) -> None:
        """Take a connection that is already open and healthy (the one that negotiated)."""
        if self._open < self._limit and not connection.closed:
            self._open += 1
            self._idle.append(connection)
        else:
            connection.abort()

    def _take_idle(self, gzip: bool | None) -> NntpConnection | None:
        """An idle connection with the wanted framing (None: any)."""
        for index in range(len(self._idle) - 1, -1, -1):
            if gzip is None or self._idle[index].compressed_replies == gzip:
                return self._idle.pop(index)
        return None

    async def _acquire(self, gzip: bool | None) -> NntpConnection:
        """A connection for a command. `gzip` says whether XFEATURE COMPRESS GZIP must be on
        (True), must be off (False: it cannot be undone, so such a connection is never
        used for a plain read) or does not matter (None). Without a `compressed_factory`
        every connection is alike and the requirement is ignored."""
        if self._compressed_factory is None:
            gzip = None
        while True:
            async with self._changed:
                while True:
                    if self._closed:
                        raise SearchFailedError("The search was stopped")
                    if (idle := self._take_idle(gzip)) is not None:
                        return idle
                    if self._open < self._limit:
                        self._open += 1
                        break
                    if self._idle:
                        # Only connections of the other framing are idle: swap one for a
                        # connection of the wanted framing (its slot is reused).
                        self._idle.pop().abort()
                        break
                    await self._changed.wait()
            try:
                if gzip and self._compressed_factory is not None:
                    return await self._compressed_factory()
                return await self._factory()
            except NntpLimitError:
                async with self._changed:
                    self._open -= 1
                    if self._open < 1:
                        self._changed.notify_all()
                        raise SearchFailedError(
                            "The Usenet server refused the connection (too many connections?)"
                        ) from None
                    self._limit = self._open  # the server allows no more than this
                    self._changed.notify_all()
                log.info("usenet: the server accepts %d connection(s)", self._limit)
            except NntpAuthError:
                await self._forget_slot()
                raise SearchFailedError(
                    "Authentication failed: check the Usenet user name and password"
                ) from None
            except BaseException:
                await self._forget_slot()
                raise

    async def _forget_slot(self) -> None:
        async with self._changed:
            self._open -= 1
            self._changed.notify_all()

    async def _release(self, connection: NntpConnection) -> None:
        async with self._changed:
            if connection.closed or self._closed:
                connection.abort()
                self._open = max(0, self._open - 1)
            else:
                self._idle.append(connection)
            self._changed.notify_all()

    async def run(
        self,
        operation: Callable[[NntpConnection], Awaitable[T]],
        *,
        attempts: int | None = None,
        gzip: bool | None = None,
    ) -> T:
        """Run `operation` on a connection, retrying on another one if the connection breaks.

        NntpCommandError (a refusal) is not retried: it goes to the caller, the connection
        stays in the pool. Raises RequestFailedError when every attempt failed: the
        configured retries, or `attempts` when fewer are wanted. `gzip` is the framing the
        connection must have (see `_acquire`).
        """
        tries = self._retries if attempts is None else min(attempts, self._retries)
        for attempt in range(1, tries + 1):
            try:
                connection = await self._acquire(gzip)
            except NntpTransportError:
                await self._pause(attempt, tries)
                continue
            try:
                result = await operation(connection)
            except NntpCommandError:
                await self._release(connection)
                raise
            except NntpTransportError:
                connection.abort()
                await self._release(connection)
                await self._pause(attempt, tries)
                continue
            except BaseException:  # cancellation or a bug: the reply may be half read
                connection.abort()
                await asyncio.shield(self._release(connection))
                raise
            await self._release(connection)
            return result
        raise RequestFailedError("The Usenet server kept failing: a request failed after retries")

    async def _pause(self, attempt: int, tries: int) -> None:
        if attempt < tries and self._retry_delay > 0:
            await asyncio.sleep(self._retry_delay * attempt)

    async def close(self) -> None:
        """Close every connection (politely for the idle ones); in-flight ones are aborted."""
        self._closed = True
        idle, self._idle = self._idle, []
        self._open = 0
        for connection in idle:
            await connection.close()
        async with self._changed:
            self._changed.notify_all()
