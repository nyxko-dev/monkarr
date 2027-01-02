"""Search of one group: sampling, then reading around the first hit (R24.3, R24.4).

`GroupSearch.run` reads the window of article numbers through `HeaderSource` and feeds every
matching header to a `PostAssembler`:

1. sampling levels (sampler.plan), their ranges spread over every connection, nearest to the
   reference moment first, until one range has a hit;
2. on a hit, everything around it is read in small requests with the overview command, outward
   on both sides on every connection, until a post is complete and one chunk without any
   match has been read beyond it on each side (or the window edge is reached);
3. without a hit the levels go on until the whole window has been read.

It never decides which post wins: that is the engine's job (tolerance, poster tie-break).
"""

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from app.redaction import EventLevel
from app.usenet.command_race import CommandRaces, spaced
from app.usenet.concurrency import gather_all
from app.usenet.headers import HeaderSource, LineMatcher
from app.usenet.post_assembly import PostAssembler
from app.usenet.request_sizer import RequestSizer
from app.usenet.sampler import DEFAULT_TUNING, Coverage, Level, Span, Tuning, plan
from app.usenet.window_bounds import ArticleRange

CLEAN_SIDE_SLOWDOWN = 4
"""A side that just read a clean chunk while the post is incomplete is read four times slower
than the other one (a gap in the upload is possible, a missing segment is likelier elsewhere)."""

Emit = Callable[[EventLevel, str], None]
"""Log sink: level (`info`, `warning`, `error`) and a fixed-format message."""


@dataclass
class ReadStats:
    articles: int = 0
    requests: int = 0
    sampling_seconds: float = 0.0
    """Wall time of the sampling levels, up to the hit (or the end of the window)."""
    around_seconds: float = 0.0
    """Wall time of the read around the hit."""


