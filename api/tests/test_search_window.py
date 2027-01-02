"""Unit tests for post age/date parsing and the direct-search window."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.search_window import (
    TIMESTAMP_MARGIN_HOURS,
    PostDate,
    compute_search_window,
    estimate_post_day,
    floor_to_minute,
    format_post_day,
    is_valid_post_timestamp,
    parse_post_age,
    parse_post_date,
    parse_post_day,
    timestamp_matches_day,
)
from app.settings_models import SearchWindowSettings

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def test_forum_age_format_is_parsed() -> None:
    assert parse_post_age("3 jours, 02h00m") == timedelta(days=3, hours=2)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3 jours", timedelta(days=3)),
        ("1 jour 5 heures", timedelta(days=1, hours=5)),
        ("2j 3h", timedelta(days=2, hours=3)),
        ("4 days, 1 hour", timedelta(days=4, hours=1)),
        ("45 min", timedelta(minutes=45)),
        ("2 semaines", timedelta(weeks=2)),
        ("il y a 5 heures", timedelta(hours=5)),
        ("1 jour et 2 heures", timedelta(days=1, hours=2)),
    ],
)
def test_age_variants_are_parsed(text: str, expected: timedelta) -> None:
    assert parse_post_age(text) == expected


def test_age_with_ocr_damaged_accent_is_parsed() -> None:
    assert parse_post_age("3 Jôurs, 02h00m") == timedelta(days=3, hours=2)


@pytest.mark.parametrize(
    "text", ["", "bientôt", "3", "3 jours environ", "jours 3", "-2 jours", "0 jour"]
)
def test_invalid_age_is_none(text: str) -> None:
    assert parse_post_age(text) is None


def test_absurd_age_is_none() -> None:
    assert parse_post_age("99999 jours") is None


def test_date_dmy_without_time() -> None:
    assert parse_post_date("12.01.2026") == PostDate(
        datetime(2026, 1, 12, 12, 0, tzinfo=UTC), has_time=False
    )


def test_date_dmy_with_time() -> None:
    assert parse_post_date("12/01/2026 21h30") == PostDate(
        datetime(2026, 1, 12, 21, 30, tzinfo=UTC), has_time=True
    )


def test_date_iso_with_time() -> None:
    assert parse_post_date("2026-01-12T21:30") == PostDate(
        datetime(2026, 1, 12, 21, 30, tzinfo=UTC), has_time=True
    )


@pytest.mark.parametrize(
    "text", ["31.02.2026", "2026/01/12", "12.01.26", "demain", "12.01.2026 25:00"]
)
def test_invalid_date_is_none(text: str) -> None:
    assert parse_post_date(text) is None


def test_post_day_window_has_six_hour_margins() -> None:
    window = compute_search_window(date(2026, 1, 12), NOW)
    assert (window.day, window.hours_back, window.hours_forward) == (date(2026, 1, 12), 6, 6)


def test_a_day_only_window_has_the_post_day_and_no_timestamp() -> None:
    window = compute_search_window(date(2026, 1, 2), NOW)
    assert (window.day, window.timestamp) == (date(2026, 1, 2), None)


def test_today_is_not_in_the_future() -> None:
    assert compute_search_window(NOW.date(), NOW).day == NOW.date()


def test_tomorrow_is_tolerated_for_time_zones() -> None:
    assert compute_search_window(date(2026, 1, 16), NOW).day == date(2026, 1, 16)


def test_future_post_day_is_rejected() -> None:
    with pytest.raises(ValueError, match="future"):
        compute_search_window(date(2026, 1, 17), NOW)


def test_age_from_forum_gives_post_day() -> None:
    # 2026-01-15 12:00 UTC minus 41 days 7 hours = 2025-12-05 05:00 UTC.
    assert estimate_post_day(NOW, timedelta(days=41, hours=7)) == date(2025, 12, 5)


def test_age_crossing_midnight_gives_previous_day() -> None:
    assert estimate_post_day(NOW, timedelta(hours=13)) == date(2026, 1, 14)


def test_post_day_is_parsed_strictly() -> None:
    assert parse_post_day("05.12.2025") == date(2025, 12, 5)


@pytest.mark.parametrize(
    "text", ["5.12.2025", "05/12/2025", "2025-12-05", "31.02.2026", "05.12.25", "05.12.2125", ""]
)
def test_invalid_post_day_is_none(text: str) -> None:
    assert parse_post_day(text) is None


def test_post_day_is_formatted_with_two_digits() -> None:
    assert format_post_day(date(2025, 3, 7)) == "07.03.2025"


TS = 1768046400  # 2026-01-10 12:00 UTC
TS_NOW = datetime(2026, 1, 12, 21, 0, tzinfo=UTC)


def test_window_with_timestamp_uses_one_hour_margins() -> None:
    window = compute_search_window(date(2026, 1, 10), TS_NOW, TS)
    assert (window.hours_back, window.hours_forward) == (TIMESTAMP_MARGIN_HOURS, 1)


def test_window_with_timestamp_keeps_it_as_the_reference_moment() -> None:
    assert compute_search_window(date(2026, 1, 10), TS_NOW, TS).timestamp == 1768046400


def test_window_without_timestamp_keeps_day_and_six_hour_margins() -> None:
    window = compute_search_window(date(2026, 1, 10), TS_NOW)
    assert (window.day, window.timestamp) == (date(2026, 1, 10), None)
    assert (window.hours_back, window.hours_forward) == (6, 6)


def test_timestamp_in_the_future_is_rejected() -> None:
    future = int(TS_NOW.timestamp()) + 2 * 3600
    with pytest.raises(ValueError, match="future"):
        compute_search_window(date(2026, 1, 12), TS_NOW, future)


def test_timestamp_within_clock_skew_tolerance_is_accepted() -> None:
    skewed = int(TS_NOW.timestamp()) + 3600
    assert compute_search_window(date(2026, 1, 12), TS_NOW, skewed).timestamp == skewed


def test_timestamp_bounds_are_ten_digits() -> None:
    assert not is_valid_post_timestamp(999_999_999)
    assert is_valid_post_timestamp(1_000_000_000)
    assert is_valid_post_timestamp(9_999_999_999)
    assert not is_valid_post_timestamp(10_000_000_000)


def test_timestamp_utc_day_one_day_apart_matches() -> None:
    assert timestamp_matches_day(TS, date(2026, 1, 11))
    assert timestamp_matches_day(TS, date(2026, 1, 9))


def test_timestamp_utc_day_two_days_apart_does_not_match() -> None:
    assert not timestamp_matches_day(TS, date(2026, 1, 12))


def test_floor_to_minute_rounds_down() -> None:
    assert floor_to_minute(datetime(2026, 1, 10, 12, 0, 59, tzinfo=UTC)) == TS


def test_window_uses_the_configured_day_margins() -> None:
    margins = SearchWindowSettings(day_hours_back=12, day_hours_forward=2)
    window = compute_search_window(date(2026, 1, 10), TS_NOW, None, margins)
    assert (window.hours_back, window.hours_forward) == (12, 2)


def test_window_uses_the_configured_timestamp_margins() -> None:
    margins = SearchWindowSettings(timestamp_hours_back=3, timestamp_hours_forward=2)
    window = compute_search_window(date(2026, 1, 10), TS_NOW, TS, margins)
    assert (window.hours_back, window.hours_forward) == (3, 2)


def test_timestamp_margins_do_not_change_a_day_only_window() -> None:
    margins = SearchWindowSettings(timestamp_hours_back=9, timestamp_hours_forward=9)
    window = compute_search_window(date(2026, 1, 10), TS_NOW, None, margins)
    assert (window.hours_back, window.hours_forward) == (6, 6)


def test_day_margins_do_not_change_a_timestamp_window() -> None:
    margins = SearchWindowSettings(day_hours_back=9, day_hours_forward=9)
    window = compute_search_window(date(2026, 1, 10), TS_NOW, TS, margins)
    assert (window.hours_back, window.hours_forward) == (1, 1)


# --- seconds and explicit zone (R4.2) -----------------------------------------------------------


def test_date_with_seconds_and_utc_is_an_exact_instant() -> None:
    assert parse_post_date("29.12.2026 06:17:00 UTC") == PostDate(
        datetime(2026, 12, 29, 6, 17, 0, tzinfo=UTC), has_time=True, zoned=True
    )


@pytest.mark.parametrize("zone", ["UTC", "utc", "GMT", "gmt", "Z", "z", "+00:00", "-0000"])
def test_the_zero_zones_keep_the_time(zone: str) -> None:
    result = parse_post_date(f"12.01.2026 21:30:15 {zone}")
    assert result == PostDate(datetime(2026, 1, 12, 21, 30, 15, tzinfo=UTC), True, zoned=True)


@pytest.mark.parametrize(
    ("zone", "expected"),
    [
        ("+02:00", datetime(2026, 1, 12, 19, 30, tzinfo=UTC)),
        ("+0200", datetime(2026, 1, 12, 19, 30, tzinfo=UTC)),
        ("+05:30", datetime(2026, 1, 12, 16, 0, tzinfo=UTC)),
        ("-05:00", datetime(2026, 1, 13, 2, 30, tzinfo=UTC)),
        ("-0930", datetime(2026, 1, 13, 7, 0, tzinfo=UTC)),
    ],
)
def test_an_offset_is_converted_to_utc(zone: str, expected: datetime) -> None:
    result = parse_post_date(f"12.01.2026 21:30:00 {zone}")
    assert result == PostDate(expected, has_time=True, zoned=True)


def test_a_zone_sticks_to_the_time_without_space() -> None:
    result = parse_post_date("12.01.2026 21:30:00UTC")
    assert result is not None
    assert result.zoned


def test_seconds_without_a_zone_stay_a_wall_clock_time() -> None:
    assert parse_post_date("12.01.2026 21:30:45") == PostDate(
        datetime(2026, 1, 12, 21, 30, 45, tzinfo=UTC), has_time=True, zoned=False
    )


def test_a_zone_without_seconds_is_accepted() -> None:
    result = parse_post_date("12.01.2026 21:30 UTC")
    assert result == PostDate(datetime(2026, 1, 12, 21, 30, tzinfo=UTC), True, zoned=True)


@pytest.mark.parametrize("text", ["12/01/2026 21:30:00 UTC", "12-01-2026 21:30:00 GMT"])
def test_the_other_separators_take_seconds_and_a_zone(text: str) -> None:
    result = parse_post_date(text)
    assert result == PostDate(datetime(2026, 1, 12, 21, 30, tzinfo=UTC), True, zoned=True)


@pytest.mark.parametrize("text", ["2026-01-12 21:30:00 UTC", "2026-01-12T21:30:00Z"])
def test_the_iso_date_takes_seconds_and_a_zone(text: str) -> None:
    result = parse_post_date(text)
    assert result == PostDate(datetime(2026, 1, 12, 21, 30, tzinfo=UTC), True, zoned=True)


def test_the_iso_date_with_seconds_and_an_offset_is_converted() -> None:
    result = parse_post_date("2026-01-12T21:30:00+02:00")
    assert result == PostDate(datetime(2026, 1, 12, 19, 30, tzinfo=UTC), True, zoned=True)


@pytest.mark.parametrize(
    "text",
    [
        "12.01.2026 25:00:00 UTC",
        "12.01.2026 21:30:60 UTC",
        "12.01.2026 21:30:00 +25:00",
        "12.01.2026 21:30:00 +02:60",
        "12.01.2026 21:30:00 CET",
        "12.01.2026 21:30:00 +2",
        "12.01.2026 UTC",
    ],
)
def test_an_invalid_time_or_zone_is_none(text: str) -> None:
    assert parse_post_date(text) is None
