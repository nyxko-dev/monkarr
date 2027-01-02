"""Post age / post date parsing and search window computation.

The direct search (ADR 0002) scans a time window around a reference date. The post date
is mandatory; a day is read as midnight UTC and the window spans from `day - hours` to
`day + 24 h + forward_hours`.
See docs/domain/rules.md for the rules implemented here.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # settings_models imports the default margins from this module
    from app.settings_models import SearchWindowSettings

WINDOW_MARGIN_HOURS = 6
"""Default margin added before and after the post day (the window already spans the whole day).
Configurable in the settings (`SearchWindowSettings`, R4.9)."""

TIMESTAMP_MARGIN_HOURS = 1
"""Default margin before and after a post timestamp (hours back and forward): the
window is `timestamp - 1 h .. timestamp + 1 h`, with no extra 24 h for a timestamp.
Configurable in the settings (`SearchWindowSettings`, R4.9)."""

MIN_POST_TIMESTAMP = 1_000_000_000
MAX_POST_TIMESTAMP = 9_999_999_999
"""Bounds of a Unix post timestamp: `^[1-9]\\d{9}$` (10 digits)."""

POST_DAY_FORMAT = "%d.%m.%Y"
"""The only post date format accepted on run requests."""

MAX_POST_AGE = timedelta(days=9000)
"""Sanity cap on a post age; beyond any Usenet provider retention."""

FUTURE_TOLERANCE = timedelta(hours=1)
"""Clock skew tolerated before a dated post (with time) is considered in the future."""

FUTURE_DAY_TOLERANCE = timedelta(days=1)
"""A post day may be one day after the UTC day: the user's local day can be ahead."""

_UNIT_SECONDS: dict[str, int] = {
    "semaines": 604_800,
    "semaine": 604_800,
    "weeks": 604_800,
    "week": 604_800,
    "jours": 86_400,
    "jour": 86_400,
    "days": 86_400,
    "day": 86_400,
    "j": 86_400,
    "d": 86_400,
    "heures": 3_600,
    "heure": 3_600,
    "hours": 3_600,
    "hour": 3_600,
    "hrs": 3_600,
    "hr": 3_600,
    "h": 3_600,
    "minutes": 60,
    "minute": 60,
    "mins": 60,
    "min": 60,
    "mn": 60,
    "m": 60,
}
# Longest units first so that "jours" is not read as "j" + garbage.
_UNITS_ALT = "|".join(sorted(_UNIT_SECONDS, key=len, reverse=True))
_AGE_PART_RE = re.compile(rf"(\d{{1,5}})\s*({_UNITS_ALT})(?![a-z])")
# What may separate the parts of an age: spaces, commas, "et"/"and".
_AGE_FILLER_RE = re.compile(r"^(?:[\s,]|\bet\b|\band\b)*$")
_AGE_PREFIX_RE = re.compile(r"^\s*il\s+y\s+a\s+")
_AGE_SUFFIX_RE = re.compile(r"\s+ago\s*$")

# Time of a forum date (R4.2): `HH:MM`, `HHhMM` or `HH:MMm`, then optional `:SS`, then an
# optional explicit zone: `UTC`, `GMT`, `Z` or an offset `+HH:MM`, `-HH:MM`, `+HHMM`.
_TIME_PART = (
    r"(\d{1,2})\s*[:h]\s*(\d{2})(?:\s*:\s*(\d{2}))?\s*m?"
    r"(?:\s*(utc|gmt|z|[+-]\d{2}:?\d{2}))?"
)
_DATE_DMY_RE = re.compile(
    rf"^(\d{{1,2}})[./-](\d{{1,2}})[./-](\d{{4}})(?:[ T,]+{_TIME_PART})?$", re.IGNORECASE
)
# Same shape as the binary's own check: ^[0-3]\d\.[0-1]\d\.(?:19|20)\d\d$
_POST_DAY_RE = re.compile(r"^[0-3]\d\.[0-1]\d\.(?:19|20)\d\d$")
_DATE_YMD_RE = re.compile(
    rf"^(\d{{4}})-(\d{{1,2}})-(\d{{1,2}})(?:[ T]+{_TIME_PART})?$", re.IGNORECASE
)


@dataclass(frozen=True)
class PostDate:
    """A post date read from user input; naive inputs are interpreted as UTC.

    `zoned` is true when the input carried an explicit time zone: `value` is then the exact
    instant (in UTC), not a wall-clock time (R4.2)."""

    value: datetime
    has_time: bool
    zoned: bool = False


@dataclass(frozen=True)
class SearchWindow:
    """Reference day and margins of a search."""

    day: date
    hours_back: int
    hours_forward: int
    timestamp: int | None = None
    """Unix timestamp (seconds, UTC) of the post when its time is known."""


