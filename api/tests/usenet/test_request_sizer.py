"""Size of the requests around a hit (R24.4): growth with the throughput, cap, shrink, bound."""

import asyncio
import dataclasses
import itertools
from typing import Any, cast

from app.usenet.group_search import GroupSearch
from app.usenet.headers import LineMatcher
from app.usenet.post_assembly import PostAssembler
from app.usenet.request_sizer import GAIN, RequestSizer
from app.usenet.sampler import DEFAULT_TUNING, Tuning
from app.usenet.window_bounds import ArticleRange
from tests.usenet.corpus import SMALL
from tests.usenet.test_group_search import complete_subject, partial_subject, search_with, sides

BASE = 2_500
CAP = 20_000
CONNECTIONS = 8


def sizer() -> RequestSizer:
    return RequestSizer(BASE, CAP, lambda: CONNECTIONS)


def feed(target: RequestSizer, size: int, seconds: float, count: int = CONNECTIONS) -> None:
    for _ in range(count):
        target.record(size, size, seconds)


def test_the_default_request_size_starts_at_2500_and_is_capped_at_20000() -> None:
    assert (DEFAULT_TUNING.request_size, DEFAULT_TUNING.max_request_size) == (2_500, 20_000)


def test_the_size_starts_at_the_base() -> None:
    assert sizer().size == BASE


def test_the_size_doubles_while_the_throughput_keeps_improving() -> None:
    target = sizer()
    feed(target, 2_500, 1.0)  # 2 500 articles/s
    assert target.size == 5_000
    feed(target, 5_000, 1.5)  # 3 333 articles/s: better
    assert target.size == 10_000


def test_the_size_never_exceeds_the_cap() -> None:
    target = sizer()
    for size, seconds in ((2_500, 1.0), (5_000, 1.0), (10_000, 1.0), (20_000, 1.0)):
        feed(target, size, seconds)
    assert target.size == CAP


def test_a_doubling_that_does_not_pay_goes_back_and_stays() -> None:
    target = sizer()
    feed(target, 2_500, 1.0)
    feed(target, 5_000, 2.0)  # the same articles/s: no gain
    assert target.size == BASE
    feed(target, BASE, 0.1)  # whatever comes next, the size stays
    assert target.size == BASE


def test_a_gain_under_the_threshold_does_not_pay() -> None:
    target = sizer()
    feed(target, 2_500, 1.0)
    feed(target, 5_000, 2.0 / (GAIN - 0.05))
    assert target.size == BASE


def test_requests_of_another_size_say_nothing_about_the_current_one() -> None:
    target = sizer()
    feed(target, 2_500, 1.0)
    feed(target, 2_500, 100.0)  # late requests of the old size, very slow
    assert target.size == 5_000


def test_a_short_request_at_the_edge_of_the_window_says_nothing() -> None:
    target = sizer()
    for _ in range(CONNECTIONS):
        target.record(2_500, 1_000, 1.0)
    assert target.size == BASE


