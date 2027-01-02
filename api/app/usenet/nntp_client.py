"""Asyncio NNTP client for the direct search (ADR 0002).

One `NntpConnection` is one authenticated session. It reads a reply only through its own
buffer, in linear time (the end of a multi-line block is searched from where the previous
read stopped), and it understands the two compressed framings used for headers:

- `XZHDR` / `XZVER`: the reply line is followed by a zlib stream;
- after `XFEATURE COMPRESS GZIP`, the replies of `XHDR` / `XOVER` use the same framing.

In both cases the terminating `.` line is inside the compressed data, or (without the
TERMINATOR option) right after the end of the stream: both are accepted.

Desynchronization is never tolerated: a connection whose reply was not read to its end
(timeout, cancellation, broken data) is closed at once and must not be reused. Only a
refusal (`NntpCommandError`) leaves the connection usable, because the reply was complete.
Secrets are only written to the socket, never stored in an error or a log. The TLS
certificate and the host name are verified.
"""

import asyncio
import contextlib
import ssl
import zlib
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from app.settings_models import UsenetSettings
from app.usenet.errors import (
    NntpAuthError,
    NntpCommandError,
    NntpError,
    NntpLimitError,
    NntpTransportError,
)

MAX_LINE_BYTES = 16 * 1024
MAX_BLOCK_BYTES = 256 * 1024 * 1024
"""Cap on the (decompressed) size of one reply block: a defense against a hostile server."""
READ_SIZE = 256 * 1024
PART_BYTES = 256 * 1024
"""Most decompressed bytes handed out at once: what a connection holds of a reply in flight."""
NO_SUCH_RANGE = 423
"""Reply of a header command for a range without any article: an empty block, not a failure."""
Sink = Callable[[bytes], None]
"""Receives the data of a reply block as it arrives (see `NntpConnection.fetch`)."""
_TERMINATOR = b".\r\n"
_BLOCK_END = b"\r\n.\r\n"


@dataclass(frozen=True)
class GroupInfo:
    """Answer of GROUP: estimated article count and the first and last article numbers."""

    count: int
    low: int
    high: int


def _status_code(line: bytes) -> int:
    head = line[:3]
    if len(head) < 3 or not head.isdigit() or (len(line) > 3 and line[3:4] != b" "):
        raise NntpTransportError("malformed reply")
    return int(head)


def split_block(data: bytes) -> list[bytes]:
    """Lines of a block (CRLF removed, dot-stuffing undone); the terminator is already gone."""
    if not data:
        return []
    lines = data.split(b"\r\n")
    if lines and lines[-1] == b"":
        lines.pop()
    if b"\r\n.." in data or data.startswith(b".."):
        lines = [line[1:] if line.startswith(b"..") else line for line in lines]
    return lines