def _fold(text: str) -> str:
    """Lowercase and strip accents (OCR often damages accents)."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def parse_post_age(text: str) -> timedelta | None:
    """Parse a forum post age such as "3 jours, 02h00m" into a duration.

    The whole value must be made of `<number><unit>` parts (French or English
    units) separated by spaces, commas or "et"/"and"; otherwise None is
    returned rather than guessing. Zero or absurd ages (> MAX_POST_AGE) are None.
    """
    folded = _AGE_SUFFIX_RE.sub("", _AGE_PREFIX_RE.sub("", _fold(text))).strip()
    if not folded:
        return None
    total = 0
    cursor = 0
    for match in _AGE_PART_RE.finditer(folded):
        if not _AGE_FILLER_RE.match(folded[cursor : match.start()]):
            return None
        total += int(match.group(1)) * _UNIT_SECONDS[match.group(2)]
        cursor = match.end()
    if cursor == 0 or not _AGE_FILLER_RE.match(folded[cursor:]):
        return None
    age = timedelta(seconds=total)
    if age <= timedelta(0) or age > MAX_POST_AGE:
        return None
    return age


def _zone_offset(zone: str) -> timedelta | None:
    """Offset of an explicit zone (`utc`, `gmt`, `z`, `+HH:MM`, `-HHMM`), None when invalid."""
    if zone in ("utc", "gmt", "z"):
        return timedelta(0)
    digits = zone[1:].replace(":", "")
    hours, minutes = int(digits[:2]), int(digits[2:])
    if hours > 23 or minutes > 59:
        return None
    offset = timedelta(hours=hours, minutes=minutes)
    return -offset if zone[0] == "-" else offset


def parse_post_date(text: str) -> PostDate | None:
    """Parse a post date: DD.MM.YYYY (or / -), YYYY-MM-DD, optional HH:MM[:SS] and an
    optional explicit zone (UTC, GMT, Z, +HH:MM, -HH:MM, +HHMM; case ignored).

    With a zone the result is the exact instant in UTC (`zoned`); without one, the time is a
    wall-clock time read as UTC. Returns None for unknown formats, impossible calendar dates
    or times and invalid offsets.
    """
    value = text.strip()
    try:
        if m := _DATE_DMY_RE.match(value):
            day, month, year, *clock = m.groups()
        elif m := _DATE_YMD_RE.match(value):
            year, month, day, *clock = m.groups()
        else:
            return None
        hour, minute, second, zone = clock
        has_time = hour is not None
        parsed = datetime(
            int(year),
            int(month),
            int(day),
            int(hour) if has_time else 12,
            int(minute) if has_time else 0,
            int(second) if second is not None else 0,
            tzinfo=UTC,
        )
    except ValueError:
        return None
    if zone is None:
        return PostDate(value=parsed, has_time=has_time)
    offset = _zone_offset(zone.lower())
    if offset is None:
        return None
    return PostDate(value=parsed - offset, has_time=True, zoned=True)


def format_post_day(day: date) -> str:
    """Format a post day as DD.MM.YYYY."""
    return day.strftime(POST_DAY_FORMAT)


def parse_post_day(text: str) -> date | None:
    """Strictly parse a DD.MM.YYYY post day (two-digit day and month), else None."""
    value = text.strip()
    if not _POST_DAY_RE.match(value):
        return None
    try:
        return datetime.strptime(value, POST_DAY_FORMAT).date()
    except ValueError:
        return None


def estimate_post_day(now: datetime, age: timedelta) -> date:
    """Day the post was published: `now - age`, as a UTC calendar day."""
    return (now - age).astimezone(UTC).date()


def is_future_day(day: date, now: datetime) -> bool:
    """True if the day is after the UTC day of `now` plus one day of tolerance."""
    return day > (now.astimezone(UTC) + FUTURE_DAY_TOLERANCE).date()


def is_valid_post_timestamp(value: int) -> bool:
    """True for a 10-digit Unix timestamp (first digit non-zero)."""
    return MIN_POST_TIMESTAMP <= value <= MAX_POST_TIMESTAMP


def timestamp_utc_day(timestamp: int) -> date:
    """UTC calendar day of a Unix timestamp."""
    return datetime.fromtimestamp(timestamp, tz=UTC).date()


def timestamp_matches_day(timestamp: int, day: date) -> bool:
    """True if the UTC day of the timestamp is at most one day away from `day`.

    The post day is the user's local day while the timestamp is read in UTC: the
    two may differ by one day (time zones go up to +/- 14 h).
    """
    return abs(timestamp_utc_day(timestamp) - day) <= FUTURE_DAY_TOLERANCE


def floor_to_minute(moment: datetime) -> int:
    """Unix timestamp of `moment` rounded down to the minute."""
    seconds = int(moment.timestamp())
    return seconds - seconds % 60


def is_future_timestamp(timestamp: int, now: datetime) -> bool:
    """True if the timestamp is later than `now` plus FUTURE_TOLERANCE (clock skew)."""
    return timestamp > int((now + FUTURE_TOLERANCE).timestamp())


def compute_search_window(
    day: date,
    now: datetime,
    timestamp: int | None = None,
    margins: SearchWindowSettings | None = None,
) -> SearchWindow:
    """Direct-search window for a mandatory post day, refined by an optional timestamp.

    Day only: from midnight UTC of `day` minus the day margin back to the end of that day
    plus the day margin forward.
    With a timestamp: `timestamp - back .. timestamp + forward` using the timestamp margins
    (no extra 24 h). The margins come from the saved settings
    (`margins`, read at launch time); without them the defaults apply (WINDOW_MARGIN_HOURS,
    TIMESTAMP_MARGIN_HOURS). Raises ValueError for a day or timestamp in the future.
    """
    if is_future_day(day, now) or (timestamp is not None and is_future_timestamp(timestamp, now)):
        raise ValueError("post date is in the future")
    if timestamp is not None:
        return SearchWindow(
            day=day,
            hours_back=margins.timestamp_hours_back if margins else TIMESTAMP_MARGIN_HOURS,
            hours_forward=margins.timestamp_hours_forward if margins else TIMESTAMP_MARGIN_HOURS,
            timestamp=timestamp,
        )
    return SearchWindow(
        day=day,
        hours_back=margins.day_hours_back if margins else WINDOW_MARGIN_HOURS,
        hours_forward=margins.day_hours_forward if margins else WINDOW_MARGIN_HOURS,
    )
