"""Reading headers from a group: subject scans, date probes and overviews (R24.5, R24.6).

`HeaderProfile` is the result of the negotiation (capabilities.py): which command reads the
subjects and the dates, which one reads the overviews, and whether XFEATURE COMPRESS GZIP is
on. `HeaderSource` runs those commands through the connection pool, on the group searched.

A header command answers `number SP value` lines; an overview command answers tab-separated
lines `number, Subject, From, Date, Message-ID, References, :bytes, :lines, ...` (RFC 3977
order). The scan of a chunk never splits the block into lines and never copies it: the block
is searched for the name (ASCII, case ignored) and only the lines around a match are read.
A reply is never kept: a scan returns the matching headers and the block is dropped.
"""

import re
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from email.utils import mktime_tz, parsedate_tz
from statistics import median_low
from time import monotonic
from typing import TypeVar

from app.usenet.command_race import CommandRaces
from app.usenet.concurrency import gather_all
from app.usenet.errors import NntpCommandError, RequestFailedError, SearchFailedError
from app.usenet.nntp_client import MAX_LINE_BYTES, GroupInfo, NntpConnection, Sink, split_block
from app.usenet.pool import ConnectionPool
from app.usenet.post_assembly import Overview

T = TypeVar("T")

HEADER_COMMANDS = ("XZHDR", "XHDR", "HDR")
OVERVIEW_COMMANDS = ("XZVER", "XOVER", "OVER")
ALWAYS_COMPRESSED = ("XZHDR", "XZVER")
_MESSAGE_ID = re.compile(r"^<[^<>\s]{1,995}>$")
MAX_OVERVIEW_SPAN = 5000
MAX_OVERVIEW_GAP = 200
MIN_SPLIT_SIZE = 200
"""A range of fewer articles than twice this is never split: its retries are the last word."""
DATE_WINDOWS = (21, 201, 2001)
"""Widths of the article windows read to date a position, tried in turn until one answers."""


@dataclass(frozen=True)
class Variant:
    """One way to run a header command: its name and the framing of its reply.

    `XZHDR` / `XZVER` are compressed on any connection. `XHDR` / `XOVER` are compressed only on
    a connection where `XFEATURE COMPRESS GZIP` was enabled (and then always: the switch cannot
    be undone), so a plain read of them needs a connection where it was not enabled."""

    command: str
    compressed: bool

    @property
    def connection_gzip(self) -> bool | None:
        """Whether the connection must have XFEATURE COMPRESS GZIP on (True), off (False), or
        whether it does not matter (None: the command always answers compressed)."""
        return None if self.command in ALWAYS_COMPRESSED else self.compressed

    def describe(self) -> str:
        gzip = " (gzip)" if self.compressed and self.command not in ALWAYS_COMPRESSED else ""
        return f"{self.command}{gzip}"


@dataclass(frozen=True)
class HeaderProfile:
    """The commands chosen for this server (same for every connection of the run).

    `subject_command`, `date_command` and `overview_command` are the preferred ones (the
    compressed ones when the server has them); `plain_subject` and `plain_overview` are the
    plain alternatives that also work, when the preferred ones are compressed: the live race
    of R24.5 picks between the two."""

    xfeature: bool
    subject_command: str
    date_command: str
    overview_command: str
    plain_subject: str | None = None
    plain_overview: str | None = None

    def compressed(self, command: str) -> bool:
        """True when the reply of `command` uses the compressed framing on this profile."""
        return command in ALWAYS_COMPRESSED or self.xfeature

    @property
    def subject_variant(self) -> Variant:
        return Variant(self.subject_command, self.compressed(self.subject_command))

    @property
    def date_variant(self) -> Variant:
        return Variant(self.date_command, self.compressed(self.date_command))

    @property
    def overview_variant(self) -> Variant:
        return Variant(self.overview_command, self.compressed(self.overview_command))

    @property
    def plain_subject_variant(self) -> Variant | None:
        """The plain subject command, only when the preferred one is compressed."""
        if self.plain_subject and self.subject_variant.compressed:
            return Variant(self.plain_subject, False)
        return None

    @property
    def plain_overview_variant(self) -> Variant | None:
        if self.plain_overview and self.overview_variant.compressed:
            return Variant(self.plain_overview, False)
        return None

    @property
    def overviews_compressed(self) -> bool:
        """True when the overview command answers compressed: reading it over a whole range
        costs about three times the bytes of a subject command, not ten times."""
        return self.overview_variant.compressed

    def describe(self) -> str:
        gzip = " with XFEATURE COMPRESS GZIP" if self.xfeature else ""
        return (
            f"subjects {self.subject_command}, dates {self.date_command}, "
            f"overviews {self.overview_command}{gzip}"
        )


