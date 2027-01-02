"""From a time window to article numbers (R26.2): pure search on a synthetic date function."""

import asyncio
from datetime import UTC, date, datetime

import pytest

from app.search_window import SearchWindow
from app.usenet.window_bounds import (
    MAX_PROBES_PER_ROUND,
    DateAt,
    TimeWindow,
    find_article_range,
    locate,
    window_times,
)

BASE = 1_800_000_000


def make_date_at(*, low: int = 1, high: int = 1_000_000) -> tuple[list[int], DateAt]:
    """Dates grow by 2 s per article number; positions outside low..high cannot be dated."""
    calls: list[int] = []

    async def date_at(number: int) -> int | None:
        calls.append(number)
        return BASE + number * 2 if low <= number <= high else None

    return calls, date_at


async def test_locate_brackets_the_first_article_at_or_after_a_moment() -> None:
    calls, date_at = make_date_at()
    bracket = await locate(
        date_at,
        1,
        1_000_000,
        BASE + 2 * 400_000,
        parallel=4,
        from_high=True,
        resolution=100,
        gallop_start=5000,
    )
    assert bracket.before < 400_000 <= bracket.after
    assert bracket.after - bracket.before <= 100
    assert len(calls) < 60


async def test_locate_works_with_one_probe_at_a_time() -> None:
    _, date_at = make_date_at()
    bracket = await locate(
        date_at,
        1,
        1_000_000,
        BASE + 2 * 123_456,
        parallel=1,
        from_high=False,
        resolution=100,
        gallop_start=5000,
    )
    assert bracket.before < 123_456 <= bracket.after


async def test_a_moment_after_the_newest_article_is_bracketed_at_the_high_end() -> None:
    _, date_at = make_date_at()
    bracket = await locate(
        date_at,
        1,
        1_000_000,
        BASE + 10**9,
        parallel=4,
        from_high=True,
        resolution=100,
        gallop_start=5000,
    )
    assert bracket.after == 1_000_001
    assert bracket.before > 999_000


async def test_a_moment_before_the_oldest_article_is_bracketed_at_the_low_end() -> None:
    _, date_at = make_date_at()
    bracket = await locate(
        date_at,
        1,
        1_000_000,
        BASE - 10**9,
        parallel=4,
        from_high=True,
        resolution=100,
        gallop_start=5000,
    )
    assert bracket.before == 0
    assert bracket.after < 1000


async def test_probes_that_cannot_be_dated_are_ignored() -> None:
    async def date_at(number: int) -> int | None:
        return None if number % 2 == 0 else BASE + number

    bracket = await locate(
        date_at,
        1,
        100_000,
        BASE + 50_000,
        parallel=3,
        from_high=True,
        resolution=50,
        gallop_start=5000,
    )
    assert bracket.before < 50_001 <= bracket.after + 1


async def test_nothing_that_can_be_dated_leaves_the_whole_range() -> None:
    async def date_at(number: int) -> int | None:
        return None

    bracket = await locate(
        date_at, 1, 10_000, BASE, parallel=3, from_high=True, resolution=50, gallop_start=5000
    )
    assert (bracket.before, bracket.after) == (0, 10_001)


def test_the_window_of_a_timestamp_is_centered_on_it_with_the_timestamp_margins() -> None:
    window = SearchWindow(date(2026, 12, 25), 1, 2, timestamp=BASE)
    assert window_times(window) == TimeWindow(BASE - 3600, BASE + 7200, BASE)


def test_the_window_of_a_day_covers_the_24_hours_of_the_day_plus_margins() -> None:
    window = SearchWindow(date(2026, 12, 25), 6, 6)
    times = window_times(window)
    midnight = int(datetime(2026, 12, 25, tzinfo=UTC).timestamp())
    assert times.start == midnight - 6 * 3600
    assert times.end == midnight + 86_400 + 6 * 3600
    assert times.reference == midnight + 43_200


async def test_the_article_range_contains_the_window_and_the_reference_is_inside() -> None:
    _, date_at = make_date_at()
    window = TimeWindow(BASE + 2 * 300_000, BASE + 2 * 340_000, BASE + 2 * 320_000)
    found = await find_article_range(date_at, 1, 1_000_000, window, parallel=4)
    assert found.first <= 300_000
    assert found.last >= 340_000
    assert found.last - found.first < 60_000
    assert found.first <= found.reference <= found.last
    assert abs(found.reference - 320_000) < 3000


async def test_a_window_entirely_older_than_the_group_collapses_to_its_low_end() -> None:
    _, date_at = make_date_at(low=500_000, high=1_000_000)
    window = TimeWindow(BASE, BASE + 3600, BASE + 1800)
    found = await find_article_range(date_at, 500_000, 1_000_000, window, parallel=4)
    assert found.first == 500_000
    assert found.last < 510_000


@pytest.mark.parametrize("parallel", [1, 3, 8, 50])
async def test_the_number_of_probes_grows_slowly_with_the_group_size(parallel: int) -> None:
    calls, date_at = make_date_at(high=500_000_000)
    window = TimeWindow(BASE + 2 * 400_000_000, BASE + 2 * 400_100_000, BASE + 2 * 400_050_000)
    await find_article_range(date_at, 1, 500_000_000, window, parallel=parallel)
    assert len(calls) < 400


async def max_concurrent_probes(parallel: int) -> int:
    running = peak = 0

    async def date_at(number: int) -> int | None:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0)
        running -= 1
        return BASE + number * 2

    await locate(date_at, 1, 10**9, BASE + 2 * 10**8, parallel=parallel, from_high=True)
    return peak


async def test_a_round_probes_one_position_per_connection() -> None:
    assert await max_concurrent_probes(20) == 20


async def test_a_round_never_probes_more_than_the_cap() -> None:
    assert await max_concurrent_probes(MAX_PROBES_PER_ROUND + 10) == MAX_PROBES_PER_ROUND


async def test_more_connections_need_fewer_rounds_to_bound_a_window() -> None:
    async def rounds(parallel: int) -> int:
        running = batches = 0

        async def date_at(number: int) -> int | None:
            nonlocal running, batches
            batches += running == 0  # the first probe of a round
            running += 1
            await asyncio.sleep(0)
            running -= 1
            return BASE + number * 2

        window = TimeWindow(BASE + 2 * 6 * 10**8, BASE + 2 * 6 * 10**8 + 7200, BASE + 2 * 6 * 10**8)
        await find_article_range(date_at, 1, 10**9, window, parallel=parallel)
        return batches

    assert await rounds(20) < await rounds(8)


async def test_the_two_bounds_of_a_window_are_searched_at_the_same_time() -> None:
    running = peak = 0

    async def date_at(number: int) -> int | None:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0)
        running -= 1
        return BASE + number * 2

    window = TimeWindow(BASE + 2 * 4 * 10**8, BASE + 2 * 6 * 10**8, BASE + 2 * 5 * 10**8)
    await find_article_range(date_at, 1, 10**9, window, parallel=8)
    assert peak == 8  # four probes for each bound, never more than the connections


async def test_the_article_range_of_a_window_is_known_within_the_bound_resolution() -> None:
    _, date_at = make_date_at()
    window = TimeWindow(BASE + 2 * 300_000, BASE + 2 * 400_000, BASE + 2 * 350_000)
    found = await find_article_range(date_at, 1, 1_000_000, window, parallel=6)
    assert found.first <= 300_000 < found.first + 2100
    assert 400_000 <= found.last < 402_100
