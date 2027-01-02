"""Which side of a hit is read next, and when a side is done (R24.4): no network."""

from typing import Any, cast

from app.usenet.group_search import CLEAN_SIDE_SLOWDOWN, GroupSearch, _Side
from app.usenet.headers import LineMatcher
from app.usenet.post_assembly import PostAssembler
from app.usenet.window_bounds import ArticleRange
from tests.usenet.corpus import SMALL

WINDOW = ArticleRange(1, 100_000, 50_000)
CHUNK = SMALL.chunk_size


def complete_subject(file: int = 1) -> str:
    return f'Post [{file:02d}/01] - "post.rar" yEnc (1/1)'


def partial_subject() -> str:
    return 'Post [01/01] - "post.rar" yEnc (1/2)'


def search_with(subject: str, *hits: int) -> GroupSearch:
    """A search that read 47 000..53 000 (the expansion began at 49 000..51 000)."""
    assembler = PostAssembler()
    for number in hits:
        assembler.add(number, subject)
    search = GroupSearch(
        cast("Any", None),
        LineMatcher("post"),
        assembler,
        lambda *_: None,
        width=lambda: 4,
        tuning=SMALL,
    )
    search._coverage.add(47_000, 53_000)
    return search


def sides() -> list[_Side]:
    return [_Side(True, 49_000, WINDOW.first), _Side(False, 51_000, WINDOW.last)]


def test_a_side_hands_out_the_next_articles_outward_and_stops_at_the_window_edge() -> None:
    down, up = sides()
    assert down.take(100) == (48_900, 48_999)
    assert down.take(100) == (48_800, 48_899)
    assert up.take(100) == (51_001, 51_100)
    edge = _Side(False, 99_950, WINDOW.last)
    assert edge.take(100) == (99_951, 100_000)
    assert not edge.has_more


def test_the_sides_are_read_alternately_while_nothing_tells_them_apart() -> None:
    search = search_with(partial_subject(), 50_000)
    both = sides()
    order = []
    for _ in range(6):
        side = search._next_side(both)
        assert side is not None
        side.take(100)
        order.append(side.down)
    assert order.count(True) == order.count(False) == 3


def test_a_side_with_a_match_in_its_farthest_chunk_is_not_clean() -> None:
    search = search_with(partial_subject(), 47_100, 50_000)
    down, up = sides()
    assert not search._is_clean(down)  # 47 100 is within the 400 articles read farthest down
    assert search._is_clean(up)


def test_a_side_is_not_clean_until_a_whole_chunk_has_been_read_beyond_its_origin() -> None:
    search = search_with(partial_subject(), 50_000)
    search._coverage = type(search._coverage)()
    search._coverage.add(49_000, 51_000)  # nothing read beyond the origins yet
    down, up = sides()
    assert not search._is_clean(down)
    assert not search._is_clean(up)


def test_a_clean_side_is_read_four_times_slower_while_the_post_is_incomplete() -> None:
    search = search_with(partial_subject(), 47_100, 50_000)
    down, up = sides()  # up is clean, down is not
    picks = []
    for _ in range(10):
        side = search._next_side([down, up])
        assert side is not None
        side.take(100)
        picks.append(side)
    assert up.extent * CLEAN_SIDE_SLOWDOWN <= down.extent + CLEAN_SIDE_SLOWDOWN * 100
    assert picks.count(up) >= 1  # slower, never ignored: the missing segment may be there


def test_a_complete_post_and_a_clean_chunk_end_the_side() -> None:
    search = search_with(complete_subject(), 50_000)
    assert search._next_side(sides()) is None


def test_a_complete_post_still_reads_the_side_that_is_not_clean() -> None:
    search = search_with(complete_subject(), 47_100)
    down, up = sides()
    assert search._next_side([down, up]) is down
