"""Exclusion list applied to parsed values (ADR 0016).

Entries are applied in list order; an exact entry removes every case-insensitive occurrence
of its text, a regular expression removes every match. When something was removed, runs of
spaces are collapsed and the edges are trimmed like any parsed value (R3.3); a value left empty
is absent. A value no entry touched is returned as it is: a header with two spaces in a row
must reach the Usenet search unchanged.
"""

import re
from functools import lru_cache

from app.groups import normalize_group
from app.parse_settings import ExclusionSettings, compile_exclusion
from app.value_edges import strip_artifacts

_SPACE_RUNS = re.compile(r"\s{2,}")


@lru_cache(maxsize=16)
def _compiled(entries: tuple[tuple[str, bool], ...]) -> tuple[re.Pattern[str], ...]:
    return tuple(compile_exclusion(pattern, regex) for pattern, regex in entries)


class ExclusionSet:
    """The compiled exclusions of the Settings (cached by content)."""

    def __init__(self, settings: ExclusionSettings | None = None) -> None:
        entries = tuple((e.pattern, e.regex) for e in settings.entries) if settings else ()
        self._patterns = _compiled(entries)

    def __bool__(self) -> bool:
        return bool(self._patterns)

    def clean(self, value: str) -> str | None:
        """The value without the excluded parts, or None when nothing is left."""
        cleaned = value
        for pattern in self._patterns:
            cleaned = pattern.sub("", cleaned)
        if cleaned == value:
            return value
        cleaned = strip_artifacts(_SPACE_RUNS.sub(" ", cleaned))
        return cleaned or None

    def clean_optional(self, value: str | None) -> str | None:
        return None if value is None else self.clean(value)

    def clean_group(self, group: str) -> str | None:
        """A group name without the excluded parts; None when empty or no longer valid."""
        cleaned = self.clean(group)
        if cleaned is None or cleaned == group:
            return cleaned
        try:
            return normalize_group(cleaned)
        except ValueError:
            return None

    def clean_groups(self, groups: list[str]) -> list[str]:
        """Each group cleaned; the dropped ones are gone, duplicates merged in order."""
        kept = (self.clean_group(group) for group in groups)
        return list(dict.fromkeys(group for group in kept if group is not None))
