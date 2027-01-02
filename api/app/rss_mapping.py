"""Field mapping of a feed: which RSS element or attribute feeds which item field (ADR 0015).

A mapping is `{field: [source, ...]}` with the 13 keys of `FIELDS`. A source is one string:
`[prefix:]name`, `[prefix:]name@attr` or `[prefix:]name[attr=value]@attr` (the filter and the
attribute are optional), matched against the direct children of `<item>`.
"""

import re
from dataclasses import dataclass
from typing import Any

from app.validation import has_control_chars

FIELDS: tuple[str, ...] = (
    "subject",
    "release",
    "groups",
    "password",
    "pub_date",
    "title",
    "guid",
    "link",
    "category",
    "language",
    "subtitles",
    "size",
    "poster",
)
REQUIRED_FIELDS: frozenset[str] = frozenset({"subject", "release", "groups", "pub_date"})
"""Fields that must have at least one source (an item may still lack the value). The password is
optional, as in a manual search: a release may have none. So is the poster."""

MAX_SOURCES = 5
MAX_SOURCE_LENGTH = 200

ERROR_REQUIRED = "mapping_required"
ERROR_INVALID_SOURCE = "mapping_invalid_source"
ERROR_TOO_MANY = "mapping_too_many_sources"

_IDENT = r"[A-Za-z_][\w.-]*"
_SOURCE_RE = re.compile(
    rf"(?:({_IDENT}):)?({_IDENT})(?:\[({_IDENT})=([^\]]{{1,100}})\])?(?:@({_IDENT}))?"
)

Mapping = dict[str, list[str]]

_DEFAULTS: dict[str, tuple[str, ...]] = {
    "subject": ("filename",),
    "release": ("release", "title"),
    "groups": ("group",),
    "password": ("password",),
    "pub_date": ("pubDate",),
    "title": ("title",),
    "guid": ("guid",),
    "link": ("link",),
    "category": ("category",),
    "language": ("language",),
    "subtitles": ("subtitles",),
    "size": ("size", "enclosure@length"),
    "poster": ("author", "dc:creator"),
}


@dataclass(frozen=True)
class Source:
    """A parsed source expression."""

    prefix: str | None
    name: str
    filter_attr: str | None
    filter_value: str | None
    attr: str | None
    text: str = ""
    """The expression as written in the mapping."""


def parse_source(text: str) -> Source | None:
    """The parsed source, or None when the text does not follow the grammar."""
    if len(text) > MAX_SOURCE_LENGTH:
        return None
    match = _SOURCE_RE.fullmatch(text)
    if match is None:
        return None
    prefix, name, filter_attr, filter_value, attr = match.groups()
    if filter_value is not None and has_control_chars(filter_value):
        return None
    return Source(prefix, name, filter_attr, filter_value, attr, text)


def default_mapping() -> Mapping:
    """A fresh copy of the default mapping (the behaviour of ADR 0012)."""
    return {name: list(sources) for name, sources in _DEFAULTS.items()}


def read_mapping(raw: object) -> Mapping:
    """Effective mapping from a stored value: anything unusable falls back to the defaults."""
    mapping = default_mapping()
    if not isinstance(raw, dict):
        return mapping
    for name in FIELDS:
        sources = raw.get(name)
        if isinstance(sources, list) and all(isinstance(s, str) for s in sources):
            mapping[name] = list(sources)
    return mapping


def _error(code: str, loc: tuple[str | int, ...], message: str) -> dict[str, Any]:
    return {"type": code, "loc": ("body", "mapping", *loc), "msg": message}


def mapping_errors(mapping: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Validation errors of a full mapping, located like pydantic ones (never echo a source)."""
    errors: list[dict[str, Any]] = []
    for key in mapping:
        if key not in FIELDS:
            errors.append(_error("extra_forbidden", ("<unknown field>",), "Unknown mapping field"))
    for name in FIELDS:
        sources = mapping.get(name)
        if sources is None:
            errors.append(_error("missing", (name,), "Every mapping field must be given"))
            continue
        if not sources and name in REQUIRED_FIELDS:
            errors.append(_error(ERROR_REQUIRED, (name,), "This field needs at least one source"))
        if len(sources) > MAX_SOURCES:
            errors.append(
                _error(ERROR_TOO_MANY, (name,), f"At most {MAX_SOURCES} sources are allowed")
            )
        for index, source in enumerate(sources):
            if parse_source(source) is None:
                errors.append(_error(ERROR_INVALID_SOURCE, (name, index), "Invalid source"))
    return errors
