"""A fake NNTP server for the native search tests (in-process, never any real network).

It serves synthetic groups and speaks the commands the engine uses: CAPABILITIES, AUTHINFO,
GROUP, XHDR / HDR, XOVER / OVER, XZHDR / XZVER (zlib streams) and XFEATURE COMPRESS GZIP. Its
options reproduce what real servers do: commands that are refused (400), accepted but never
answered, compressed framing with the terminator inside or after the stream, a limit of
connections (502), connections dropped in the middle of a reply and slow servers.
Everything it records (commands, connections) is public for the assertions.
"""

import asyncio
import contextlib
import gzip
import ssl
import threading
import zlib
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from email.utils import formatdate

ALL_COMMANDS = frozenset({"XZHDR", "XZVER", "XFEATURE", "XHDR", "XOVER", "HDR", "OVER"})
PLAIN_ARTICLE_DELAY = {"XHDR": 2e-5, "HDR": 2e-5, "XOVER": 2e-5, "OVER": 2e-5}
"""Cost of a plain reply per article on a slow link: a compressed one then wins the race."""


@dataclass
class FakeArticle:
    number: int
    subject: str
    poster: str
    date: int
    message_id: str
    size: int = 700_000


class FakeGroup:
    """Articles of a group, numbered upward; numbers may have holes."""

    def __init__(self, name: str, articles: list[FakeArticle]) -> None:
        self.name = name
        self.articles = sorted(articles, key=lambda article: article.number)
        self.numbers = [article.number for article in self.articles]

    @property
    def low(self) -> int:
        return self.numbers[0] if self.numbers else 0

    @property
    def high(self) -> int:
        return self.numbers[-1] if self.numbers else 0

    def between(self, first: int, last: int) -> list[FakeArticle]:
        return self.articles[bisect_left(self.numbers, first) : bisect_right(self.numbers, last)]


