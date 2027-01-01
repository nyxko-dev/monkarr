"""Trimming of the artifacts found at the edges of a parsed value (rule R3.3)."""

import unicodedata

# Copy-icon glyphs and similar artifacts: symbols, private-use (icon fonts),
# unassigned and format characters, trimmed from value edges only.
_ARTIFACT_CATEGORIES = frozenset({"So", "Co", "Cn", "Cf", "Zs"})
# Copy/duplicate icons that Unicode files under math or technical symbols.
_COPY_ICON_GLYPHS = frozenset("⧉⎘❐❏🗐🗍")
_VALUE_SEPARATORS = "/|"


def is_edge_artifact(ch: str) -> bool:
    """Whitespace, inline field separator or copy-icon glyph."""
    return (
        ch.isspace()
        or ch in _VALUE_SEPARATORS
        or ch in _COPY_ICON_GLYPHS
        or unicodedata.category(ch) in _ARTIFACT_CATEGORIES
    )


def strip_artifacts(value: str) -> str:
    """Trim artifacts from value edges only: inner characters are never removed."""
    start, end = 0, len(value)
    while start < end and is_edge_artifact(value[start]):
        start += 1
    while end > start and is_edge_artifact(value[end - 1]):
        end -= 1
    return value[start:end]
