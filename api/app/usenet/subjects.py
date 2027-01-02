"""Parsing of a Usenet binary subject into its counters and file name (R24.7).

Typical subjects, in every variant the search has to read:

    Header text [001/113] - "name.7z.001" yEnc (20/69)
    [001/113] "name.7z.001" (20/69)
    Header <1/3> "name.rar" (1/50)
    Header 1 of 3 "name.rar" (1/50)

- the file counter is `[k/N]`, else `<k/N>`, else `(k/N)` (when another `(p/P)` follows),
  else a bare `k/N` or `k of N` outside the quoted name;
- the file name is the last quoted text;
- the segment counter is the last `(p/P)`;
- the `yEnc` keyword is not required.

A subject without counters still parses: it is a one-segment, one-file entry.
"""

import re
from dataclasses import dataclass

_SEGMENT = re.compile(r"\(\s*(\d{1,6})\s*(?:/|of)\s*(\d{1,6})\s*\)")
_QUOTED = re.compile(r'"([^"]+)"')
_FILE_COUNTERS = (
    re.compile(r"\[\s*(\d{1,6})\s*(?:/|of)\s*(\d{1,6})\s*\]"),
    re.compile(r"<\s*(\d{1,6})\s*(?:/|of)\s*(\d{1,6})\s*>"),
)
_FILE_PAREN = re.compile(r"\(\s*(\d{1,6})\s*(?:/|of)\s*(\d{1,6})\s*\)")
_FILE_BARE = re.compile(r"(?<![\w.])(\d{1,6})\s*(?:/|\bof\b)\s*(\d{1,6})(?![\w.])")
_TRAILING_PUNCTUATION = " \t-–—:|,;"
_YENC = re.compile(r"\byEnc\b", re.IGNORECASE)
_SPACES = re.compile(r"\s+")
_EXTENSION_SUFFIXES = re.compile(
    r"(?:\.(?:part\d+\.rar|vol\d+[+-]\d+\.par2|par2|rar|r\d{2,3}|7z|zip|z\d{2}|\d{3}|nfo|sfv|"
    r"mkv|mp4|avi|nzb|txt|jpg|iso))+$",
    re.IGNORECASE,
)
MAX_COUNTER = 999_999


@dataclass(frozen=True, slots=True)
class ParsedSubject:
    """What a subject says about its place in a post. Numbers start at 1."""

    header: str
    """Lower-cased header text before the file name, counters removed (may be empty)."""
    file_name: str
    """The quoted file name; the whole subject when it has none."""
    file_index: int
    file_total: int | None
    """None when the subject has no file counter (the number of files is unknown)."""
    segment_index: int
    segment_total: int

    @property
    def post_key(self) -> tuple[str, int]:
        """Identity of the post: header (or base file name when empty) and number of files."""
        name = self.header or base_file_name(self.file_name).lower()
        return name, self.file_total or 0


def base_file_name(file_name: str) -> str:
    """File name without the part / volume / archive extensions (`a.part01.rar` -> `a`)."""
    stripped = _EXTENSION_SUFFIXES.sub("", file_name.strip())
    return stripped or file_name.strip()


def _counter(match: re.Match[str] | None) -> tuple[int, int] | None:
    if match is None:
        return None
    index, total = int(match.group(1)), int(match.group(2))
    if index < 1 or total < 1 or index > total or total > MAX_COUNTER:
        return None
    return index, total


def _find_file_counter(text: str) -> tuple[int, int, int, int] | None:
    """First valid file counter of `text`: (start, end, index, total), by pattern priority."""
    for pattern in (*_FILE_COUNTERS, _FILE_PAREN, _FILE_BARE):
        for match in pattern.finditer(text):
            if counter := _counter(match):
                return match.start(), match.end(), counter[0], counter[1]
    return None


def parse_subject(subject: str) -> ParsedSubject:
    """Parse a subject; never fails (see the module documentation)."""
    text = subject.strip()
    segment_matches = list(_SEGMENT.finditer(text))
    segment_match = segment_matches[-1] if segment_matches else None
    segment = _counter(segment_match)
    body = text[: segment_match.start()] if segment and segment_match else text

    quotes = list(_QUOTED.finditer(body))
    quote = quotes[-1] if quotes else None
    before = body[: quote.start()] if quote else body
    after = body[quote.end() :] if quote else ""

    header_text = before
    found = _find_file_counter(before)
    if found:  # the usual place: before the file name
        header_text = before[: found[0]] + " " + before[found[1] :]
    elif after:
        found = _find_file_counter(after)
    return ParsedSubject(
        header=_clean_header(header_text),
        file_name=quote.group(1).strip() if quote else text,
        file_index=found[2] if found else 1,
        file_total=found[3] if found else None,
        segment_index=segment[0] if segment else 1,
        segment_total=segment[1] if segment else 1,
    )


def _clean_header(text: str) -> str:
    without_keyword = _YENC.sub(" ", text)
    collapsed = _SPACES.sub(" ", without_keyword).strip(_TRAILING_PUNCTUATION)
    return collapsed.lower()
