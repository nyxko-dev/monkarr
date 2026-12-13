"""Unit tests for shared text validation rules."""

import pytest

from app.validation import check_field, check_source_text, has_control_chars


def test_field_accepts_300_characters() -> None:
    assert check_field("x" * 300, "subject") == "x" * 300


def test_field_rejects_more_than_300_characters() -> None:
    with pytest.raises(ValueError, match="300"):
        check_field("x" * 301, "subject")


@pytest.mark.parametrize("char", ["\x00", "\n", "\r", "\t", "\x1b", "\x7f"])
def test_field_rejects_control_characters(char: str) -> None:
    with pytest.raises(ValueError, match="control"):
        check_field(f"abc{char}def", "subject")


def test_field_error_never_echoes_value() -> None:
    with pytest.raises(ValueError) as exc_info:
        check_field("SECRET-FICTIF\x00", "reference password")
    assert "SECRET-FICTIF" not in str(exc_info.value)


def test_source_text_allows_line_separators_and_tabs() -> None:
    assert not has_control_chars("a\nb\r\nc\td", frozenset("\n\r\t"))
    assert check_source_text("a\nb\r\nc\td") == "a\nb\r\nc\td"


def test_source_text_rejects_other_control_characters() -> None:
    with pytest.raises(ValueError, match="control"):
        check_source_text("a\x00b")


def test_source_text_rejects_oversized_text() -> None:
    with pytest.raises(ValueError, match="20000"):
        check_source_text("x" * 20_001)
