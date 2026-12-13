"""Safe parsing of an NZB into a small summary for the preview.

The document comes from the Usenet and is untrusted: size is capped, any
DOCTYPE or entity declaration is refused before and during parsing (no entity
expansion, no external resource) except one external DOCTYPE header before the
root, whatever its name and identifiers (PUBLIC or SYSTEM), as long as it has no
internal subset: indexers each write their own. It is cut off before parsing and
its DTD is never fetched; and only counters and short sanitized strings
leave this module. The `<meta type="password">` value is never returned, only
its presence.
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import UTC, datetime
from xml.parsers import expat

from app.nzb_file import MAX_NZB_BYTES

NZB_NAMESPACE = "http://www.newzbin.com/DTD/2003/nzb"
NZB_NAMESPACES = (NZB_NAMESPACE, "https://www.newzbin.com/DTD/2003/nzb")
"""The NZB namespace, also written with `https` by some indexers (binsearch, nzbindex)."""
MAX_POSTERS = 5
MAX_TEXT_LENGTH = 300
_FORBIDDEN_MARKERS = (b"<!doctype", b"<!entity")
CANONICAL_DOCTYPE = (
    b'<!DOCTYPE nzb PUBLIC "-//newzBin//DTD NZB 1.1//EN" '
    b'"http://www.newzbin.com/DTD/nzb/nzb-1.1.dtd">'
)
"""The header every NZB written by nzb-monkey-go starts with: no internal subset, no entity."""
_WS = rb"[ \t\r\n]+"
_LITERAL = rb"(?:\"[^\"<>\[\]]{0,500}\"|'[^'<>\[\]]{0,500}')"
EXTERNAL_DOCTYPE = re.compile(
    rb"<!DOCTYPE" + _WS + rb"[A-Za-z_:][A-Za-z0-9_.:-]{0,64}"
    rb"(?:" + _WS + rb"(?:PUBLIC" + _WS + _LITERAL + rb"(?:" + _WS + _LITERAL + rb")?"
    rb"|SYSTEM" + _WS + _LITERAL + rb"))?[ \t\r\n]*>"
)
"""The tolerated header (R6.13): `<!DOCTYPE name>`, optionally with a PUBLIC or SYSTEM
identifier, any value. No internal subset can fit (`[` is excluded everywhere), so no entity
can be declared through it; the DTD it names is never fetched."""


class NzbParseError(Exception):
    """The NZB is refused. `code` is stable; messages never contain NZB content."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class NzbSummary:
    file_count: int
    total_bytes: int
    segment_count: int
    groups: tuple[str, ...]
    posters: tuple[str, ...]
    posted_at: datetime | None
    largest_file_subject: str | None
    has_par2: bool


def _forbidden(*_: object) -> None:
    raise NzbParseError("nzb_forbidden_xml", "The NZB uses a DOCTYPE or entity declaration")


def _qualified(name: str) -> str:
    """expat reports `uri}local` with namespace processing on: turn it into `{uri}local`."""
    return "{" + name if "}" in name else name


def _parse_root(content: bytes) -> ET.Element:
    if len(content) > MAX_NZB_BYTES:
        raise NzbParseError("nzb_too_large", "The NZB is too large")
    if b"\x00" in content[:4096]:  # UTF-16/32 would hide the markers from the byte check
        raise NzbParseError("nzb_invalid", "The NZB is not a valid document")
    found = EXTERNAL_DOCTYPE.search(content)
    if found and b"<nzb" not in content[: found.start()].lower():
        # One external header only, before the root; anything else stays refused below.
        content = content[: found.start()] + content[found.end() :]
    lowered = content.lower()
    if any(marker in lowered for marker in _FORBIDDEN_MARKERS):
        _forbidden()
    # expat directly (the C ElementTree parser does not expose its handlers): it reports
    # DOCTYPE and entity declarations before using them, as a second line of defense.
    parser = expat.ParserCreate(namespace_separator="}")
    parser.buffer_text = True
    parser.StartDoctypeDeclHandler = _forbidden
    parser.EntityDeclHandler = _forbidden
    stack: list[ET.Element] = []
    roots: list[ET.Element] = []

    def start(name: str, attributes: dict[str, str]) -> None:
        element = ET.Element(
            _qualified(name), {_qualified(key): value for key, value in attributes.items()}
        )
        if stack:
            stack[-1].append(element)
        else:
            roots.append(element)
        stack.append(element)

    def text(data: str) -> None:
        if stack and not len(stack[-1]):  # text before the first child only: all we read
            stack[-1].text = (stack[-1].text or "") + data

    parser.StartElementHandler = start
    parser.EndElementHandler = lambda _name: stack.pop()
    parser.CharacterDataHandler = text
    try:
        parser.Parse(content, True)
    except NzbParseError:
        raise
    except expat.ExpatError, ValueError, RecursionError:
        raise NzbParseError("nzb_invalid", "The NZB is not a valid document") from None
    if not roots:
        raise NzbParseError("nzb_invalid", "The NZB is not a valid document")
    return roots[0]


