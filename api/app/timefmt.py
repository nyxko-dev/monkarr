"""UTC timestamps as stored and exposed: ISO 8601 with a `Z` suffix, second precision."""

from datetime import UTC, datetime


def to_iso(moment: datetime) -> str:
    """Format a moment as `YYYY-MM-DDTHH:MM:SSZ` (naive values are taken as UTC)."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def from_iso(value: str) -> datetime:
    """Parse a value written by `to_iso`; raises ValueError otherwise."""
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
