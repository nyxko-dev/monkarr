"""From a time window to article numbers (R26.2): pure search on a synthetic date function."""

import asyncio
from datetime import UTC, date, datetime

import pytest

from app.search_window import SearchWindow
from app.usenet.sampler import DEFAULT_TUNING
from app.usenet.window_bounds import (
    MAX_PROBES_PER_ROUND,
    DateAt,
    TimeWindow,
    bound_tolerance,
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


# --- tolerance of the bounds (R24.2) ------------------------------------------------------------


def test_the_tolerance_is_one_percent_of_the_window_up_to_a_quarter_of_the_first_stride() -> None:
    # 1 % is the smaller: 1 M articles, stride 125 000 -> a quarter is 31 250
    assert bound_tolerance(1_000_000) == 10_000


def test_the_tolerance_never_exceeds_a_quarter_of_the_sampling_stride() -> None:
    # 20 M articles: 1 % is 200 000 but the stride is 200 000 -> 50 000
    assert bound_tolerance(20_000_000) == DEFAULT_TUNING.initial_stride // 4


def test_the_tolerance_is_never_below_the_base_resolution() -> None:
    assert bound_tolerance(0) == DEFAULT_TUNING.bound_resolution
    assert bound_tolerance(50_000) == DEFAULT_TUNING.bound_resolution


GROUP_SIZE = 10**9
WINDOW_ARTICLES = 20_000_000


def big_window(first: int) -> TimeWindow:
    return TimeWindow(
        BASE + 2 * first, BASE + 2 * (first + WINDOW_ARTICLES), BASE + 2 * (first + 10**7)
    )


@pytest.mark.parametrize("first", [400_000_000, 400_000_001, 400_031_337, 733_333_333])
async def test_a_large_window_is_bounded_within_the_tolerance_and_rounded_outward(
    first: int,
) -> None:
    _, date_at = make_date_at(high=GROUP_SIZE)
    found = await find_article_range(date_at, 1, GROUP_SIZE, big_window(first), parallel=22)
    tolerance = bound_tolerance(WINDOW_ARTICLES)
    true_last = first + WINDOW_ARTICLES
    assert found.first <= first < found.first + tolerance  # never after the true start
    assert true_last <= found.last < true_last + tolerance  # never before the true end


async def test_a_large_window_needs_fewer_rounds_than_the_fixed_resolution() -> None:
    first = 400_000_000
    window = big_window(first)

    async def rounds(*, tolerant: bool) -> int:
        running = batches = 0

        async def date_at(number: int) -> int | None:
            nonlocal running, batches
            batches += running == 0  # the first probe of a round
            running += 1
            await asyncio.sleep(0)
            running -= 1
            return BASE + number * 2

        if tolerant:
            await find_article_range(date_at, 1, GROUP_SIZE, window, parallel=22)
        else:
            await asyncio.gather(
                *(
                    locate(
                        date_at,
                        1,
                        GROUP_SIZE,
                        moment,
                        parallel=11,
                        from_high=True,
                        resolution=DEFAULT_TUNING.bound_resolution,
                    )
                    for moment in (window.start, window.end)
                )
            )
        return batches

    assert await rounds(tolerant=True) < await rounds(tolerant=False)


async def test_a_small_window_keeps_the_base_resolution() -> None:
    _, date_at = make_date_at()
    window = TimeWindow(BASE + 2 * 300_000, BASE + 2 * 301_000, BASE + 2 * 300_500)
    found = await find_article_range(date_at, 1, 1_000_000, window, parallel=6)
    assert found.first <= 300_000 < found.first + DEFAULT_TUNING.bound_resolution + 100
