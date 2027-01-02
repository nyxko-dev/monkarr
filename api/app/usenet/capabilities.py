"""Choice of the header commands of a server (R24.5).

A command can be advertised (or accepted) and still not work: XPAT never answers on some
providers, HDR and OVER answer 400 on others. So every candidate is tried for real on the
newest articles of the group and only a command whose answer has the expected shape is kept.

Preference for the subject scans and probes, heaviest traffic first:

1. `XZHDR Subject` (zlib stream);
2. `XFEATURE COMPRESS GZIP`, then `XHDR Subject` (the replies switch to the same framing);
3. `HDR` / `XHDR Subject` (plain);
4. the overview command itself (`XZVER`, `XOVER`, `OVER`).

The overviews (Message-ID, size, date, poster) of the matching articles, read once the
post is known, use `XZVER`, else `XOVER` (compressed after XFEATURE), else `OVER`.

The plain commands that work (`HDR` / `XHDR`, `OVER` / `XOVER`) are kept too, as alternatives
of the compressed ones that the live race of command_race.py may prefer. They are tested first:
XFEATURE COMPRESS GZIP cannot be undone on a connection, so a plain test must come before it.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.usenet.errors import NntpCommandError, NntpTransportError, SearchFailedError
from app.usenet.headers import (
    HEADER_COMMANDS,
    OVERVIEW_COMMANDS,
    HeaderProfile,
    is_overview_line,
    parse_dates,
    range_command,
)
from app.usenet.nntp_client import GroupInfo, NntpConnection, split_block

TEST_SPAN = 200
"""Newest articles read to test a command."""

OpenConnection = Callable[[], Awaitable[NntpConnection]]


@dataclass
class Negotiation:
    """The chosen profile, the group's article range and a healthy connection to reuse."""

    profile: HeaderProfile
    connection: NntpConnection
    info: GroupInfo


def _subject_block_ok(block: bytes, first: int, last: int) -> bool:
    for raw in split_block(block):
        number, _, subject = raw.decode("utf-8", "replace").partition(" ")
        if number.isdigit() and first <= int(number) <= last and subject.strip():
            return True
    return False


def _overview_block_ok(block: bytes) -> bool:
    return any(is_overview_line(raw.decode("utf-8", "replace")) for raw in split_block(block))


class _Session:
    """The negotiation connection; reopened if a test breaks it (while XFEATURE is off)."""

    def __init__(self, open_connection: OpenConnection, group: str) -> None:
        self._open = open_connection
        self._group = group
        self.connection: NntpConnection | None = None
        self.info = GroupInfo(0, 0, 0)
        self.first = 0
        self.last = 0

    async def ensure(self) -> NntpConnection:
        if self.connection is None or self.connection.closed:
            self.connection = await self._open()
        await self.connection.ensure_group(self._group)
        return self.connection

    async def start(self) -> frozenset[str]:
        connection = await self.ensure()
        capabilities = await connection.capabilities()
        self.info = await connection.group(self._group)
        self.last = self.info.high
        self.first = max(self.info.low, self.info.high - TEST_SPAN + 1)
        return capabilities

    async def discard(self) -> None:
        if self.connection is not None:
            self.connection.abort()
            self.connection = None

    async def _fetch(self, command: str, field: str | None, compressed: bool) -> bytes | None:
        """The block of a test command, None when the server refused it or broke."""
        try:
            connection = await self.ensure()
            return await connection.fetch(
                range_command(command, self.first, self.last, field), compressed=compressed
            )
        except NntpCommandError, NntpTransportError:
            return None

    async def subject_works(self, command: str, *, compressed: bool) -> bool:
        block = await self._fetch(command, "Subject", compressed)
        return block is not None and _subject_block_ok(block, self.first, self.last)

    async def date_works(self, command: str, *, compressed: bool) -> bool:
        block = await self._fetch(command, "Date", compressed)
        return block is not None and bool(parse_dates(block, overview=False))

    async def overview_works(self, command: str, *, compressed: bool) -> bool:
        block = await self._fetch(command, None, compressed)
        return block is not None and _overview_block_ok(block)

    async def enable_gzip(self) -> bool:
        try:
            connection = await self.ensure()
            return await connection.enable_compression()
        except NntpCommandError, NntpTransportError:
            return False


def _plain_order(advertised: frozenset[str], standard: str, legacy: str) -> tuple[str, str]:
    """Try the RFC 3977 command first when the server advertises it, else the legacy one."""
    return (standard, legacy) if standard in advertised else (legacy, standard)


async def negotiate(open_connection: OpenConnection, group: str) -> Negotiation:
    """Pick the commands on `group`. The returned connection is healthy and can join the pool.

    Raises SearchFailedError when no overview command works, NntpCommandError (411) when the
    group does not exist, and the connection errors of the first connection.
    """
    session = _Session(open_connection, group)
    try:
        capabilities = await session.start()
        if session.info.count <= 0 or session.info.high < session.info.low:
            # Nothing to test against: the caller sees the empty group and does not search.
            connection = await session.ensure()
            profile = HeaderProfile(False, "XHDR", "XHDR", "XOVER")
            return Negotiation(profile, connection, session.info)
        profile = await _choose(session, capabilities)
        connection = await session.ensure()
        return Negotiation(profile, connection, session.info)
    except BaseException:
        await session.discard()
        raise


async def _first_plain(session: _Session, order: tuple[str, str], *, overview: bool) -> str | None:
    """The first of `order` that answers on a connection without XFEATURE COMPRESS GZIP."""
    for command in order:
        works = (
            await session.overview_works(command, compressed=False)
            if overview
            else await session.subject_works(command, compressed=False)
        )
        if works:
            return command
    return None


async def _choose(session: _Session, capabilities: frozenset[str]) -> HeaderProfile:
    # The plain commands come first: XFEATURE COMPRESS GZIP cannot be undone on a connection,
    # so they are tested before any connection enables it.
    plain_overview = await _first_plain(
        session, _plain_order(capabilities, "OVER", "XOVER"), overview=True
    )
    plain_subject = await _first_plain(
        session, _plain_order(capabilities, "HDR", "XHDR"), overview=False
    )

    subject: str | None = None
    overview: str | None = None
    if await session.subject_works("XZHDR", compressed=True):
        subject = "XZHDR"
    if await session.overview_works("XZVER", compressed=True):
        overview = "XZVER"

    xfeature = False
    if subject is None and await session.enable_gzip():
        # The replies of XHDR and XOVER now use the compressed framing (on this connection).
        if await session.subject_works("XHDR", compressed=True):
            for candidate in ("XOVER", "XZVER"):
                if await session.overview_works(candidate, compressed=True):
                    subject, overview, xfeature = "XHDR", candidate, True
                    break
        if not xfeature:
            await session.discard()  # its framing is uncertain now: start again, plain

    compressed_overview = overview is not None
    compressed_subject = subject is not None
    overview = overview or plain_overview
    if overview is None:
        raise SearchFailedError("The server supports no usable overview command")
    subject = subject or plain_subject
    if subject is None:
        subject = overview  # last resort: scan the overviews themselves
    date_command = overview
    if subject in HEADER_COMMANDS and await session.date_works(
        subject, compressed=xfeature or subject == "XZHDR"
    ):
        date_command = subject
    assert subject in (*HEADER_COMMANDS, *OVERVIEW_COMMANDS)  # noqa: S101
    return HeaderProfile(
        xfeature,
        subject,
        date_command,
        overview,
        # The plain commands are alternatives only when the preferred ones are compressed.
        plain_subject=plain_subject if compressed_subject else None,
        plain_overview=plain_overview if compressed_overview else None,
    )
