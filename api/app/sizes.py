"""File size read from a feed value (R14.24): bytes, or a number with a unit (base 1024)."""

import re

MAX_SIZE_BYTES = 1 << 50
"""1 PiB: anything above is not a real release size."""

_UNITS: dict[str, int] = {
    "": 1,
    "b": 1,
    "o": 1,
    "bytes": 1,
    "octets": 1,
    "k": 1 << 10,
    "kb": 1 << 10,
    "kib": 1 << 10,
    "ko": 1 << 10,
    "m": 1 << 20,
    "mb": 1 << 20,
    "mib": 1 << 20,
    "mo": 1 << 20,
    "g": 1 << 30,
    "gb": 1 << 30,
    "gib": 1 << 30,
    "go": 1 << 30,
    "t": 1 << 40,
    "tb": 1 << 40,
    "tib": 1 << 40,
    "to": 1 << 40,
}
# A number (`1468006400`, `1.4`, `1,4`, `1 468 006 400`) then an optional unit.
_SIZE_RE = re.compile(r"^(\d+(?:[   ]\d{3})*(?:[.,]\d+)?)\s*([A-Za-z]*)$")


def parse_size(text: str | None) -> int | None:
    """The size in bytes, or None when the text is not a size or the size is 0.

    A plain number is bytes (thousands may be separated by spaces); `KB`/`MB`/`GB`/`TB`, their
    `KiB` forms and the French `Ko`/`Mo`/`Go`/`To` are multiples of 1024. A decimal comma is
    read as a point. The result is rounded down to whole bytes.
    """
    if text is None:
        return None
    match = _SIZE_RE.match(text.strip())
    if match is None:
        return None
    number, unit = match.groups()
    factor = _UNITS.get(unit.lower())
    if factor is None:
        return None
    digits = re.sub(r"[   ]", "", number).replace(",", ".")
    if factor == 1 and "." in digits:
        return None  # a fraction of a byte is not a size
    whole, _, fraction = digits.partition(".")
    # Exact integer arithmetic (no float rounding on large byte counts).
    size = int(whole) * factor + (int(fraction) * factor // 10 ** len(fraction) if fraction else 0)
    if size <= 0 or size > MAX_SIZE_BYTES:
        return None
    return size
