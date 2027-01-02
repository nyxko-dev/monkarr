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
    ) -> None:
        self._factory = factory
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

    async def _acquire(self) -> NntpConnection:
        while True:
            async with self._changed:
                while True:
                    if self._closed:
                        raise SearchFailedError("The search was stopped")
                    if self._idle:
                        return self._idle.pop()
                    if self._open < self._limit:
                        self._open += 1
                        break
                    await self._changed.wait()
            try:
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
        self, operation: Callable[[NntpConnection], Awaitable[T]], *, attempts: int | None = None
    ) -> T:
        """Run `operation` on a connection, retrying on another one if the connection breaks.

        NntpCommandError (a refusal) is not retried: it goes to the caller, the connection
        stays in the pool. Raises RequestFailedError when every attempt failed: the
        configured retries, or `attempts` when fewer are wanted.
        """
        tries = self._retries if attempts is None else min(attempts, self._retries)
        for attempt in range(1, tries + 1):
            try:
                connection = await self._acquire()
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
