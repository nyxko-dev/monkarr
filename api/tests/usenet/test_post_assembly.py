"""Grouping, completeness and tolerance of posts (R26.5, R26.6)."""

import random

import pytest

from app.usenet.errors import SearchFailedError
from app.usenet.post_assembly import PostAssembler


def subject(post: str, file: int, files: int, segment: int, segments: int) -> str:
    return (
        f'{post} [{file:02d}/{files:02d}] - "{post}.part{file:02d}.rar" yEnc ({segment}/{segments})'
    )


def feed(
    assembler: PostAssembler,
    post: str,
    files: int,
    segments: int,
    *,
    skip: set[tuple[int, int]] | None = None,
    start: int = 1,
) -> None:
    number = start
    for file in range(1, files + 1):
        for segment in range(1, segments + 1):
            if (file, segment) not in (skip or set()):
                assembler.add(number, subject(post, file, files, segment, segments))
            number += 1


def test_a_post_with_every_file_and_segment_is_complete() -> None:
    assembler = PostAssembler()
    feed(assembler, "alpha", 3, 4)
    assert len(assembler.complete_posts()) == 1


def test_segments_out_of_order_and_interleaved_with_another_post_still_complete() -> None:
    assembler = PostAssembler()
    subjects = [
        subject(post, f, 2, s, 3) for post in ("alpha", "beta") for f in (1, 2) for s in (1, 2, 3)
    ]
    numbers = list(range(1000, 1000 + len(subjects)))
    random.Random(3).shuffle(numbers)  # noqa: S311 - deterministic test data
    for number, text in zip(numbers, subjects, strict=True):
        assembler.add(number, text)
    assert len(assembler.complete_posts()) == 2


def test_a_missing_segment_makes_the_post_incomplete() -> None:
    assembler = PostAssembler()
    feed(assembler, "alpha", 2, 4, skip={(2, 3)})
    assert assembler.complete_posts() == []


def test_a_missing_file_makes_the_post_incomplete() -> None:
    assembler = PostAssembler()
    for number, (file, segment) in enumerate([(1, 1), (1, 2), (3, 1), (3, 2)], 1):
        assembler.add(number, subject("alpha", file, 3, segment, 2))
    assert assembler.complete_posts() == []
    assert assembler.posts()[0].files_missing == 1


def test_the_same_article_number_is_added_once() -> None:
    assembler = PostAssembler()
    assert assembler.add(5, subject("alpha", 1, 1, 1, 2)) is not None
    assert assembler.add(5, subject("alpha", 1, 1, 1, 2)) is None
    assert assembler.hit_count == 1


def test_a_reposted_segment_counts_once_and_the_oldest_article_wins() -> None:
    assembler = PostAssembler()
    assembler.add(200, subject("alpha", 1, 1, 1, 2))
    assembler.add(100, subject("alpha", 1, 1, 1, 2))
    post = assembler.posts()[0]
    assert post.files["alpha.part01.rar"].segments[1].number == 100
    assert post.segments_present == 1
    assert assembler.duplicate_segments == 1


def test_two_posts_with_different_headers_are_kept_apart() -> None:
    assembler = PostAssembler()
    feed(assembler, "alpha", 1, 2, start=1)
    feed(assembler, "beta", 1, 2, start=10)
    assert len(assembler.posts()) == 2


def test_two_posts_with_the_same_header_and_another_file_count_are_kept_apart() -> None:
    assembler = PostAssembler()
    assembler.add(1, subject("alpha", 1, 2, 1, 1))
    assembler.add(2, subject("alpha", 1, 3, 1, 1))
    assert len(assembler.posts()) == 2


def test_without_file_counters_the_post_is_complete_when_every_seen_file_is_full() -> None:
    assembler = PostAssembler()
    assembler.add(1, 'Head "a.bin" (1/2)')
    assert assembler.complete_posts() == []
    assembler.add(2, 'Head "a.bin" (2/2)')
    assert len(assembler.complete_posts()) == 1


def test_one_missing_file_and_a_negligible_share_of_segments_is_acceptable() -> None:
    assembler = PostAssembler()
    for file in range(1, 101):  # 100 files of 100 segments, file 100 never posted
        if file == 100:
            continue
        for segment in range(1, 101):
            assembler.add(file * 1000 + segment, subject("big", file, 100, segment, 100))
    post = assembler.posts()[0]
    assert post.files_missing == 1
    assert not post.is_complete
    assert post.is_acceptable


def test_two_missing_files_are_refused_even_with_every_segment_of_the_others() -> None:
    assembler = PostAssembler()
    for file in (1, 2):
        for segment in (1, 2):
            assembler.add(file * 10 + segment, subject("big", file, 4, segment, 2))
    assert assembler.posts()[0].files_missing == 2
    assert assembler.acceptable_posts() == []


def test_one_percent_of_the_segments_missing_is_acceptable_more_is_not() -> None:
    within = PostAssembler()
    feed(within, "alpha", 1, 100, skip={(1, 50)})
    assert within.posts()[0].segments_missing_percent == pytest.approx(1.0)
    assert len(within.acceptable_posts()) == 1
    beyond = PostAssembler()
    feed(beyond, "alpha", 1, 100, skip={(1, 50), (1, 51)})
    assert beyond.acceptable_posts() == []


def test_the_tolerance_counts_segments_over_the_files_present_only() -> None:
    assembler = PostAssembler()  # file 1 of 2 is full, file 2 was never posted
    for segment in range(1, 101):
        assembler.add(segment, subject("alpha", 1, 2, segment, 100))
    post = assembler.posts()[0]
    assert post.files_missing == 1
    assert post.segments_missing_percent == 0
    assert post.is_acceptable


def test_posts_are_ranked_fewer_files_missing_first_then_fewer_segments_missing() -> None:
    assembler = PostAssembler()
    feed(assembler, "good", 2, 4, skip={(1, 1)}, start=1)
    feed(assembler, "best", 2, 4, start=100)
    ranked = assembler.posts()
    assert ranked[0].key[0] == "best"


def test_count_in_counts_hits_inside_a_range_whatever_the_insertion_order() -> None:
    assembler = PostAssembler()
    for number in (50, 10, 30, 20, 40):
        assembler.add(number, 'x "a.bin" (1/1)')
    assert assembler.count_in(15, 35) == 2
    assert assembler.count_in(60, 90) == 0


def test_a_name_matching_too_many_headers_fails_the_search() -> None:
    assembler = PostAssembler(max_hits=3)
    for number in range(3):
        assembler.add(number, 'x "a.bin" (1/1)')
    with pytest.raises(SearchFailedError):
        assembler.add(99, 'x "a.bin" (1/1)')
