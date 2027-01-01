"""Size of a feed item (R14.24): bytes, or a number with a unit in base 1024."""

import pytest

from app.sizes import MAX_SIZE_BYTES, parse_size


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1468006400", 1468006400),
        ("1 468 006 400", 1468006400),
        (" 512 ", 512),
        ("700 B", 700),
        ("700 octets", 700),
    ],
)
def test_a_plain_number_is_bytes(text: str, expected: int) -> None:
    assert parse_size(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2 KB", 2 * 1024),
        ("700 MB", 700 * 1024**2),
        ("700MB", 700 * 1024**2),
        ("1.5 GB", 3 * 1024**3 // 2),
        ("1 TB", 1024**4),
        ("3 MiB", 3 * 1024**2),
        ("2 GiB", 2 * 1024**3),
        ("4 k", 4 * 1024),
    ],
)
def test_a_unit_is_a_multiple_of_1024(text: str, expected: int) -> None:
    assert parse_size(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1,4 Go", int(1.4 * 1024**3)), ("700 Mo", 700 * 1024**2), ("12 Ko", 12 * 1024)],
)
def test_french_units_and_a_decimal_comma_are_read(text: str, expected: int) -> None:
    assert parse_size(text) == expected


def test_units_ignore_case() -> None:
    assert parse_size("1 gb") == parse_size("1 GB") == 1024**3


@pytest.mark.parametrize("text", ["0", "0 MB", "0.0 GB"])
def test_a_zero_size_is_no_size(text: str) -> None:
    assert parse_size(text) is None


@pytest.mark.parametrize(
    "text", [None, "", "abc", "1.5", "-3 MB", "12 XB", "1,468,006,400", "MB", "1.5.2 GB"]
)
def test_a_value_that_is_not_a_size_is_no_size(text: str | None) -> None:
    assert parse_size(text) is None


def test_a_size_beyond_one_pebibyte_is_refused() -> None:
    assert parse_size(str(MAX_SIZE_BYTES)) == MAX_SIZE_BYTES
    assert parse_size(str(MAX_SIZE_BYTES + 1)) is None