class NntpConnection:
    """One authenticated connection. Not safe for concurrent use: one command at a time."""

    def __init__(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, timeout: float
    ) -> None:
        self._reader = reader
        self._writer = writer
        self._timeout = timeout
        self._buf = bytearray()
        self.closed = False
        self.group_name: str | None = None
        """Group currently selected on this connection (no GROUP before every command)."""
        self.compressed_replies = False
        """True after a successful XFEATURE COMPRESS GZIP."""

    # --- opening ----------------------------------------------------------------------------

    @classmethod
    async def open(
        cls,
        settings: UsenetSettings,
        *,
        timeout: float,
        connect_timeout: float,
        ssl_context: ssl.SSLContext | None = None,
    ) -> NntpConnection:
        """Connect, verify TLS and authenticate.

        Raises NntpLimitError (502: too many connections), NntpAuthError (credentials refused)
        or NntpTransportError (anything else).
        """
        if not settings.host or not settings.username or settings.password is None:
            raise NntpAuthError("the Usenet provider is incomplete")
        context = (ssl_context or ssl.create_default_context()) if settings.ssl else None
        try:
            async with asyncio.timeout(connect_timeout):
                reader, writer = await asyncio.open_connection(
                    settings.host,
                    settings.port,
                    ssl=context,
                    server_hostname=settings.host if context else None,
                    limit=MAX_LINE_BYTES * 4,
                )
        except (OSError, TimeoutError) as error:
            raise NntpTransportError("connection failed") from error
        connection = cls(reader, writer, timeout)
        try:
            async with asyncio.timeout(connect_timeout):
                await connection._handshake(settings.username, settings.password.get_secret_value())
        except BaseException as error:
            connection.abort()
            if isinstance(error, TimeoutError | OSError):
                raise NntpTransportError("handshake failed") from error
            raise
        return connection

    async def _handshake(self, user: str, password: str) -> None:
        greeting = _status_code(await self._read_line())
        if greeting == 502:
            raise NntpLimitError("the server refused the connection")
        if greeting not in (200, 201):
            raise NntpTransportError("unexpected greeting")
        reply = await self._raw_command(f"AUTHINFO USER {user}")
        if reply == 381:
            reply = await self._raw_command(f"AUTHINFO PASS {password}")
        if reply == 281:
            return
        if reply in (481, 482):
            raise NntpAuthError("authentication failed")
        if reply == 502:
            raise NntpLimitError("the server refused the connection")
        raise NntpTransportError("unexpected authentication reply")

    async def _raw_command(self, line: str) -> int:
        await self._send(line)
        return _status_code(await self._read_line())

    # --- low level I/O ----------------------------------------------------------------------

    def abort(self) -> None:
        """Close the socket at once; the connection is never used again."""
        self.closed = True
        with contextlib.suppress(Exception):
            self._writer.transport.abort()

    async def _send(self, line: str) -> None:
        if "\r" in line or "\n" in line:
            raise ValueError("an NNTP command is one line")
        self._writer.write(line.encode("utf-8") + b"\r\n")
        await self._writer.drain()

    async def _recv(self) -> bytes:
        """Read available bytes (waiting at most the command timeout for the server to speak)."""
        async with asyncio.timeout(self._timeout):
            data = await self._reader.read(READ_SIZE)
        if not data:
            raise NntpTransportError("connection closed by the server")
        return data

    async def _read_line(self) -> bytes:
        scanned = 0
        while True:
            end = self._buf.find(b"\r\n", scanned)
            if end >= 0:
                line = bytes(self._buf[:end])
                del self._buf[: end + 2]
                return line
            scanned = max(0, len(self._buf) - 1)
            if len(self._buf) > MAX_LINE_BYTES:
                raise NntpTransportError("reply line too long")
            self._buf += await self._recv()

    async def _read_plain_block(self) -> bytes:
        """A plain multi-line block up to the terminating `.` line; linear time."""
        scanned = 0
        while True:
            if self._buf.startswith(_TERMINATOR):
                del self._buf[: len(_TERMINATOR)]
                return b""
            end = self._buf.find(_BLOCK_END, max(0, scanned - len(_BLOCK_END)))
            if end >= 0:
                data = bytes(self._buf[: end + 2])
                del self._buf[: end + len(_BLOCK_END)]
                return data
            scanned = len(self._buf)
            if scanned > MAX_BLOCK_BYTES:
                raise NntpTransportError("reply block too large")
            self._buf += await self._recv()

    async def _read_compressed_block(self, sink: Sink | None = None) -> bytes:
        """A zlib (or gzip) stream; the terminating `.` line is inside it or right after it.

        With a `sink` the decompressed data is handed out part by part (at most `PART_BYTES`
        each) as it arrives and nothing is kept: the block is then returned empty."""
        inflater = zlib.decompressobj(zlib.MAX_WBITS | 32)  # zlib or gzip header
        parts: list[bytes] = []
        total = 0
        last = b""  # the end of the data, to find the terminator
        pending = bytes(self._buf)
        self._buf.clear()
        more = False  # the last part hit its size limit: the inflater may hold more output
        while not inflater.eof:
            if not pending and not more:
                pending = await self._recv()
            limit = min(PART_BYTES, MAX_BLOCK_BYTES - total + 1)
            out = inflater.decompress(pending, limit)
            more = len(out) >= limit
            total += len(out)
            if total > MAX_BLOCK_BYTES:
                raise NntpTransportError("reply block too large")
            last = (last + out)[-len(_BLOCK_END) :]
            if sink is None:
                parts.append(out)
            elif out:
                sink(out)
            pending = inflater.unconsumed_tail
        self._buf[:0] = inflater.unused_data
        data = b"".join(parts)
        if last.endswith(_BLOCK_END):
            return data[:-3]
        if last == _TERMINATOR and total == len(_TERMINATOR):
            return b""
        # Without the TERMINATOR option the terminator follows the end of the stream.
        if await self._read_line() != b".":
            raise NntpTransportError("missing terminator after the compressed data")
        return data

    @contextlib.asynccontextmanager
    async def _guard(self) -> AsyncIterator[None]:
        """Turn I/O failures into NntpTransportError and close the connection on any failure
        that leaves a reply partly read (timeout, cancellation, broken data)."""
        if self.closed:
            raise NntpTransportError("connection closed")
        try:
            yield
        except NntpCommandError:
            raise  # the reply was complete: the connection stays usable
        except NntpError as error:
            self.abort()
            if isinstance(error, NntpTransportError):
                raise
            raise NntpTransportError("unexpected failure") from error
        except BaseException as error:  # includes CancelledError: the reply is not read
            self.abort()
            if isinstance(error, OSError | TimeoutError | zlib.error | EOFError | ValueError):
                raise NntpTransportError("I/O failure") from error
            raise

    # --- commands ---------------------------------------------------------------------------

    async def command(self, line: str) -> tuple[int, str]:
        """Send a command answered by one line; returns the code and the text."""
        async with self._guard():
            await self._send(line)
            reply = await self._read_line()
            code = _status_code(reply)
            self._check_session_reply(code)
            return code, reply[4:].decode("utf-8", "replace")

    def _check_session_reply(self, code: int) -> None:
        # 480 (authentication required), 481/482 and 502 in the middle of a session: the
        # session is gone; a new connection authenticates again.
        if code in (480, 481, 482, 502):
            raise NntpTransportError("the session was closed by the server")

    async def fetch(self, command: str, *, compressed: bool, sink: Sink | None = None) -> bytes:
        """Run a command answered by a 2xx line and a multi-line block; returns the raw block.

        423 (no article in the range) is an empty block. Any other non-2xx reply raises
        NntpCommandError. `compressed` says which framing the server uses for this command.
        With a `sink` the block is handed to it as it arrives, in parts, and is not kept:
        the return value is empty. A reply that fails after some parts were handed out leaves
        the sink with a partial block: the caller drops it with the failed command.
        """
        async with self._guard():
            await self._send(command)
            reply = await self._read_line()
            code = _status_code(reply)
            self._check_session_reply(code)
            if code == NO_SUCH_RANGE:
                return b""
            if not 200 <= code < 300:
                raise NntpCommandError(code)
            if compressed:
                return await self._read_compressed_block(sink)
            block = await self._read_plain_block()
            if sink is None:
                return block
            if block:
                sink(block)
            return b""

    async def group(self, name: str) -> GroupInfo:
        """Select a group (211); 411 (unknown group) raises NntpCommandError."""
        async with self._guard():
            await self._send(f"GROUP {name}")
            reply = await self._read_line()
            code = _status_code(reply)
            self._check_session_reply(code)
            if code != 211:
                raise NntpCommandError(code)
            fields = reply[4:].split()
            try:
                info = GroupInfo(int(fields[0]), int(fields[1]), int(fields[2]))
            except IndexError, ValueError:
                raise NntpTransportError("malformed GROUP reply") from None
            self.group_name = name
            return info

    async def ensure_group(self, name: str) -> None:
        """Select the group unless it already is (the selection survives between commands)."""
        if self.group_name != name:
            await self.group(name)

    async def capabilities(self) -> frozenset[str]:
        """Upper-cased capability labels (first word of each line); empty if unsupported."""
        async with self._guard():
            await self._send("CAPABILITIES")
            code = _status_code(await self._read_line())
            if code != 101:
                return frozenset()
            lines = split_block(await self._read_plain_block())
        labels = {line.split(b" ", 1)[0].decode("ascii", "replace").upper() for line in lines}
        return frozenset(label for label in labels if label)

    async def enable_compression(self) -> bool:
        """XFEATURE COMPRESS GZIP TERMINATOR; True when the server switched the framing."""
        code, _ = await self.command("XFEATURE COMPRESS GZIP TERMINATOR")
        self.compressed_replies = code == 290
        return self.compressed_replies

    async def close(self) -> None:
        """Polite QUIT, then close; never raises."""
        if not self.closed:
            with contextlib.suppress(Exception):
                async with asyncio.timeout(1):
                    await self._send("QUIT")
        self.abort()
