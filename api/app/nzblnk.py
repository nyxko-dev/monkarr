"""NZBLNK URI detection and parsing (https://nzblnk.info/).

Format: `nzblnk:?t=<title>&h=<header>[&g=<group>]...[&p=<password>]`, with
`t` and `h` mandatory and `g` repeatable. nzb-monkey-go also accepts the
`nzblnk://?` spelling and a `d` date parameter (DD.MM.YYYY or Unix timestamp).

The URI is only parsed as text: it is never opened or followed. The `p`
(password) parameter is never part of `Nzblnk`: only `nzblnk_password` reads
it, for pasted text and for the OCR text of a screenshot (rule R3.6, ADR 0017).
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import parse_qs

from app.groups import extract_groups
from app.search_window import PostDate, is_valid_post_timestamp, parse_post_date
from app.validation import MAX_FIELD_LENGTH, has_control_chars

_NZBLNK_RE = re.compile(r"nzblnk:(?://)?\?([^\s<>\"'`]+)", re.IGNORECASE)
_TIMESTAMP_RE = re.compile(r"^\d{9,11}$")


class NzblnkError(ValueError):
    """The URI was recognized but is malformed or has invalid components."""


@dataclass(frozen=True)
class Nzblnk:
    """Validated NZBLNK content (without any password)."""

    title: str
    subject: str
    groups: list[str]
    post_date: PostDate | None
    post_timestamp: int | None = None
    """Exact Unix timestamp when `d` was one (10 digits, as the binary requires)."""


class NzblnkPasswordError(ValueError):
    """The `p` parameter is present but repeated, empty, too long or has control characters."""


def nzblnk_password(query: str) -> str | None:
    """Read the `p` (reference password) parameter of a valid NZBLNK query.

    None when absent. Raises NzblnkPasswordError for an unusable value. The value
    is returned as is (no trimming beyond the field check): it is a secret, never
    logged, and the caller decides whether it may be used (pasted text only).
    """
    params = parse_qs(query, keep_blank_values=True, max_num_fields=50)
    values = params.get("p", [])
    if not values:
        return None
    value = values[0]
    if (
        len(values) > 1
        or not value.strip()
        or len(value) > MAX_FIELD_LENGTH
        or has_control_chars(value)
    ):
        raise NzblnkPasswordError("parameter 'p' is invalid")
    return value


def find_nzblnk(text: str) -> str | None:
    """Return the query part of the first NZBLNK URI in `text`, if any."""
    match = _NZBLNK_RE.search(text)
    return match.group(1) if match else None


def _single(params: dict[str, list[str]], key: str, required: bool) -> str | None:
    """Read a single-valued parameter and validate it as a user field."""
    values = params.get(key, [])
    if len(values) > 1:
        raise NzblnkError(f"parameter '{key}' is repeated")
    if not values:
        if required:
            raise NzblnkError(f"parameter '{key}' is missing")
        return None
    value = values[0].strip()
    if not value or len(value) > MAX_FIELD_LENGTH or has_control_chars(value):
        raise NzblnkError(f"parameter '{key}' is invalid")
    return value


def _required(params: dict[str, list[str]], key: str) -> str:
    """Read a mandatory single-valued parameter."""
    value = _single(params, key, required=True)
    if value is None:  # unreachable: _single raises when a required key is missing
        raise NzblnkError(f"parameter '{key}' is missing")
    return value


def _parse_date(raw: str) -> PostDate:
    """Read the `d` parameter: DD.MM.YYYY or a Unix timestamp (seconds)."""
    if _TIMESTAMP_RE.match(raw):
        return PostDate(value=datetime.fromtimestamp(int(raw), tz=UTC), has_time=True)
    parsed = parse_post_date(raw)
    if parsed is None:
        raise NzblnkError("parameter 'd' is invalid")
    return parsed


def parse_nzblnk(query: str) -> Nzblnk:
    """Parse and validate the query part of an NZBLNK URI.

    Raises NzblnkError when mandatory parameters are missing or any component
    is invalid; callers then fall back to label-based parsing.
    """
    try:
        params = parse_qs(query, keep_blank_values=True, max_num_fields=50)
    except ValueError as exc:
        raise NzblnkError("too many parameters") from exc
    title = _required(params, "t")
    subject = _required(params, "h")
    raw_groups = params.get("g", [])
    groups, rejected = extract_groups(" ".join(raw_groups))
    if rejected:
        raise NzblnkError("parameter 'g' is invalid")
    raw_date = _single(params, "d", required=False)
    post_date = _parse_date(raw_date) if raw_date is not None else None
    timestamp = (
        int(raw_date)
        if raw_date is not None
        and _TIMESTAMP_RE.match(raw_date)
        and is_valid_post_timestamp(int(raw_date))
        else None
    )
    return Nzblnk(
        title=title,
        subject=subject,
        groups=groups,
        post_date=post_date,
        post_timestamp=timestamp,
    )
