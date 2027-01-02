"""Safe parsing of RSS 2.0 feeds carrying Usenet items (ADR 0012, section 8).

The fields are read through the per-feed mapping of `app.rss_mapping` (ADR 0015).

Forum feeds are often not well-formed (raw `&` in URLs, a `;` after a closing tag), so the
text goes through a small pre-pass before the stdlib parser: bare `&` escaped, `;` right after
a closing tag dropped, any DOCTYPE/ENTITY refused (no DTD, no entity, nothing to resolve:
no XXE, no entity expansion), size capped first. One bad item never fails the feed.
"""

import copy
import hashlib
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, cast

from app.exclusions import ExclusionSet
from app.groups import extract_groups
from app.parse_settings import ExclusionSettings
from app.redaction import strip_control
from app.rss_mapping import FIELDS, Mapping, Source, default_mapping, parse_source
from app.sizes import parse_size
from app.timefmt import to_iso

MAX_FEED_BYTES = 5 * 1024 * 1024
MAX_ITEMS = 1000
MAX_RAW_XML_CHARS = 16 * 1024
MAX_TEXT_LENGTH = 500
MAX_PASSWORD_LENGTH = 300
MAX_POSTER_LENGTH = 300  # like the text fields of a search request (R1.3)
MAX_GROUPS_TEXT = 2000
MAX_AVAILABLE_SOURCES = 100
AVAILABLE_SOURCES_ITEMS = 20
PARSE_CHUNK_CHARS = 64 * 1024
_LABEL_ATTRIBUTES = ("name", "key", "type")
"""Attributes whose value tells apart several elements of the same name (`newznab:attr`)."""
_ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_XML_DECL_RE = re.compile(r"^\s*<\?xml[^>]*\?>", re.IGNORECASE)
_ENCODING_RE = re.compile(rb"""^\s*<\?xml[^>]*encoding\s*=\s*["']([A-Za-z0-9._-]+)["']""")
_FORBIDDEN_RE = re.compile(r"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_CDATA_SPLIT_RE = re.compile(r"(<!\[CDATA\[.*?\]\]>)", re.DOTALL)
_BARE_AMP_RE = re.compile(r"&(?!(?:amp|lt|gt|quot|apos|#[0-9]+|#x[0-9a-fA-F]+);)")
_SEMICOLON_AFTER_CLOSE_RE = re.compile(r"(</[^<>]+>);+")

ParseErrorCode = str
"""`too_large`, `forbidden_xml`, `invalid_xml` or `not_rss`."""


class FeedParseError(Exception):
    """The document cannot be used as a feed; `code` is stable, the message is fixed text."""

    def __init__(self, code: ParseErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ParseWarning:
    """Something odd about one item (never carries a value from the feed)."""

    code: str  # invalid_date, invalid_group, item_skipped, too_many_items
    item_index: int | None
    message: str


@dataclass(frozen=True)
class ParsedItem:
    guid: str | None
    dedup_key: str
    title: str
    release_name: str
    filename: str | None
    groups: tuple[str, ...]
    password: str | None = field(repr=False)
    language: str | None
    subtitles: str | None
    category_label: str | None
    pub_date: str | None
    link: str | None
    raw_xml: str = field(repr=False)
    matched: dict[str, str | None] = field(default_factory=dict)
    """Per mapping field, the source expression that produced the value (None when none did)."""
    size: int | None = None
    """File size in bytes (R14.24); None when no source gives a usable size."""
    poster: str | None = None
    """Author of the post, read verbatim (never cleaned by the exclusions): it only breaks ties
    between candidate posts of the search (R1.7)."""


@dataclass(frozen=True)
class ParsedFeed:
    items: list[ParsedItem]
    warnings: list[ParseWarning]
    available_sources: list[str] = field(default_factory=list)
    """Candidate mapping sources seen in the first items (for the test of a feed)."""


def _decode(data: bytes) -> str:
    """Text of the document: BOM, then the declared encoding, else UTF-8 (strict)."""
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    encoding = "utf-8"
    if match := _ENCODING_RE.match(data[:200]):
        encoding = match.group(1).decode("ascii")
    try:
        return data.decode(encoding)
    except UnicodeDecodeError, LookupError:
        raise FeedParseError("invalid_xml", "The document is not valid text") from None


def prepare_xml(text: str) -> str:
    """The pre-pass: refuse DOCTYPE/ENTITY, escape bare `&`, drop `;` after closing tags."""
    if _FORBIDDEN_RE.search(text):
        raise FeedParseError("forbidden_xml", "The document declares a DOCTYPE or an entity")
    text = _XML_DECL_RE.sub("", text, count=1)  # the text is already decoded
    parts = _CDATA_SPLIT_RE.split(text)
    for index in range(0, len(parts), 2):  # odd parts are CDATA sections: left untouched
        parts[index] = _SEMICOLON_AFTER_CLOSE_RE.sub(r"\1", _BARE_AMP_RE.sub("&amp;", parts[index]))
    return "".join(parts)


def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _clean(value: str | None, limit: int = MAX_TEXT_LENGTH) -> str | None:
    if value is None:
        return None
    cleaned = strip_control(value).strip()
    return cleaned[:limit] or None


def _pub_date(raw: str | None) -> tuple[str | None, bool]:
    """(UTC ISO date or None, True when a value was given but is invalid).

    RFC 822 (RSS) and ISO 8601 are accepted; a date without a zone is read as UTC.
    """
    value = _clean(raw)
    if value is None:
        return None, False
    try:
        if _ISO_DATE_RE.match(value):
            moment = datetime.fromisoformat(value)
        else:
            moment = parsedate_to_datetime(value)
    except TypeError, ValueError, IndexError:
        return None, True
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return to_iso(moment), False


Namespaces = dict[str, str]
"""Prefix -> namespace URI, from the `xmlns:` declarations of the document (first one wins)."""
Sources = dict[str, list[Source]]


def _compile(mapping: Mapping) -> Sources:
    compiled: Sources = {}
    for name in FIELDS:
        parsed = (parse_source(text) for text in mapping[name])
        compiled[name] = [source for source in parsed if source is not None]
    return compiled


def _matching(item: ET.Element, source: Source, namespaces: Namespaces) -> list[ET.Element]:
    """Direct children of `item` the source designates (element name compared ignoring case)."""
    uri: str | None = None
    if source.prefix is not None:
        uri = namespaces.get(source.prefix)
        if uri is None:
            return []  # unknown prefix: matches nothing
    wanted = source.name.lower()
    found: list[ET.Element] = []
    for child in item:
        tag = child.tag
        if not isinstance(tag, str):
            continue
        child_uri, _, local = tag[1:].partition("}") if tag.startswith("{") else (None, "", tag)
        if child_uri != uri or local.lower() != wanted:
            continue
        if source.filter_attr is not None and child.get(source.filter_attr) != source.filter_value:
            continue
        found.append(child)
    return found


def _raw_values(item: ET.Element, source: Source, namespaces: Namespaces) -> list[str]:
    values: list[str] = []
    for element in _matching(item, source, namespaces):
        if source.attr is None:
            values.append("".join(element.itertext()))
        elif (value := element.get(source.attr)) is not None:
            values.append(value)
    return values


def _first_value(
    item: ET.Element, sources: list[Source], namespaces: Namespaces, limit: int = MAX_TEXT_LENGTH
) -> tuple[str | None, str | None]:
    """(value, source text) of the first source (in order) that gives a non-empty text."""
    for source in sources:
        for raw in _raw_values(item, source, namespaces):
            if (value := _clean(raw, limit)) is not None:
                return value, source.text
    return None, None


def _size_value(
    item: ET.Element, sources: list[Source], namespaces: Namespaces
) -> tuple[int | None, str | None]:
    """(bytes, source text) of the first source whose value reads as a size (R14.24).

    Unlike the text fields, a value that is not a size (or a size of 0, like an enclosure
    `length="0"`) does not stop the search: the next source is tried.
    """
    for source in sources:
        for raw in _raw_values(item, source, namespaces):
            if (size := parse_size(raw)) is not None:
                return size, source.text
    return None, None


def _group_values(
    item: ET.Element, sources: list[Source], namespaces: Namespaces
) -> tuple[str, str | None]:
    """All the values of the first source that has any (as one text to split), and that source."""
    for source in sources:
        values = [v for v in _raw_values(item, source, namespaces) if v.strip()]
        if values:
            return " ".join(values)[:MAX_GROUPS_TEXT], source.text
    return "", None


def _raw_xml(item: ET.Element, password_sources: list[Source], namespaces: Namespaces) -> str:
    """Item as text for diagnostics, WITHOUT its password (never stored in clear), capped.

    The password is removed wherever the mapping reads it (element, or attribute of the
    matched element); an element simply named `password` is dropped too, as a safety net.
    """
    copied = copy.deepcopy(item)
    for child in list(copied):
        if _local(child.tag) == "password":
            copied.remove(child)
    for source in password_sources:
        for element in _matching(copied, source, namespaces):
            if source.attr is None:
                copied.remove(element)
            else:
                element.attrib.pop(source.attr, None)
    return ET.tostring(copied, encoding="unicode")[:MAX_RAW_XML_CHARS]


def _dedup_key(guid: str | None, link: str | None, title: str, filename: str | None) -> str:
    if guid:
        return guid
    material = "\x1f".join((link or "", title, filename or ""))
    return "h:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


def _parse_item(
    element: ET.Element,
    index: int,
    sources: Sources,
    namespaces: Namespaces,
    warnings: list[ParseWarning],
    excluder: ExclusionSet,
) -> ParsedItem | None:
    matched: dict[str, str | None] = {}

    def value(name: str, limit: int = MAX_TEXT_LENGTH) -> str | None:
        found, source = _first_value(element, sources[name], namespaces, limit)
        matched[name] = source
        return found

    release_name = value("release")
    if release_name is None:
        warnings.append(ParseWarning("item_skipped", index, "Item skipped: no title or release"))
        return None
    guid = value("guid", 1000)
    link = value("link", 1000)
    filename = value("subject")
    group_text, matched["groups"] = _group_values(element, sources["groups"], namespaces)
    groups, rejected = extract_groups(group_text)
    if rejected:
        warnings.append(ParseWarning("invalid_group", index, "Some groups were not valid"))
    pub_date, bad_date = _pub_date(value("pub_date"))
    if bad_date:
        warnings.append(ParseWarning("invalid_date", index, "The publication date is invalid"))
    title = value("title") or release_name
    size, matched["size"] = _size_value(element, sources["size"], namespaces)
    # The identity of an item is read from the raw values: changing the exclusions must not
    # make the same entry of the feed look like a new item.
    dedup_key = _dedup_key(guid, link, title, filename)
    if excluder:  # after the mapping (ADR 0016); password, date, guid and link are never touched
        cleaned_release = excluder.clean(release_name)
        if cleaned_release is None:
            warnings.append(
                ParseWarning("item_skipped", index, "Item skipped: no title or release")
            )
            return None
        release_name = cleaned_release
        title = excluder.clean(title) or release_name
        filename = excluder.clean_optional(filename)
        groups = excluder.clean_groups(groups)
    return ParsedItem(
        guid=guid,
        dedup_key=dedup_key,
        title=title,
        release_name=release_name,
        filename=filename,
        groups=tuple(groups),
        password=value("password", MAX_PASSWORD_LENGTH),
        language=excluder.clean_optional(value("language", 100)),
        subtitles=excluder.clean_optional(value("subtitles", 200)),
        category_label=excluder.clean_optional(value("category", 200)),
        pub_date=pub_date,
        link=link,
        raw_xml=_raw_xml(element, sources["password"], namespaces),
        matched=matched,
        size=size,
        poster=value("poster", MAX_POSTER_LENGTH),
    )


def _build_tree(text: str) -> tuple[ET.Element, Namespaces]:
    """Parse incrementally to learn the namespace declarations; returns (root, prefixes)."""
    parser: ET.XMLPullParser[Any] = ET.XMLPullParser(events=("start-ns", "end"))
    try:
        for start in range(0, len(text), PARSE_CHUNK_CHARS):
            parser.feed(text[start : start + PARSE_CHUNK_CHARS])
        parser.close()
    except ET.ParseError:
        raise FeedParseError("invalid_xml", "The document is not valid XML") from None
    namespaces: Namespaces = {}
    root: ET.Element | None = None
    for event, payload in cast(Iterable[tuple[str, Any]], parser.read_events()):
        if event == "start-ns":
            prefix, uri = payload
            namespaces.setdefault(prefix, uri)
        else:
            root = payload
    if root is None:
        raise FeedParseError("invalid_xml", "The document is not valid XML")
    return root, namespaces


def _qualified(tag: str, prefixes: dict[str, str]) -> str | None:
    """`prefix:name` (or `name`) of an element tag; None when it cannot be written as a source."""
    if not tag.startswith("{"):
        return tag
    uri, _, local = tag[1:].partition("}")
    prefix = prefixes.get(uri)
    return f"{prefix}:{local}" if prefix else None


def available_sources(items: Iterable[ET.Element], namespaces: Namespaces) -> list[str]:
    """Distinct sources (valid per the grammar) offered by the given items, sorted, capped."""
    prefixes: dict[str, str] = {}
    for prefix, uri in namespaces.items():
        if prefix:
            prefixes.setdefault(uri, prefix)
    found: set[str] = set()
    for item in items:
        for child in item:
            if not isinstance(child.tag, str) or (name := _qualified(child.tag, prefixes)) is None:
                continue
            found.add(name)
            attributes = {k: v for k, v in child.attrib.items() if not k.startswith("{")}
            found.update(f"{name}@{attr}" for attr in attributes)
            has_text = bool("".join(child.itertext()).strip())
            for label in _LABEL_ATTRIBUTES:
                if label not in attributes:
                    continue
                filtered = f"{name}[{label}={attributes[label]}]"
                found.update(f"{filtered}@{attr}" for attr in attributes if attr != label)
                if has_text:
                    found.add(filtered)
    valid = sorted(source for source in found if parse_source(source) is not None)
    return valid[:MAX_AVAILABLE_SOURCES]


def parse_feed(
    data: bytes,
    mapping: Mapping | None = None,
    *,
    max_bytes: int = MAX_FEED_BYTES,
    max_items: int = MAX_ITEMS,
    exclusions: ExclusionSettings | None = None,
) -> ParsedFeed:
    """Parse an RSS 2.0 document into items with the given field mapping (default: ADR 0012).

    The exclusions (ADR 0016) are removed from the mapped subject, release, title, groups,
    category, language and subtitles.

    Raises `FeedParseError` for an unusable document.
    """
    if len(data) > max_bytes:
        raise FeedParseError("too_large", "The feed is too large")
    sources = _compile(mapping if mapping is not None else default_mapping())
    excluder = ExclusionSet(exclusions)
    root, namespaces = _build_tree(prepare_xml(_decode(data)))
    if _local(root.tag) != "rss":
        raise FeedParseError("not_rss", "The document is not an RSS 2.0 feed")
    channel = next((c for c in root if _local(c.tag) == "channel"), None)
    if channel is None:
        raise FeedParseError("not_rss", "The RSS document has no channel")
    warnings: list[ParseWarning] = []
    items: list[ParsedItem] = []
    seen: set[str] = set()
    elements = [e for e in channel if _local(e.tag) == "item"]
    if len(elements) > max_items:
        warnings.append(ParseWarning("too_many_items", None, "Only the first items were read"))
        elements = elements[:max_items]
    for index, element in enumerate(elements):
        item = _parse_item(element, index, sources, namespaces, warnings, excluder)
        if item is not None and item.dedup_key not in seen:
            seen.add(item.dedup_key)
            items.append(item)
    return ParsedFeed(
        items, warnings, available_sources(elements[:AVAILABLE_SOURCES_ITEMS], namespaces)
    )
