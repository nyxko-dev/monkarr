"""Label regex of the forum text parser, built from the configured labels (ADR 0017).

The regex is cached by the content of the labels: saving other labels simply produces another
key, so the next parse uses a regex built from them while the unchanged ones stay cached.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

from app.label_defaults import fold_text

IGNORED_KEY = "__ignored__"
"""Key of the labels whose value is never extracted (they only end the previous value)."""

LabelKey = tuple[tuple[tuple[str, tuple[str, ...]], ...], tuple[str, ...]]
"""Hashable content of the labels: ((field, aliases), ...) and the ignored labels."""


@dataclass(frozen=True)
class Segment:
    key: str
    value: str


def _alias_pattern(alias: str) -> str:
    """Regex for one alias over folded text: flexible spacing, optional "(s)" gap.

    Spaces between words are optional: OCR often glues words ("dansles groupes"),
    and an unrecognised long label would let its last word ("groupes") be taken
    for a shorter label.
    """
    words = fold_text(alias).split()
    escaped = r"\s*".join(re.escape(word) for word in words)
    return escaped.replace(r"\(", r"\s*\(")


@dataclass(frozen=True)
class LabelMatcher:
    regex: re.Pattern[str]
    keys: tuple[str, ...]
    """For each named group `k<i>` of the regex, the canonical key of its label."""

    def segments(self, text: str) -> list[Segment]:
        """Split text into (label key, raw value) pairs; a value runs to the next label."""
        matches = list(self.regex.finditer(fold_text(text)))
        found: list[Segment] = []
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            group_index = next(
                int(name[1:]) for name, value in match.groupdict().items() if value is not None
            )
            found.append(Segment(key=self.keys[group_index], value=text[match.end() : end]))
        return found


@lru_cache(maxsize=8)
def matcher_for(key: LabelKey) -> LabelMatcher:
    """One alternation of every alias, longest first, followed by a colon.

    Longest-first ordering makes "Nom à chercher dans les groupes" win over the
    "groupes" it contains; finditer then never re-matches inside a label.
    """
    fields, ignored = key
    entries = [(alias, name) for name, aliases in fields for alias in aliases]
    entries += [(alias, IGNORED_KEY) for alias in ignored]
    entries.sort(key=lambda entry: len(entry[0]), reverse=True)
    groups = [
        f"(?P<k{index}>{_alias_pattern(alias)})" for index, (alias, _key) in enumerate(entries)
    ]
    regex = re.compile(rf"(?<![\w.])(?:{'|'.join(groups)})\s*[:：;]")
    return LabelMatcher(regex, tuple(name for _alias, name in entries))
