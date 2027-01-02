"""From a time window to article numbers (R24.2).

The window margins of the settings (R4.9) only bound the search: they are turned into two
article numbers by searching on the article number with the dates of the headers. A probe
never trusts one article: the date of a position is the median date of a small window of
articles around it (`HeaderSource.date_at`), so a forged date is outvoted.

The search is a k-ary search (a plain binary search when one probe at a time is possible):
each round probes one position per connection of the pool (`parallel`, at most
`MAX_PROBES_PER_ROUND`), all at once. The first round does not start from the oldest article
of the group (a 2008 low end would waste rounds): it probes positions at growing distances
(x4) from the newest articles, where a window is. The two bounds are searched at the same
time, half of the probes each. No interpolation is used: the dates of a group are too noisy
for it to converge.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.search_window import SearchWindow
from app.usenet.sampler import BOUND_RESOLUTION, DEFAULT_TUNING, GALLOP_START, Tuning

GALLOP_FACTOR = 4
MAX_PROBES_PER_ROUND = 32
"""Upper bound of the probes of one round: the connections available, never more than this."""
SECONDS_PER_HOUR = 3600
SECONDS_PER_DAY = 86_400

DateAt = Callable[[int], Awaitable[int | None]]
"""Date (Unix seconds) of an article position, None when nothing there can be dated."""


@dataclass(frozen=True)
class TimeWindow:
    """Unix times: start and end of the window, and the reference moment of the post."""

    start: int
    end: int
    reference: int


@dataclass(frozen=True)
class ArticleRange:
    """Article numbers to read (inclusive) and where the reference moment probably is."""

    first: int
    last: int
    reference: int


def window_times(window: SearchWindow) -> TimeWindow:
    """The time window of a run (R4.5, R4.6).

    With a post timestamp: `timestamp - back .. timestamp + forward`, around the timestamp.
    With a day only: midnight UTC of the day minus the back margin to the end of the day
    (24 h later) plus the forward margin, around noon of that day.
    """
    back = window.hours_back * SECONDS_PER_HOUR
    forward = window.hours_forward * SECONDS_PER_HOUR
    if window.timestamp is not None:
        return TimeWindow(window.timestamp - back, window.timestamp + forward, window.timestamp)
    midnight = int(
        datetime(window.day.year, window.day.month, window.day.day, tzinfo=UTC).timestamp()
    )
    return TimeWindow(
        midnight - back,
        midnight + SECONDS_PER_DAY + forward,
        midnight + SECONDS_PER_DAY // 2,
    )


@dataclass(frozen=True)
class Bracket:
    """The first article dated at or after a moment lies in (before, after].

    `before` is `low - 1` and `after` is `high + 1` while no probe says otherwise.
    """

    before: int
    after: int


def _even_points(before: int, after: int, count: int) -> list[int]:
    span = after - before
    points = {before + span * i // (count + 1) for i in range(1, count + 1)}
    return sorted(point for point in points if before < point < after)


def _gallop_points(before: int, after: int, count: int, from_high: bool, start: int) -> list[int]:
    distances = [start * GALLOP_FACTOR**i for i in range(count)]
    points = {after - d if from_high else before + d for d in distances}
    return sorted(point for point in points if before < point < after)


async def locate(
    date_at: DateAt,
    low: int,
    high: int,
    moment: int,
    *,
    parallel: int,
    from_high: bool,
    resolution: int = BOUND_RESOLUTION,
    gallop_start: int = GALLOP_START,
) -> Bracket:
    """Bracket the first article dated at or after `moment` in [low, high].

    `from_high` starts probing at growing distances from the newest article (else from
    `low`). Dates are assumed to grow with the article number, roughly: when two probes
    disagree the smallest position dated at or after `moment` bounds the answer.
    """
    before, after = low - 1, high + 1
    count = max(1, min(parallel, MAX_PROBES_PER_ROUND))
    first_round = True
    while after - before > resolution:
        points = (
            _gallop_points(before, after, count, from_high, gallop_start) if first_round else []
        )
        if not points:
            points = _even_points(before, after, count)
        first_round = False
        if not points:
            break
        dates = await asyncio.gather(*(date_at(point) for point in points))
        new_before, new_after = before, after
        for point, date in zip(points, dates, strict=True):
            if date is None:
                continue  # nothing to date there: this probe says nothing
            if date >= moment:
                new_after = point
                break
            new_before = point
        if (new_before, new_after) == (before, after):
            break  # no probe answered: stop with what is known
        before, after = new_before, new_after
    return Bracket(before, after)


async def find_article_range(
    date_at: DateAt,
    low: int,
    high: int,
    window: TimeWindow,
    *,
    parallel: int,
    tuning: Tuning = DEFAULT_TUNING,
) -> ArticleRange:
    """Article numbers of the window inside a group whose articles are `low..high`."""
    bounds = {
        "parallel": parallel,
        "resolution": tuning.bound_resolution,
        "gallop_start": tuning.gallop_start,
    }
    # The two bounds are searched at the same time, half of the connections each: a round
    # lasts as long as its slowest probe, so two searches side by side cost far less than
    # one after the other. Both gallop from the newest articles (a window is near them).
    bounds["parallel"] = max(1, parallel // 2)
    async with asyncio.TaskGroup() as group:
        start_task = group.create_task(
            locate(date_at, low, high, window.start, from_high=True, **bounds)
        )
        end_task = group.create_task(
            locate(date_at, low, high, window.end, from_high=True, **bounds)
        )
    first = max(low, start_task.result().before + 1)
    last = min(high, max(first, end_task.result().after))
    span = window.end - window.start
    fraction = (window.reference - window.start) / span if span > 0 else 0.5
    reference = first + round((last - first) * min(1.0, max(0.0, fraction)))
    return ArticleRange(first, last, reference)