def range_command(command: str, first: int, last: int, field: str | None) -> str:
    """Command text for a range: `XHDR Subject 1-9`, or `XOVER 1-9` for an overview command."""
    prefix = f"{command} {field} " if command in HEADER_COMMANDS else f"{command} "
    return f"{prefix}{first}-{last}"


def parse_date(value: str) -> int | None:
    """Unix time of an RFC 5322 date, None when unreadable."""
    parsed = parsedate_tz(value.strip())
    if parsed is None:
        return None
    try:
        return int(mktime_tz(parsed))
    except OverflowError, ValueError, OSError:
        return None


def parse_overview_line(line: str) -> tuple[int, str, Overview] | None:
    """(number, subject, overview) of an overview line, None when it does not have the shape."""
    fields = line.split("\t")
    if len(fields) < 7 or not fields[0].isdigit():
        return None
    message_id = fields[4].strip()
    if not _MESSAGE_ID.match(message_id) or not fields[6].strip().isdigit():
        return None
    overview = Overview(
        message_id=message_id[1:-1],
        poster=sys.intern(fields[2].strip()),  # one string for the thousands of the same poster
        date=parse_date(fields[3]) or 0,
        size=int(fields[6].strip()),
    )
    return int(fields[0]), fields[1], overview


def is_overview_line(line: str) -> bool:
    return parse_overview_line(line) is not None


class LineMatcher:
    """Case-insensitive substring match of the searched name in the subject only."""

    def __init__(self, needle: str) -> None:
        if not needle:
            raise ValueError("the searched name is empty")
        self._needle = needle.casefold()
        self._pattern = (
            re.compile(re.escape(needle.encode("ascii")), re.IGNORECASE)
            if needle.isascii()
            else None
        )

    def matches(self, subject: str) -> bool:
        return self._needle in subject.casefold()

    def candidate_lines(self, block: bytes) -> list[bytes]:
        """Lines of the block that may match (a prefilter: the caller checks the subject).

        The block is searched where it is, without a lower-cased copy: the lines of a block
        are only extracted around the matches."""
        if self._pattern is None:
            return split_block(block)
        lines: list[bytes] = []
        end = 0
        for found in self._pattern.finditer(block):
            if found.start() < end:
                continue  # another match of a line already taken
            start = block.rfind(b"\n", 0, found.start()) + 1
            end = block.find(b"\n", found.end())
            if end < 0:
                end = len(block)
            lines.append(block[start:end].rstrip(b"\r"))
        return lines


def matching_headers(
    block: bytes, matcher: LineMatcher, *, overview: bool
) -> list[tuple[int, str, Overview | None]]:
    """(number, subject, overview) of every line of the block whose subject matches."""
    hits: list[tuple[int, str, Overview | None]] = []
    for raw in matcher.candidate_lines(block):
        line = raw.decode("utf-8", "replace")
        if overview:
            parsed = parse_overview_line(line)
            if parsed and matcher.matches(parsed[1]):
                hits.append(parsed)
            continue
        number, _, subject = line.partition(" ")
        if number.isdigit() and matcher.matches(subject):
            hits.append((int(number), subject, None))
    return hits


