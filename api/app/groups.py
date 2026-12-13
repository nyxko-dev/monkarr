"""Usenet group name normalization and validation."""

import re
from collections.abc import Iterable

MAX_GROUPS = 10
"""Maximum number of groups accepted for one search."""

SHORT_PREFIX = "a.b."
LONG_PREFIX = "alt.binaries."

# Usenet newsgroup names: dot-separated lowercase components made of letters,
# digits, '+', '-' and '_'; at least two components.
_GROUP_RE = re.compile(r"^[a-z0-9][a-z0-9+_-]*(?:\.[a-z0-9+_-]+)+$")

# Separators between groups in a forum value: whitespace, commas, semicolons.
_SPLIT_RE = re.compile(r"[\s,;]+")

# Characters allowed at the edges of a group token; anything else at the edges
# (copy-icon glyphs, bullets, quotes, brackets) is treated as a copy artifact.
_EDGE_JUNK_RE = re.compile(r"^[^a-z0-9]+|[^a-z0-9+_-]+$")


def normalize_group(raw: str) -> str:
    """Normalize one group name and validate its shape.

    Lowercases, expands the `a.b.` shorthand to `alt.binaries.`, then checks
    the newsgroup name pattern. Raises ValueError if the result is not a valid
    group name (no arbitrary fragment is accepted as a group).
    """
    name = raw.strip().lower()
    if name.startswith(SHORT_PREFIX):
        name = LONG_PREFIX + name[len(SHORT_PREFIX) :]
    if len(name) > 300 or not _GROUP_RE.fullmatch(name):
        raise ValueError("invalid group name")
    return name


def dedupe(groups: Iterable[str]) -> list[str]:
    """Remove duplicates while keeping the first-appearance order."""
    return list(dict.fromkeys(groups))


def normalize_groups(raw_groups: Iterable[str]) -> list[str]:
    """Strictly normalize a user-provided list: any invalid group is an error."""
    groups = dedupe(normalize_group(g) for g in raw_groups if g.strip())
    if not groups:
        raise ValueError("at least one group is required")
    if len(groups) > MAX_GROUPS:
        raise ValueError(f"at most {MAX_GROUPS} groups are allowed")
    return groups


def extract_groups(text: str) -> tuple[list[str], int]:
    """Leniently extract groups from a forum/OCR value.

    Splits on whitespace/commas/semicolons, trims copy artifacts at token edges,
    keeps only tokens that validate as group names, dedupes in order and caps
    the list at MAX_GROUPS. Returns (groups, number_of_rejected_tokens).
    """
    groups: list[str] = []
    rejected = 0
    for token in _SPLIT_RE.split(text.lower()):
        cleaned = _EDGE_JUNK_RE.sub("", token)
        if not cleaned:
            continue  # pure artifact (icon glyph, bullet...): not a group candidate
        try:
            groups.append(normalize_group(cleaned))
        except ValueError:
            rejected += 1
    unique = dedupe(groups)
    rejected += max(0, len(unique) - MAX_GROUPS)
    return unique[:MAX_GROUPS], rejected


def groups_only_line(line: str) -> list[str] | None:
    """Groups of a line made only of valid group names, else None.

    Copy artifacts around tokens are ignored; any other token (a word, a date,
    a fragment) disqualifies the whole line. Used to recover a group line that
    OCR emitted without its label (see parser, rule R3.9).
    """
    groups: list[str] = []
    for token in _SPLIT_RE.split(line.lower()):
        cleaned = _EDGE_JUNK_RE.sub("", token)
        if not cleaned:
            continue
        try:
            groups.append(normalize_group(cleaned))
        except ValueError:
            return None
    return groups or None