def _local(tag: str) -> str:
    """Tag without namespace; a foreign namespace is refused by the caller."""
    return tag.rsplit("}", 1)[-1]


def _namespace_ok(tag: str) -> bool:
    return not tag.startswith("{") or any(tag.startswith(f"{{{ns}}}") for ns in NZB_NAMESPACES)


def _clean(text: str | None) -> str:
    """Single-line, control-free, truncated text (shown as plain text by the UI)."""
    cleaned = "".join(" " if ord(ch) < 0x20 or ord(ch) == 0x7F else ch for ch in (text or ""))
    return " ".join(cleaned.split())[:MAX_TEXT_LENGTH]


def _int(value: str | None) -> int:
    if value is None or not value.isascii() or not value.isdigit() or len(value) > 15:
        raise NzbParseError("nzb_invalid", "The NZB has an invalid number")
    return int(value)


def summarize_nzb(content: bytes) -> NzbSummary:
    """Parse `content` and return its summary. Raises NzbParseError (never anything else)."""
    root = _parse_root(content)
    if _local(root.tag) != "nzb" or not _namespace_ok(root.tag):
        raise NzbParseError("nzb_invalid", "The document is not an NZB")
    groups: dict[str, None] = {}
    posters: dict[str, None] = {}
    dates: list[int] = []
    file_count = segment_count = total_bytes = 0
    largest_bytes = -1
    largest_subject: str | None = None
    has_par2 = False
    for element in root:
        if not _namespace_ok(element.tag):
            raise NzbParseError("nzb_invalid", "The NZB uses an unknown namespace")
        name = _local(element.tag)
        if name == "head":
            continue  # <meta> (title, password...) is not part of the summary
        if name == "file":
            file_count += 1
            subject = _clean(element.get("subject"))
            has_par2 = has_par2 or ".par2" in subject.lower()
            if poster := _clean(element.get("poster")):
                posters.setdefault(poster)
            if element.get("date") is not None:
                dates.append(_int(element.get("date")))
            file_bytes = 0
            for child in element.iter():
                child_name = _local(child.tag)
                if child_name == "group" and (group := _clean(child.text)):
                    groups.setdefault(group)
                elif child_name == "segment":
                    segment_count += 1
                    file_bytes += _int(child.get("bytes"))
            total_bytes += file_bytes
            if file_bytes > largest_bytes:
                largest_bytes, largest_subject = file_bytes, subject or None
    if file_count == 0:
        raise NzbParseError("nzb_invalid", "The NZB contains no file")
    return NzbSummary(
        file_count=file_count,
        total_bytes=total_bytes,
        segment_count=segment_count,
        groups=tuple(groups),
        posters=tuple(posters)[:MAX_POSTERS],
        posted_at=_to_datetime(min(dates)) if dates else None,
        largest_file_subject=largest_subject,
        has_par2=has_par2,
    )


@dataclass(frozen=True)
class NzbHead:
    """The `<head>` metadata of an NZB (first value of each type). Holds a password: never log."""

    name: str | None
    category: str | None
    password: str | None = field(repr=False)


def read_head(content: bytes) -> NzbHead:
    """`<meta type="name|title|category|password">` of an NZB. Raises NzbParseError.

    Name and category are cleaned like every summary string; the password is returned as
    written (edges trimmed), for the user to check: the caller validates it.
    """
    root = _parse_root(content)
    if _local(root.tag) != "nzb" or not _namespace_ok(root.tag):
        raise NzbParseError("nzb_invalid", "The document is not an NZB")
    found: dict[str, str] = {}
    for element in root:
        if _local(element.tag) != "head":
            continue
        for meta in element:
            kind = (meta.get("type") or "").strip().lower()
            value = (meta.text or "").strip()
            if _local(meta.tag) == "meta" and value and kind not in found:
                found[kind] = value
    name = _clean(found.get("name") or found.get("title")) or None
    category = _clean(found.get("category")) or None
    return NzbHead(name=name, category=category, password=found.get("password") or None)


def _to_datetime(timestamp: int) -> datetime | None:
    try:
        return datetime.fromtimestamp(timestamp, UTC)
    except OverflowError, OSError, ValueError:
        return None