def test_the_size_waits_for_enough_completed_requests_before_changing() -> None:
    target = sizer()
    feed(target, 2_500, 1.0, count=CONNECTIONS // 2 - 1)
    assert target.size == BASE


def test_a_cap_equal_to_the_base_never_grows() -> None:
    target = RequestSizer(BASE, BASE, lambda: CONNECTIONS)
    feed(target, 2_500, 1.0)
    assert target.size == BASE


# --- around a hit, on a source with a latency ---------------------------------------------------

POST_SEGMENTS = 400
POST_START = 100_000
POST_STEP = 100
GROWING = dataclasses.replace(
    SMALL, request_size=100, max_request_size=800, chunk_size=400, sweep_stride=200
)


class LatencySource:
    """A source where a request costs a latency plus a time per article; its one post is
    spread over `POST_SEGMENTS` articles, `POST_STEP` apart, from `POST_START`."""

    cheap_overviews = True

    def __init__(self, latency: float, per_article: float) -> None:
        self.latency = latency
        self.per_article = per_article
        self.spans: list[tuple[int, int]] = []

    @staticmethod
    def subject_at(number: int) -> str:
        return f'Post [01/01] - "post.rar" yEnc ({(number - POST_START) // POST_STEP + 1}/{POST_SEGMENTS})'

    async def scan(
        self, first: int, last: int, matcher: LineMatcher, *, overviews: bool = False
    ) -> list[tuple[int, str, None]]:
        self.spans.append((first, last))
        await asyncio.sleep(self.latency + self.per_article * (last - first + 1))
        return [
            (
                number,
                self.subject_at(number),
                None,
            )
            for number in range(
                max(first, POST_START), min(last, POST_START + POST_STEP * POST_SEGMENTS - 1) + 1
            )
            if (number - POST_START) % POST_STEP == 0
        ]


async def expand(source: LatencySource, tuning: Tuning, width: int = 6) -> PostAssembler:
    assembler = PostAssembler()
    search = GroupSearch(
        cast("Any", source),
        LineMatcher("post"),
        assembler,
        lambda *_: None,
        width=lambda: width,
        tuning=tuning,
    )
    window = ArticleRange(1, 300_000, POST_START + 20_000)
    search._range = window
    hit = POST_START + POST_STEP * 200
    search._coverage.add(hit, hit + 49)
    assembler.add(hit, source.subject_at(hit))  # the header that was the hit
    await search._expand((hit, hit + 49))
    return assembler


async def test_the_requests_grow_when_latency_dominates_and_the_post_is_large() -> None:
    source = LatencySource(latency=0.02, per_article=0.0)
    await expand(source, GROWING)
    sizes = [last - first + 1 for first, last in source.spans]
    assert max(sizes) > GROWING.request_size
    assert max(sizes) <= GROWING.max_request_size


async def test_the_requests_never_grow_past_the_cap_of_the_tuning() -> None:
    source = LatencySource(latency=0.02, per_article=0.0)
    await expand(source, dataclasses.replace(GROWING, max_request_size=300))
    assert max(last - first + 1 for first, last in source.spans) <= 300


async def test_the_requests_around_a_hit_never_overlap_whatever_their_size() -> None:
    source = LatencySource(latency=0.02, per_article=0.0)
    await expand(source, GROWING)
    spans = sorted(source.spans)
    assert all(before[1] < after[0] for before, after in itertools.pairwise(spans))


async def test_what_is_read_past_the_post_is_the_clean_chunk_and_the_requests_in_flight_at_most_the_cap() -> (
    None
):
    width = 6
    source = LatencySource(latency=0.02, per_article=0.0)
    await expand(source, GROWING, width=width)
    post_end = POST_START + POST_STEP * (POST_SEGMENTS - 1)
    slack = GROWING.chunk_size + width * GROWING.max_request_size
    assert max(last for _, last in source.spans) <= post_end + slack
    assert min(first for first, _ in source.spans) >= POST_START - slack


def test_a_side_reads_at_the_grown_size_while_the_post_may_go_on() -> None:
    search = search_with(partial_subject(), 47_100, 52_900)  # a match in both farthest chunks
    grown = sizer()
    feed(grown, 2_500, 1.0)
    assert [search._request_size(side, grown) for side in sides()] == [5_000, 5_000]


def test_a_clean_side_goes_back_to_the_base_size() -> None:
    search = search_with(partial_subject(), 47_100)  # nothing in the farthest chunk above
    grown = sizer()
    feed(grown, 2_500, 1.0)
    assert search._request_size(sides()[1], grown) == BASE


def test_a_complete_post_sends_every_side_back_to_the_base_size() -> None:
    search = search_with(complete_subject(), 50_000)
    grown = sizer()
    feed(grown, 2_500, 1.0)
    assert [search._request_size(side, grown) for side in sides()] == [BASE, BASE]
