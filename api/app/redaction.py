"""Sanitization of the nzb-monkey-go output before it is stored in the entry log.

The real binary prints the reference password in clear ("Password: ...") and
emits ANSI sequences even with `use_ansi_codes = false`. Everything it writes is
treated as untrusted: control sequences are stripped, every known secret (and
its URL-encoded variants) is masked, password lines are masked entirely, lines
are capped and the "Ending program in" countdown is dropped.
"""

import re
import unicodedata
from collections.abc import Iterable
from typing import Literal
from urllib.parse import quote, quote_plus

MASK = "•••••"
MAX_LINE_LENGTH = 500
"""Maximum length of a sanitized line."""

RAW_LINE_LIMIT = 4096
"""Maximum raw line length kept in memory before sanitizing."""

EventLevel = Literal["info", "warning", "error"]

_ANSI_RE = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]"  # CSI sequences
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?"  # OSC sequences
    r"|\x1b[@-Z\\-_]"  # two-byte escapes
)
_CURSOR_RESET_RE = re.compile(r"\x1b\[[0-9;]*[GK]")
_PASSWORD_LINE_RE = re.compile(r"(?i)\b(password|passwd|pass|pwd)(\s*[:=]\s*).*$")
_LEVEL_RE = re.compile(r"^\s*(WARNING|ERROR|INFO)\s*:\s*(.*)$", re.IGNORECASE)
_COUNTDOWN_MARKER = "ending program in"


def split_segments(text: str) -> list[str]:
    """Split raw output into logical lines.

    Besides `\\n` / `\\r`, the cursor-reset sequences the binary uses to redraw
    its countdown (`ESC[G`, `ESC[K`) separate segments.
    """
    return re.split(r"[\r\n]+", _CURSOR_RESET_RE.sub("\n", text))


def strip_control(text: str) -> str:
    """Remove ANSI sequences and control/format characters (tabs become spaces)."""
    text = _ANSI_RE.sub("", text).replace("\t", " ")
    return "".join(ch for ch in text if unicodedata.category(ch) not in ("Cc", "Cf"))


class Redactor:
    """Masks known secrets in program output."""

    def __init__(self, secrets: Iterable[str]) -> None:
        variants: set[str] = set()
        for secret in secrets:
            if not secret:
                continue
            forms = (secret, quote(secret, safe=""), quote(secret, safe="/"), quote_plus(secret))
            for form in forms:
                variants.add(form)
                variants.add(re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), form))
        self._max_len = max((len(v) for v in variants), default=0)
        ordered = sorted(variants, key=len, reverse=True)  # longest first: no partial leftovers
        self._pattern = re.compile("|".join(re.escape(v) for v in ordered)) if ordered else None

    @property
    def max_secret_length(self) -> int:
        """Length of the longest masked form (used to avoid cutting a secret in half)."""
        return self._max_len

    def mask_secrets(self, text: str) -> str:
        return self._pattern.sub(MASK, text) if self._pattern else text

    def sanitize(self, raw: str) -> tuple[EventLevel, str] | None:
        """Return the (level, message) of one output line, or None to drop it."""
        line = self.mask_secrets(strip_control(raw)).strip()
        # A password line is masked whatever its value, even if it is not a known secret.
        line = _PASSWORD_LINE_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{MASK}", line)
        if not line or _COUNTDOWN_MARKER in line.lower():
            return None
        level: EventLevel = "info"
        if match := _LEVEL_RE.match(line):
            tag = match.group(1).upper()
            level = "warning" if tag == "WARNING" else "error" if tag == "ERROR" else "info"
            line = match.group(2).strip() or line
        if len(line) > MAX_LINE_LENGTH:
            line = line[: MAX_LINE_LENGTH - 1] + "…"
        return level, line


class LineAssembler:
    """Reassembles decoded output chunks into raw lines, bounded in memory.

    A line longer than RAW_LINE_LIMIT is cut: its last `guard` characters (the
    length of the longest secret form) are dropped and the rest of that line is
    discarded, so a secret straddling the cut can never be shown in part.
    """

    def __init__(self, guard: int = 0) -> None:
        self._buffer = ""
        self._discarding = False
        self._guard = guard

    def feed(self, text: str) -> list[str]:
        """Add decoded text; return the lines completed so far."""
        if self._discarding:
            parts = split_segments(text)
            if len(parts) == 1:
                return []
            self._discarding = False
            parts = parts[1:]
        else:
            parts = split_segments(self._buffer + text)
        self._buffer = parts.pop()
        lines = list(parts)
        if len(self._buffer) > RAW_LINE_LIMIT:
            keep = max(RAW_LINE_LIMIT - self._guard, 0)
            lines.append(self._buffer[:keep] + "…")
            self._buffer = ""
            self._discarding = True
        return lines

    def flush(self) -> list[str]:
        """Return the pending partial line, if any."""
        pending, self._buffer = self._buffer, ""
        self._discarding = False
        return [pending] if pending else []
