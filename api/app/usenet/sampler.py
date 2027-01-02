"""Progressive sampling plan and coverage bookkeeping (R24.3).

The window is turned into article numbers (window_bounds.py); it is then read by samples:

1. small probes (`PROBE_SIZE` articles) spread over the window with a stride, starting wide
   (`INITIAL_STRIDE`, less for a small window) and always ordered by distance from the
   reference moment of the post: the likeliest place is read first;
2. no hit: the stride is halved and the new offsets are probed, level after level;
3. once the stride is small (`SWEEP_STRIDE`) the rest of the window is read in chunks
   (`CHUNK_SIZE`), again nearest first.

Whatever the order, the whole window ends up read when nothing is found: a very short post is
never missed, it only costs more. `Coverage` remembers what was read so nothing is read twice.
"""

from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass

PROBE_SIZE = 1000
INITIAL_STRIDE = 200_000
SWEEP_STRIDE = 16 * PROBE_SIZE
CHUNK_SIZE = 25_000
REQUEST_SIZE = 2_500
"""Articles of one request around a hit: small enough to keep every connection busy and to
limit what is read past the post, large enough to amortize the latency of a request."""

MAX_REQUEST_SIZE = 20_000
"""Largest request around a hit when the server is fast enough for larger ones to pay."""

BOUND_RESOLUTION = 2000
"""A window bound is searched until it is known within this many articles."""
BOUND_FRACTION_DIVISOR = 100
"""The bounds are needed within 1 / this of the window (R24.2)."""
BOUND_STRIDE_DIVISOR = 4
"""... and never coarser than 1 / this of the first sampling stride."""
GALLOP_START = 40_000
"""Distance of the first probe of a bound search from its near end (then x4 each probe)."""


@dataclass(frozen=True)
class Tuning:
    """Sizes of the search. The defaults are for real groups; tests shrink them to run small."""

    probe_size: int = PROBE_SIZE
    initial_stride: int = INITIAL_STRIDE
    sweep_stride: int = SWEEP_STRIDE
    chunk_size: int = CHUNK_SIZE
    request_size: int = REQUEST_SIZE
    max_request_size: int = MAX_REQUEST_SIZE
    bound_resolution: int = BOUND_RESOLUTION
    gallop_start: int = GALLOP_START


DEFAULT_TUNING = Tuning()

Span = tuple[int, int]
"""Inclusive range of article numbers."""


@dataclass(frozen=True)
class Level:
    """One round of the plan: its ranges, nearest to the reference first."""

    kind: str
    """`probes` (sampling at `stride`) or `sweep` (everything left, in chunks)."""
    stride: int
    spans: list[Span]


class Coverage:
    """Set of article numbers already read, as sorted disjoint inclusive ranges."""

    def __init__(self) -> None:
        self._starts: list[int] = []
        self._ends: list[int] = []

    def add(self, first: int, last: int) -> None:
        if first > last:
            return
        # Ranges touching or overlapping [first, last] (adjacent integers merge too).
        index = bisect_right(self._ends, first - 2)
        end_index = index
        while end_index < len(self._starts) and self._starts[end_index] <= last + 1:
            first = min(first, self._starts[end_index])
            last = max(last, self._ends[end_index])
            end_index += 1
        self._starts[index:end_index] = [first]
        self._ends[index:end_index] = [last]

    def missing(self, first: int, last: int) -> list[Span]:
        """Parts of [first, last] not read yet, in order."""
        gaps: list[Span] = []
        cursor = first
        index = bisect_right(self._ends, first - 1)
        while cursor <= last and index < len(self._starts):
            if self._starts[index] > last:
                break
            if self._starts[index] > cursor:
                gaps.append((cursor, self._starts[index] - 1))
            cursor = max(cursor, self._ends[index] + 1)
            index += 1
        if cursor <= last:
            gaps.append((cursor, last))
        return gaps

    def region(self, number: int) -> Span | None:
        """The read range that contains `number`, if any."""
        index = bisect_right(self._starts, number) - 1
        if index >= 0 and self._ends[index] >= number:
            return self._starts[index], self._ends[index]
        return None

    @property
    def total(self) -> int:
        return sum(end - start + 1 for start, end in zip(self._starts, self._ends, strict=True))


def _nearest_first(spans: list[Span], reference: int) -> list[Span]:
    return sorted(spans, key=lambda span: abs((span[0] + span[1]) // 2 - reference))


def first_stride(window_size: int, tuning: Tuning) -> int:
    """Stride of the first sampling level: a fraction of a small window, never above the
    default, never below two probes."""
    return min(tuning.initial_stride, max(window_size // 8, 2 * tuning.probe_size))


def plan(first: int, last: int, reference: int, tuning: Tuning = DEFAULT_TUNING) -> Iterator[Level]:
    """The levels that read [first, last], nearest to `reference` first in each level.

    Probes are `PROBE_SIZE` articles from each offset; the sweep lists the whole window in
    chunks (the reader skips what the probes already covered).
    """
    stride = first_stride(last - first + 1, tuning)
    offsets = range(first, last + 1, stride)
    while stride > tuning.sweep_stride:
        spans = [(start, min(last, start + tuning.probe_size - 1)) for start in offsets]
        yield Level("probes", stride, _nearest_first(spans, reference))
        stride //= 2
        offsets = range(first + stride, last + 1, 2 * stride)
    chunks = [
        (start, min(last, start + tuning.chunk_size - 1))
        for start in range(first, last + 1, tuning.chunk_size)
    ]
    yield Level("sweep", tuning.chunk_size, _nearest_first(chunks, reference))
