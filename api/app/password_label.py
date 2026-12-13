"""Reference password read from the forum password label (rule R3.6, ADR 0017).

Kept apart from the parser on purpose: `ParsedFields` never holds a password. The value is
never logged (this module has no logger) and no exclusion is applied to it.
"""

import re
from dataclasses import dataclass

from app.label_defaults import PASSWORD_KEY
from app.label_matcher import matcher_for
from app.parse_settings import LabelSettings, default_labels
from app.validation import MAX_FIELD_LENGTH, has_control_chars

# An inline separator left before the next label ("Mot de passe : abc / Posteur : x"):
# a `/` or `|` preceded by a space at the end of the value (or alone). One glued to the password
# ("ab/c", "abc/") is part of it (ADR 0017).
_TRAILING_SEPARATOR = re.compile(r"(?:^|\s+)[/|]+$")


@dataclass(frozen=True)
class LabelPassword:
    """Outcome of the password label lookup: a usable value, or an unusable one."""

    value: str | None = None
    invalid: bool = False
    """A password label was found, but its value is unusable (`password_label_invalid`)."""


def password_from_labels(text: str, labels: LabelSettings | None = None) -> LabelPassword:
    """Value of the first password label of `text`.

    The value is the first non-blank line after the label, edges trimmed, an inline separator
    (` /` or ` |` at the end) removed, and otherwise kept as written (no space collapsing, no
    exclusion). An empty value gives nothing; a value that is
    longer than the field limit or holds control characters is refused (`invalid`). Only the
    first password label counts, even when its value is unusable.
    """
    matcher = matcher_for((labels or default_labels()).cache_key())
    segment = next((seg for seg in matcher.segments(text) if seg.key == PASSWORD_KEY), None)
    if segment is None:
        return LabelPassword()
    line = next((line.strip() for line in segment.value.splitlines() if line.strip()), None)
    value = _TRAILING_SEPARATOR.sub("", line) if line is not None else None
    if not value:
        return LabelPassword()
    if len(value) > MAX_FIELD_LENGTH or has_control_chars(value):
        return LabelPassword(invalid=True)
    return LabelPassword(value=value)
