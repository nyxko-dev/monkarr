"""Unit tests for Usenet group normalization."""

import pytest

from app.groups import (
    MAX_GROUPS,
    extract_groups,
    groups_only_line,
    normalize_group,
    normalize_groups,
)


def test_short_prefix_is_expanded() -> None:
    assert normalize_group("a.b.example") == "alt.binaries.example"


def test_group_is_lowercased_and_trimmed() -> None:
    assert normalize_group("  Alt.Binaries.Example ") == "alt.binaries.example"


def test_full_group_name_is_unchanged() -> None:
    assert normalize_group("alt.binaries.example.series") == "alt.binaries.example.series"


@pytest.mark.parametrize(
    "raw",
    [
        "example",
        "alt..binaries",
        "alt.binaries.",
        ".alt.b",
        "alt bin.x",
        "rm -rf.x",
        "alt.binaries.ex$",
    ],
)
def test_invalid_group_shape_is_rejected(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_group(raw)


def test_strict_list_dedupes_after_normalization_keeping_order() -> None:
    assert normalize_groups(["a.b.example", "alt.binaries.other", "alt.binaries.example"]) == [
        "alt.binaries.example",
        "alt.binaries.other",
    ]


def test_strict_list_requires_one_group() -> None:
    with pytest.raises(ValueError, match="at least one"):
        normalize_groups(["  "])


def test_strict_list_rejects_any_invalid_group() -> None:
    with pytest.raises(ValueError):
        normalize_groups(["alt.binaries.example", "not-a-group"])


def test_strict_list_is_capped() -> None:
    with pytest.raises(ValueError, match="at most"):
        normalize_groups([f"alt.binaries.g{i}" for i in range(MAX_GROUPS + 1)])


def test_extract_splits_lines_commas_and_spaces() -> None:
    groups, rejected = extract_groups("alt.binaries.one\na.b.two, alt.binaries.three ; a.b.four")
    assert groups == [
        "alt.binaries.one",
        "alt.binaries.two",
        "alt.binaries.three",
        "alt.binaries.four",
    ]
    assert rejected == 0


def test_extract_dedupes_multiline_duplicates() -> None:
    groups, _ = extract_groups("a.b.example\nalt.binaries.example\na.b.example.series")
    assert groups == ["alt.binaries.example", "alt.binaries.example.series"]


def test_extract_trims_copy_icon_artifacts() -> None:
    groups, rejected = extract_groups("⧉ alt.binaries.example📋\n• a.b.example.series ⎘")
    assert groups == ["alt.binaries.example", "alt.binaries.example.series"]
    assert rejected == 0


def test_extract_counts_but_drops_arbitrary_words() -> None:
    groups, rejected = extract_groups("alt.binaries.example voir aussi")
    assert groups == ["alt.binaries.example"]
    assert rejected == 2


def test_groups_only_line_returns_its_groups() -> None:
    assert groups_only_line("alt.binaries.example a.b.other") == [
        "alt.binaries.example",
        "alt.binaries.other",
    ]


def test_groups_only_line_ignores_copy_artifacts() -> None:
    assert groups_only_line("_ alt.binaries.example ⧉") == ["alt.binaries.example"]


def test_groups_only_line_rejects_any_other_token() -> None:
    assert groups_only_line("alt.binaries.example voir") is None


def test_groups_only_line_rejects_an_artifact_only_line() -> None:
    assert groups_only_line("_ ⧉ |") is None