class GroupSearch:
    def __init__(
        self,
        source: HeaderSource,
        matcher: LineMatcher,
        assembler: PostAssembler,
        emit: Emit,
        *,
        width: Callable[[], int],
        tuning: Tuning = DEFAULT_TUNING,
        races: CommandRaces | None = None,
    ) -> None:
        self._source = source
        self._races = races
        self._matcher = matcher
        self._assembler = assembler
        self._emit = emit
        self._width = width
        self._tuning = tuning
        self._coverage = Coverage()
        self.stats = ReadStats()
        self._range = ArticleRange(0, -1, 0)

    @property
    def articles_covered(self) -> int:
        return self._coverage.total

    async def run(self, window: ArticleRange) -> None:
        """Fill the assembler from `window`; returns when a post is complete (and its
        surroundings read) or when the whole window has been read."""
        self._range = window
        started = time.monotonic()
        for level in plan(window.first, window.last, window.reference, self._tuning):
            anchor = await self._run_level(level)
            if anchor is None:
                continue
            self.stats.sampling_seconds = time.monotonic() - started
            region = self._coverage.region(anchor[0]) or anchor
            self._emit(
                "info",
                f"Hit in articles {anchor[0]}-{anchor[1]}: reading around it "
                f"({self._assembler.hit_count} matching header(s) so far)",
            )
            around = time.monotonic()
            await self._expand(region)
            self.stats.around_seconds = time.monotonic() - around
            return
        self.stats.sampling_seconds = time.monotonic() - started

    # --- reading ----------------------------------------------------------------------------

    async def _read_span(self, span: Span, *, overviews: bool = False) -> int:
        """Read what is not read yet in `span`; returns the new matching headers. Only the
        matching headers are kept, never the reply."""
        added = 0
        for first, last in self._coverage.missing(*span):
            found = await self._source.scan(first, last, self._matcher, overviews=overviews)
            for number, subject, overview in found:
                if self._assembler.add(number, subject, overview) is not None:
                    added += 1
            self._coverage.add(first, last)  # only once the reply was read to its end
            self.stats.articles += last - first + 1
            self.stats.requests += 1
        return added

    async def _run_level(self, level: Level) -> Span | None:
        """Read the ranges of a level on every connection, nearest first; stop launching new
        ones after the first range with a hit. Returns that range."""
        queue = deque(level.spans)
        anchor: Span | None = None
        read_before = self.stats.requests

        async def worker() -> None:
            nonlocal anchor
            while queue and anchor is None:
                span = queue.popleft()
                if await self._read_span(span) and anchor is None:
                    anchor = span

        await gather_all(worker() for _ in range(max(1, min(self._width(), len(queue)))))
        what = "probes" if level.kind == "probes" else "chunks"
        self._emit(
            "info",
            f"Sampling ({what}, stride {level.stride}): "
            f"{self.stats.requests - read_before}/{len(level.spans)} read, "
            f"{self._coverage.total} articles covered",
        )
        return anchor

    async def _expand(self, region: Span) -> None:
        """Read around the hit, outward on both sides, until the post is complete and the
        chunk beyond its edge is clean on each side (R24.4).

        Every connection takes the next small request of the side that is the least advanced
        (a side that just read a clean chunk advances four times slower), so nothing is read
        in advance of what the post needs: what is read past the post is at most the clean chunk
        and the requests in flight (of the size the throughput justified, at most
        `max_request_size` each)."""
        window = self._range
        sides = [_Side(True, region[0], window.first), _Side(False, region[1], window.last)]
        overviews = self._source.cheap_overviews
        started = self.stats.articles
        next_line = self._tuning.chunk_size
        sizer = RequestSizer(self._tuning.request_size, self._tuning.max_request_size, self._width)

        async def worker() -> None:
            nonlocal next_line
            while (side := self._next_side(sides)) is not None:
                size = self._request_size(side, sizer)
                span = side.take(size)
                whole = self._coverage.missing(*span) == [span]
                # While the command is still raced the requests use two commands: what they
                # measure says nothing about the size (the command is picked as they start).
                racing = self._races is not None and self._races.of(overviews=overviews).pending
                began = time.monotonic()
                await self._read_span(span, overviews=overviews)
                if whole and not racing:
                    sizer.record(size, span[1] - span[0] + 1, time.monotonic() - began)
                if self.stats.articles - started >= next_line:
                    next_line *= 2  # a short log, whatever the size of the post
                    self._log_progress(region, sizer.size)

        await gather_all(worker() for _ in range(max(1, self._width())))

    def _request_size(self, side: _Side, sizer: RequestSizer) -> int:
        """Articles of the next request of `side`: the size the throughput justifies while the
        side may still hold the post, the base size once the post is complete or this side
        is clean (so what is read past the post stays bounded, R24.4)."""
        if self._assembler.complete_posts() or self._is_clean(side):
            return sizer.base
        return sizer.size

    def _next_side(self, sides: list[_Side]) -> _Side | None:
        """The side to read next, None when nothing is left to read."""
        complete = bool(self._assembler.complete_posts())
        cost: dict[int, int] = {}
        for index, side in enumerate(sides):
            if not side.has_more:
                continue
            clean = self._is_clean(side)
            if complete and clean:
                continue
            cost[index] = side.extent * (CLEAN_SIDE_SLOWDOWN if clean else 1)
        if not cost:
            return None
        return sides[min(cost, key=lambda index: cost[index])]

    def _is_clean(self, side: _Side) -> bool:
        """True when the `chunk_size` articles read farthest from the hit, on this side, hold
        no match (only what is read without a hole counts)."""
        region = self._coverage.region(side.origin)
        if region is None:
            return False
        size = self._tuning.chunk_size
        if side.down:
            first, last = region[0], region[0] + size - 1
            return last < side.origin and self._assembler.count_in(first, last) == 0
        first, last = region[1] - size + 1, region[1]
        return first > side.origin and self._assembler.count_in(first, last) == 0

    def _log_progress(self, anchor: Span, request_size: int) -> None:
        region = self._coverage.region(anchor[0])
        first, last = region if region else anchor
        self._emit(
            "info",
            f"Reading around the hit: articles {first}-{last} read, "
            f"{self._assembler.hit_count} matching header(s), "
            f"requests of {spaced(request_size)}",
        )


@dataclass
class _Side:
    """One side of the expansion: `down` reads below the hit, else above it."""

    down: bool
    origin: int
    """First article of the read region on this side when the expansion began."""
    edge: int
    """Last article of the window on this side."""
    claimed: int = -1
    """Farthest article handed out to a request (the origin at first)."""

    def __post_init__(self) -> None:
        self.claimed = self.origin

    @property
    def has_more(self) -> bool:
        return self.claimed > self.edge if self.down else self.claimed < self.edge

    @property
    def extent(self) -> int:
        """Articles handed out on this side so far."""
        return abs(self.claimed - self.origin)

    def take(self, size: int) -> Span:
        """The next `size` articles on this side (fewer at the edge of the window)."""
        if self.down:
            top = self.claimed - 1
            bottom = max(self.edge, top - size + 1)
            self.claimed = bottom
            return bottom, top
        bottom = self.claimed + 1
        top = min(self.edge, bottom + size - 1)
        self.claimed = top
        return bottom, top
