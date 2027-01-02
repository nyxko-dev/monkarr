"""Masking of secrets in the lines the search writes to the entry log (R7.1).

The lines of the search are fixed formats that hold no secret in the first place; this is a
second line of defense: control sequences are stripped, every known secret (and its URL-encoded
variants) is masked, and lines are capped.
"""

import re
import unicodedata
from collections.abc import Iterable
from typing import Literal
from urllib.parse import quote, quote_plus

MASK = "•••••"
MAX_LINE_LENGTH = 500
"""Maximum length of a sanitized line."""

EventLevel = Literal["info", "warning", "error"]

_ANSI_RE = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]"  # CSI sequences
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?"  # OSC sequences
    r"|\x1b[@-Z\\-_]"  # two-byte escapes
)


def strip_control(text: str) -> str:
    """Remove ANSI sequences and control/format characters (tabs become spaces)."""
    text = _ANSI_RE.sub("", text).replace("\t", " ")
    return "".join(ch for ch in text if unicodedata.category(ch) not in ("Cc", "Cf"))


class Redactor:
    """Masks known secrets in a log line."""

    def __init__(self, secrets: Iterable[str]) -> None:
        variants: set[str] = set()
        for secret in secrets:
            if not secret:
                continue
            forms = (secret, quote(secret, safe=""), quote(secret, safe="/"), quote_plus(secret))
            for form in forms:
                variants.add(form)
                variants.add(re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), form))
        ordered = sorted(variants, key=len, reverse=True)  # longest first: no partial leftovers
        self._pattern = re.compile("|".join(re.escape(v) for v in ordered)) if ordered else None

    def mask_secrets(self, text: str) -> str:
        return self._pattern.sub(MASK, text) if self._pattern else text

    def clean(self, raw: str) -> str:
        """One log line: control characters removed, secrets masked, length capped."""
        line = self.mask_secrets(strip_control(raw)).strip()
        if len(line) > MAX_LINE_LENGTH:
            line = line[: MAX_LINE_LENGTH - 1] + "…"
        return line
