"""Subject parsing (R26.4): counters, file name, header, post key."""

import pytest

from app.usenet.subjects import base_file_name, parse_subject


def test_a_bracketed_file_counter_a_quoted_name_and_a_segment_counter() -> None:
    parsed = parse_subject('Fictive Release [001/113] - "name.7z.001" yEnc (20/69)')
    assert (parsed.file_index, parsed.file_total) == (1, 113)
    assert parsed.file_name == "name.7z.001"
    assert (parsed.segment_index, parsed.segment_total) == (20, 69)
    assert parsed.header == "fictive release"


def test_the_yenc_keyword_is_not_required() -> None:
    parsed = parse_subject('[001/113] "name.7z.001" (20/69)')
    assert (parsed.file_index, parsed.file_total) == (1, 113)
    assert (parsed.segment_index, parsed.segment_total) == (20, 69)
    assert parsed.header == ""


@pytest.mark.parametrize(
    "subject",
    [
        'Head <2/7> "a.rar" (1/9)',
        'Head 2/7 "a.rar" (1/9)',
        'Head 2 of 7 "a.rar" (1/9)',
        'Head (2/7) "a.rar" (1/9)',
        'Head "a.rar" [2/7] (1/9)',
    ],
)
def test_every_file_counter_spelling_is_read(subject: str) -> None:
    parsed = parse_subject(subject)
    assert (parsed.file_index, parsed.file_total) == (2, 7)
    assert (parsed.segment_index, parsed.segment_total) == (1, 9)
    assert parsed.file_name == "a.rar"


def test_the_segment_counter_is_the_last_parenthesis() -> None:
    parsed = parse_subject('Head [1/2] "a (1/3).rar" (4/5)')
    assert (parsed.segment_index, parsed.segment_total) == (4, 5)


def test_the_file_name_is_the_last_quoted_text() -> None:
    parsed = parse_subject('"Title" [1/2] - "real.name.rar" (1/5)')
    assert parsed.file_name == "real.name.rar"
    assert parsed.header == '"title"'


def test_a_subject_without_counters_is_a_single_file_single_segment() -> None:
    parsed = parse_subject('Head "file.nfo"')
    assert parsed.file_total is None
    assert (parsed.file_index, parsed.segment_index, parsed.segment_total) == (1, 1, 1)


def test_a_subject_without_a_quoted_name_uses_the_whole_subject_as_file_name() -> None:
    assert parse_subject("just some text").file_name == "just some text"


def test_an_impossible_counter_is_ignored() -> None:
    parsed = parse_subject('Head [5/3] "a.rar" (9/2)')
    assert parsed.file_total is None
    assert parsed.segment_total == 1


def test_the_header_is_case_folded_and_whitespace_collapsed() -> None:
    first = parse_subject('  My   Release [1/2] "a.rar" (1/2)')
    second = parse_subject('my release [2/2] "b.rar" (1/2)')
    assert first.header == second.header == "my release"


def test_two_files_of_one_post_share_a_post_key() -> None:
    first = parse_subject('Head [1/3] - "a.part1.rar" yEnc (1/4)')
    second = parse_subject('Head [2/3] - "a.part2.rar" yEnc (4/4)')
    assert first.post_key == second.post_key


def test_the_number_of_files_is_part_of_the_post_key() -> None:
    assert (
        parse_subject('Head [1/3] "a.rar" (1/2)').post_key
        != parse_subject('Head [1/4] "a.rar" (1/2)').post_key
    )


def test_without_a_header_the_post_key_uses_the_base_file_name() -> None:
    first = parse_subject('[1/2] "Name.7z.001" (1/5)')
    second = parse_subject('[2/2] "Name.7z.002" (3/5)')
    assert first.post_key == second.post_key == ("name", 2)


@pytest.mark.parametrize(
    ("name", "base"),
    [
        ("movie.part01.rar", "movie"),
        ("movie.7z.001", "movie"),
        ("movie.vol03+04.par2", "movie"),
        ("movie.r05", "movie"),
        ("movie.mkv", "movie"),
        ("movie", "movie"),
        (".rar", ".rar"),
    ],
)
def test_base_file_name_drops_part_and_archive_extensions(name: str, base: str) -> None:
    assert base_file_name(name) == base
