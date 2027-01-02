"""Coverage bookkeeping and the progressive sampling plan (R26.2)."""

import pytest

from app.usenet.sampler import Coverage, Tuning, first_stride, plan

TUNING = Tuning(probe_size=50, initial_stride=2000, sweep_stride=200, chunk_size=400)


def test_coverage_merges_touching_and_overlapping_ranges() -> None:
    coverage = Coverage()
    coverage.add(10, 20)
    coverage.add(21, 30)
    coverage.add(25, 40)
    assert coverage.region(15) == (10, 40)
    assert coverage.total == 31


def test_coverage_reports_the_gaps_of_a_range() -> None:
    coverage = Coverage()
    coverage.add(10, 20)
    coverage.add(30, 40)
    assert coverage.missing(5, 45) == [(5, 9), (21, 29), (41, 45)]
    assert coverage.missing(12, 18) == []
    assert coverage.missing(0, 3) == [(0, 3)]


def test_coverage_region_of_an_unread_article_is_none() -> None:
    coverage = Coverage()
    coverage.add(10, 20)
    assert coverage.region(25) is None
    assert coverage.region(9) is None


def test_coverage_add_bridging_several_ranges_merges_them() -> None:
    coverage = Coverage()
    for start in (10, 30, 50):
        coverage.add(start, start + 5)
    coverage.add(12, 52)
    assert coverage.region(10) == (10, 55)


def test_first_stride_is_a_fraction_of_a_small_window_and_capped_for_a_large_one() -> None:
    assert first_stride(10_000_000, TUNING) == 2000
    assert first_stride(400, TUNING) == 100  # never below two probes
    assert first_stride(8000, TUNING) == 1000


def test_each_level_lists_its_probes_nearest_to_the_reference_first() -> None:
    level = next(iter(plan(0, 19_999, 10_000, TUNING)))
    centers = [(a + b) // 2 for a, b in level.spans]
    distances = [abs(center - 10_000) for center in centers]
    assert distances == sorted(distances)


def test_the_stride_halves_from_level_to_level_until_the_sweep() -> None:
    levels = list(plan(0, 99_999, 50_000, TUNING))
    strides = [level.stride for level in levels]
    assert strides[:-1] == [2000, 1000, 500, 250]
    assert levels[-1].kind == "sweep"


def test_the_levels_together_read_the_whole_window() -> None:
    coverage = Coverage()
    for level in plan(1_000, 60_999, 30_000, TUNING):
        for span in level.spans:
            for first, last in coverage.missing(*span):
                coverage.add(first, last)
    assert coverage.missing(1_000, 60_999) == []


def test_a_small_window_goes_straight_to_the_sweep() -> None:
    levels = list(plan(1, 1_500, 700, TUNING))
    assert [level.kind for level in levels] == ["sweep"]


def test_a_short_post_between_probes_is_still_read_by_the_sweep() -> None:
    coverage = Coverage()
    probed: list[tuple[int, int]] = []
    for level in plan(0, 49_999, 25_000, TUNING):
        for span in level.spans:
            probed += coverage.missing(*span)
            for first, last in coverage.missing(*span):
                coverage.add(first, last)
    needle = 33_333
    assert any(first <= needle <= last for first, last in probed)


@pytest.mark.parametrize("reference", [0, 25_000, 49_999])
def test_the_first_probe_is_the_nearest_to_the_reference(reference: int) -> None:
    level = next(iter(plan(0, 49_999, reference, TUNING)))
    first = level.spans[0]
    others = level.spans[1:]
    best = abs((first[0] + first[1]) // 2 - reference)
    assert all(abs((a + b) // 2 - reference) >= best for a, b in others)