@dataclass
class FakeNews:
    """The server. Options are plain attributes, changed by the tests before or during a run."""

    groups: dict[str, FakeGroup] = field(default_factory=dict)
    username: str = "user-fictif"
    password: str = "secret-fictif"
    works: set[str] = field(default_factory=lambda: set(ALL_COMMANDS))
    """Commands that answer properly; the others answer `refused_reply`."""
    refused_reply: str = "400 command not available"
    silent: set[str] = field(default_factory=set)
    """Commands accepted but never answered (like XPAT on some providers)."""
    advertise: list[str] = field(default_factory=lambda: ["VERSION 2", "READER"])
    terminator_inside: bool = True
    gzip_header: bool = False
    max_connections: int | None = None
    delay: float = 0.0
    """Seconds before answering a header command."""
    article_delay: dict[str, float] = field(default_factory=dict)
    """Seconds per article before a header reply, by the command as the server frames its
    reply: `XZHDR`, `XZVER`, `XHDR`, `XOVER`... for the plain ones and `XHDR+GZIP`,
    `XOVER+GZIP`... after XFEATURE COMPRESS GZIP. It models the throughput of a connection:
    by default a plain reply costs more than a compressed one (more bytes), like on a slow
    link (`PLAIN_ARTICLE_DELAY`); a test that wants the opposite throttles the compressed
    commands."""
    drop_next: int = 0
    """The next N header commands get a truncated reply and a closed connection."""
    garbage_next: int = 0
    """The next N header commands get a status line then data that is not a valid stream."""
    hide_fields: set[str] = field(default_factory=set)
    """Header fields answered `(none)` (lower case names, e.g. `date`)."""
    long_group_reply: bool = False
    """GROUP is answered by a reply line far over any sane length."""
    expire_next: int = 0
    """The next N commands after the login are answered 480 (the session expired)."""
    stall_ranges: set[tuple[int, int]] = field(default_factory=set)
    """Exact ranges (first, last) of header commands that are accepted and never answered."""
    stall_once_length: int = 0
    """The first header command for exactly this many articles is never answered."""
    hold: asyncio.Event | None = None
    """When set, header commands wait for it before answering."""
    tls: ssl.SSLContext | None = None

    commands: list[str] = field(default_factory=list)
    framings: list[tuple[str, bool]] = field(default_factory=list)
    """(verb, session in XFEATURE COMPRESS GZIP mode) of every header command answered."""
    connections_opened: int = 0
    connections_open: int = 0
    connections_closed: int = 0
    max_open: int = 0
    refused_connections: int = 0
    articles_served: int = 0
    port: int = 0
    _server: asyncio.Server | None = None
    _writers: set[asyncio.StreamWriter] = field(default_factory=set)
    _loop: asyncio.AbstractEventLoop | None = None
    _thread: threading.Thread | None = None

    # --- life cycle -------------------------------------------------------------------------

    async def start(self) -> FakeNews:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0, ssl=self.tls)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
        for writer in list(self._writers):
            writer.transport.abort()
        self._writers.clear()

    async def __aenter__(self) -> FakeNews:
        return await self.start()

    async def __aexit__(self, *_: object) -> None:
        await self.stop()

    @contextlib.contextmanager
    def in_thread(self) -> Iterator[FakeNews]:
        """Serve from another thread and event loop (for the TestClient, which has its own)."""
        ready = threading.Event()

        def run() -> None:
            loop = asyncio.new_event_loop()
            self._loop = loop
            asyncio.set_event_loop(loop)
            loop.run_until_complete(self.start())
            ready.set()
            loop.run_forever()

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()
        assert ready.wait(5)
        try:
            yield self
        finally:
            assert self._loop is not None
            asyncio.run_coroutine_threadsafe(self.stop(), self._loop).result(5)
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(5)

    def group_commands(self) -> list[str]:
        return [command for command in self.commands if command.startswith("GROUP")]

    def data_commands(self) -> list[str]:
        verbs = ("XZHDR", "XZVER", "XHDR", "XOVER", "HDR", "OVER")
        return [command for command in self.commands if command.split(" ")[0] in verbs]

    def count(self, verb: str) -> int:
        return sum(1 for command in self.commands if command.split(" ")[0] == verb)

    # --- protocol ---------------------------------------------------------------------------

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.connections_opened += 1
        if self.max_connections is not None and self.connections_open >= self.max_connections:
            self.refused_connections += 1
            writer.write(b"502 too many connections\r\n")
            await writer.drain()
            writer.close()
            return
        self.connections_open += 1
        self.max_open = max(self.max_open, self.connections_open)
        self._writers.add(writer)
        try:
            await self._serve(reader, writer)
        except ConnectionError, asyncio.IncompleteReadError, ssl.SSLError:
            pass
        finally:
            self.connections_open -= 1
            self.connections_closed += 1
            self._writers.discard(writer)
            writer.transport.abort()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.write(b"200 fake news ready\r\n")
        await writer.drain()
        state = _Session(reader=reader)
        while line := await reader.readline():
            text = line.decode("utf-8", "replace").rstrip("\r\n")
            verb, _, rest = text.partition(" ")
            verb = verb.upper()
            if verb == "AUTHINFO":
                self.commands.append(f"AUTHINFO {rest.split(' ')[0].upper()}")
            else:
                self.commands.append(text)
            if verb == "QUIT":
                writer.write(b"205 bye\r\n")
                await writer.drain()
                return
            if not await self._dispatch(state, verb, rest, writer):
                return

    async def _dispatch(
        self, state: _Session, verb: str, rest: str, writer: asyncio.StreamWriter
    ) -> bool:
        """Answer one command; False ends the connection."""
        if verb == "AUTHINFO":
            return await self._auth(state, rest, writer)
        if not state.authenticated:
            return await self._reply(writer, "480 authentication required")
        if self.expire_next > 0:
            self.expire_next -= 1
            return await self._reply(writer, "480 authentication required")
        if verb == "CAPABILITIES":
            lines = ["VERSION 2", *self.advertise]
            writer.write(b"101 capabilities\r\n" + _plain(lines))
        elif verb == "GROUP":
            return await self._group(state, rest, writer)
        elif verb == "DATE":
            return await self._reply(writer, "111 20270101000000")
        elif verb == "XFEATURE":
            if "XFEATURE" not in self.works:
                return await self._reply(writer, self.refused_reply)
            state.gzip = True
            return await self._reply(writer, "290 feature enabled")
        elif verb in ALL_COMMANDS:
            return await self._data(state, verb, rest, writer)
        else:
            return await self._reply(writer, "500 unknown command")
        await writer.drain()
        return True

    async def _auth(self, state: _Session, rest: str, writer: asyncio.StreamWriter) -> bool:
        kind, _, value = rest.partition(" ")
        if kind.upper() == "USER":
            state.user = value
            return await self._reply(writer, "381 password required")
        if state.user == self.username and value == self.password:
            state.authenticated = True
            return await self._reply(writer, "281 authentication accepted")
        return await self._reply(writer, "481 authentication failed")

    async def _group(self, state: _Session, rest: str, writer: asyncio.StreamWriter) -> bool:
        group = self.groups.get(rest.strip())
        if group is None:
            return await self._reply(writer, "411 no such group")
        state.group = group
        if self.long_group_reply:
            return await self._reply(writer, "211 " + "x" * 40_000)
        count = len(group.numbers)
        return await self._reply(writer, f"211 {count} {group.low} {group.high} {group.name}")

    async def _data(
        self, state: _Session, verb: str, rest: str, writer: asyncio.StreamWriter
    ) -> bool:
        if verb not in self.works:
            return await self._reply(writer, self.refused_reply)
        if verb in self.silent and not await self._wait(state, asyncio.Event()):
            return False
        if self.hold is not None and not await self._wait(state, self.hold):
            return False
        if self.delay and not await self._wait(state, None, self.delay):
            return False
        if state.group is None:
            return await self._reply(writer, "412 no newsgroup selected")
        overview = verb in ("XOVER", "OVER", "XZVER")
        field_name = "" if overview else rest.split(" ")[0]
        span = rest if overview else rest.partition(" ")[2]
        try:
            first, _, last = span.partition("-")
            low, high = int(first), int(last or first)
        except ValueError:
            return await self._reply(writer, "501 syntax error")
        if (low, high) in self.stall_ranges and not await self._wait(state, asyncio.Event()):
            return False
        if self.stall_once_length and high - low + 1 == self.stall_once_length:
            self.stall_once_length = 0
            if not await self._wait(state, asyncio.Event()):
                return False
        articles = state.group.between(low, high)
        if not articles:
            return await self._reply(writer, "423 no articles in that range")
        self.framings.append((verb, state.gzip))
        framing = verb + ("+GZIP" if state.gzip and verb not in ("XZHDR", "XZVER") else "")
        if (pause := self.article_delay.get(framing, 0.0) * len(articles)) and not (
            await self._wait(state, None, pause)
        ):
            return False
        lines = [self._line(article, field_name, overview) for article in articles]
        self.articles_served += len(articles)
        code = "224" if overview else ("225" if verb == "HDR" else "221")
        if self.drop_next > 0:
            self.drop_next -= 1
            writer.write(f"{code} follows\r\n".encode() + _plain(lines)[:50])
            await writer.drain()
            return False
        if self.garbage_next > 0:
            self.garbage_next -= 1
            compressed = verb in ("XZHDR", "XZVER") or state.gzip
            writer.write(f"{code} follows\r\n".encode() + (b"\x00garbage" if compressed else b"x"))
            await writer.drain()
            return False
        writer.write(f"{code} follows\r\n".encode())
        if verb in ("XZHDR", "XZVER") or state.gzip:
            writer.write(self._compress(lines))
        else:
            writer.write(_plain(lines))
        await writer.drain()
        return True

    @staticmethod
    async def _wait(
        state: _Session, event: asyncio.Event | None, seconds: float | None = None
    ) -> bool:
        """Wait for `event` (or `seconds`); False when the client hung up first."""
        assert state.reader is not None
        gate = asyncio.ensure_future(event.wait() if event else asyncio.sleep(seconds or 0))
        hung_up = asyncio.ensure_future(state.reader.read(1))
        done, _ = await asyncio.wait({gate, hung_up}, return_when=asyncio.FIRST_COMPLETED)
        pending = [task for task in (gate, hung_up) if task not in done]
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)  # the reader is free again
        return gate in done

    def _compress(self, lines: list[str]) -> bytes:
        payload = "".join(f"{line}\r\n" for line in lines).encode()
        if self.terminator_inside:
            payload += b".\r\n"
        packed = gzip.compress(payload) if self.gzip_header else zlib.compress(payload)
        return packed if self.terminator_inside else packed + b".\r\n"

    def _line(self, article: FakeArticle, field_name: str, overview: bool) -> str:
        date = formatdate(article.date, usegmt=True)
        if overview:
            return "\t".join(
                [
                    str(article.number),
                    article.subject,
                    article.poster,
                    date,
                    f"<{article.message_id}>",
                    "",
                    str(article.size),
                    "100",
                    "Xref: fake group:1",
                ]
            )
        value = {"subject": article.subject, "date": date, "from": article.poster}
        name = field_name.lower()
        shown = "(none)" if name in self.hide_fields else value.get(name, "(none)")
        return f"{article.number} {shown}"

    @staticmethod
    async def _reply(writer: asyncio.StreamWriter, text: str) -> bool:
        writer.write(f"{text}\r\n".encode())
        await writer.drain()
        return True


@dataclass
class _Session:
    authenticated: bool = False
    user: str = ""
    group: FakeGroup | None = None
    gzip: bool = False
    reader: asyncio.StreamReader | None = None


def _plain(lines: list[str]) -> bytes:
    """A multi-line block with dot-stuffing and the terminator."""
    body = "".join(("." + line if line.startswith(".") else line) + "\r\n" for line in lines)
    return body.encode() + b".\r\n"


def fake_server_for(*groups: FakeGroup, **options: object) -> FakeNews:
    server = FakeNews(groups={group.name: group for group in groups})
    for name, value in options.items():
        setattr(server, name, value)
    return server


Hook = Callable[[FakeNews], None]