class HeaderScanner:
    """Finds the matching headers of a reply while it arrives (its `feed` is a `Sink`).

    A reply of thousands of lines is never held: each part is searched as it comes, only the
    end of the part (an unfinished line) is kept for the next one, and what is kept of a
    match is its number, subject and overview."""

    def __init__(self, matcher: LineMatcher, *, overview: bool) -> None:
        self._matcher = matcher
        self._overview = overview
        self._tail = b""
        self.hits: list[tuple[int, str, Overview | None]] = []

    def feed(self, data: bytes) -> None:
        data = self._tail + data if self._tail else data
        cut = data.rfind(b"\n") + 1
        self._tail = data[cut:] if len(data) - cut <= MAX_LINE_BYTES else b""
        if cut:
            self.hits += matching_headers(data[:cut], self._matcher, overview=self._overview)

    def finish(self) -> list[tuple[int, str, Overview | None]]:
        """The matches once the whole reply was fed (a last line may lack its line break)."""
        if self._tail:
            self.hits += matching_headers(self._tail, self._matcher, overview=self._overview)
            self._tail = b""
        return self.hits


def parse_dates(block: bytes, *, overview: bool) -> list[int]:
    """Unix times of a date block (header lines, or overview lines), unreadable ones dropped."""
    dates: list[int] = []
    for raw in split_block(block):
        line = raw.decode("utf-8", "replace")
        if overview:
            fields = line.split("\t")
            value = fields[3] if len(fields) > 3 else ""
        else:
            number, _, value = line.partition(" ")
            if not number.isdigit():
                continue
        if (moment := parse_date(value)) is not None:
            dates.append(moment)
    return dates


def overview_ranges(numbers: list[int]) -> list[tuple[int, int]]:
    """Ranges that cover the article numbers with few requests (gaps up to MAX_OVERVIEW_GAP
    are read through, ranges stay within MAX_OVERVIEW_SPAN)."""
    ranges: list[tuple[int, int]] = []
    for number in sorted(set(numbers)):
        if (
            ranges
            and number - ranges[-1][1] <= MAX_OVERVIEW_GAP
            and number - ranges[-1][0] < MAX_OVERVIEW_SPAN
        ):
            ranges[-1] = (ranges[-1][0], number)
        else:
            ranges.append((number, number))
    return ranges


class HeaderSource:
    """Header commands on one group, through the pool.

    The command of a read is the winner of the races of the run (`CommandRaces`, R24.5) or the
    preferred one of the profile; each read asks the pool for a connection with the framing
    that command needs."""

    def __init__(
        self,
        pool: ConnectionPool,
        profile: HeaderProfile,
        group: str,
        races: CommandRaces | None = None,
    ) -> None:
        self._pool = pool
        self._profile = profile
        self._group = group
        self._races = races or CommandRaces.without_race(profile)
        self.info = GroupInfo(0, 0, 0)

    @property
    def cheap_overviews(self) -> bool:
        """True when a whole range can be read with the overview command (R24.4)."""
        return self._profile.overviews_compressed

    async def _run(
        self,
        operation: Callable[[NntpConnection], Awaitable[T]],
        attempts: int | None = None,
        gzip: bool | None = None,
    ) -> T:
        """Run on a pooled connection; a refused header command fails the search."""
        try:
            return await self._pool.run(operation, attempts=attempts, gzip=gzip)
        except NntpCommandError as error:
            raise SearchFailedError(
                f"The server refused a header command (reply {error.code})"
            ) from None

    async def _block(
        self,
        connection: NntpConnection,
        variant: Variant,
        first: int,
        last: int,
        field: str | None,
        sink: Sink | None = None,
    ) -> bytes:
        await connection.ensure_group(self._group)
        return await connection.fetch(
            range_command(variant.command, first, last, field),
            compressed=variant.compressed,
            sink=sink,
        )

    async def select(self) -> GroupInfo:
        """GROUP on one connection: the article range of the group."""

        async def operation(connection: NntpConnection) -> GroupInfo:
            return await connection.group(self._group)

        self.info = await self._pool.run(operation)
        return self.info

    async def _in_halves(
        self,
        first: int,
        last: int,
        read: Callable[[int, int, int | None], Awaitable[list[T]]],
    ) -> list[T]:
        """Read a range with `read(first, last, attempts)`; a range that fails is split.

        A server may stall on one exact range and answer its two halves, so a range is tried
        once; when that fails it is read as two halves, each tried the same way, down to
        ranges of `MIN_SPLIT_SIZE` articles, which get all the configured retries."""
        size = last - first + 1
        if size < 2 * MIN_SPLIT_SIZE:
            return await read(first, last, None)
        try:
            return await read(first, last, 1)
        except RequestFailedError:
            middle = first + size // 2
            halves: list[list[T]] = [[], []]

            async def half(index: int, low: int, high: int) -> None:
                halves[index] = await self._in_halves(low, high, read)

            await gather_all([half(0, first, middle - 1), half(1, middle, last)])
            return halves[0] + halves[1]

    async def scan(
        self, first: int, last: int, matcher: LineMatcher, *, overviews: bool = False
    ) -> list[tuple[int, str, Overview | None]]:
        """Headers of the articles first..last whose subject matches.

        With `overviews` the overview command reads the range, so every match comes with its
        Message-ID, size, date and poster and needs no later read (R24.5). The command is
        the winner of its race, or takes part in the race: a read that went through in one
        piece is timed on its connection and counts for it."""
        race = self._races.of(overviews=overviews)
        ticket = race.pick()
        variant = ticket.variant
        timings: list[float] = []

        async def read(
            low: int, high: int, attempts: int | None
        ) -> list[tuple[int, str, Overview | None]]:
            async def operation(
                connection: NntpConnection,
            ) -> list[tuple[int, str, Overview | None]]:
                scanner = HeaderScanner(matcher, overview=variant.command in OVERVIEW_COMMANDS)
                await connection.ensure_group(self._group)
                began = monotonic()
                await self._block(connection, variant, low, high, "Subject", scanner.feed)
                timings.append(monotonic() - began)
                return scanner.finish()

            return await self._run(operation, attempts, variant.connection_gzip)

        found = await self._in_halves(first, last, read)
        if len(timings) == 1:  # a range that had to be split or retried says nothing
            race.record(ticket, last - first + 1, timings[0])
        return found

    async def dates_in(self, first: int, last: int) -> list[int]:
        """Unix dates of the articles first..last that have a readable one."""
        variant = self._profile.date_variant

        async def operation(connection: NntpConnection) -> bytes:
            return await self._block(connection, variant, first, last, "Date")

        block = await self._run(operation, None, variant.connection_gzip)
        return parse_dates(block, overview=variant.command in OVERVIEW_COMMANDS)

    async def date_at(self, number: int) -> int | None:
        """Date of a position: the median date of the articles around it (a forged date is
        outvoted), the window widening until some article answers. None when none does."""
        for width in DATE_WINDOWS:
            first = max(self.info.low, number - width // 2)
            last = min(self.info.high, first + width - 1)
            if first > last:
                return None
            dates = await self.dates_in(first, last)
            if dates:
                return median_low(dates)
        return None

    async def overviews(self, numbers: list[int]) -> dict[int, Overview]:
        """Overview of the given article numbers (an article that is gone is missing)."""
        wanted = set(numbers)
        found: dict[int, Overview] = {}
        variant = self._races.overviews.current

        async def read(low: int, high: int, attempts: int | None) -> list[None]:
            async def operation(connection: NntpConnection) -> bytes:
                return await self._block(connection, variant, low, high, None)

            block = await self._run(operation, attempts, variant.connection_gzip)
            for raw in split_block(block):
                parsed = parse_overview_line(raw.decode("utf-8", "replace"))
                if parsed and parsed[0] in wanted:
                    found[parsed[0]] = parsed[2]
            return []

        async def one(first: int, last: int) -> None:
            await self._in_halves(first, last, read)

        await gather_all([one(first, last) for first, last in overview_ranges(numbers)])
        return found
