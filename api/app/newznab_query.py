"""Parameters and filters of a Newznab search (`q`, `cat`, `season`, `ep`, `limit`, `offset`)."""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass

from app.newznab_xml import DEFAULT_LIMIT, MAX_LIMIT
from app.rss_items import RssItem

_SEPARATORS = re.compile(r"[\s._\-]+")
MAX_QUERY_LENGTH = 300


class NewznabParamError(Exception):
    """An unusable parameter (answered with Newznab error 201)."""


def normalize(text: str) -> str:
    """Lower case, accents removed, `. _ -` and spaces all equivalent (one space)."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return _SEPARATORS.sub(" ", stripped.casefold()).strip()


@dataclass(frozen=True)
class SearchParams:
    words: tuple[str, ...]
    categories: tuple[int, ...] | None
    limit: int
    offset: int
    season: int | None
    episode: int | None


def _int(value: str, name: str) -> int:
    if not value.isascii() or not value.isdigit() or len(value) > 9:
        raise NewznabParamError(name)
    return int(value)


def _lenient_int(value: str | None) -> int | None:
    """`season`/`ep` as a number; anything else (e.g. a daily show's `03/15`) is ignored."""
    if value and value.isascii() and value.isdigit() and len(value) <= 4:
        return int(value)
    return None


def parse_params(query: Mapping[str, str]) -> SearchParams:
    """Validate the search parameters; raises NewznabParamError (error 201) for a bad one."""
    text = query.get("q", "")
    if len(text) > MAX_QUERY_LENGTH:
        raise NewznabParamError("q")
    categories: tuple[int, ...] | None = None
    raw_cat = query.get("cat", "").strip()
    if raw_cat:
        categories = tuple(_int(part.strip(), "cat") for part in raw_cat.split(","))
    limit = min(_int(query["limit"], "limit"), MAX_LIMIT) if "limit" in query else DEFAULT_LIMIT
    offset = _int(query["offset"], "offset") if "offset" in query else 0
    return SearchParams(
        words=tuple(normalize(text).split()),
        categories=categories,
        limit=limit,
        offset=offset,
        season=_lenient_int(query.get("season")),
        episode=_lenient_int(query.get("ep")),
    )


def _episode_pattern(season: int | None, episode: int | None) -> re.Pattern[str] | None:
    if season is not None and episode is not None:
        pattern = rf"(?<![a-z0-9])s0*{season}[ ._-]?e0*{episode}(?![0-9])"
    elif season is not None:
        pattern = rf"(?<![a-z0-9])s0*{season}(?![0-9])"
    elif episode is not None:
        pattern = rf"(?<![a-z])e0*{episode}(?![0-9])"
    else:
        return None
    return re.compile(pattern)


@dataclass(frozen=True)
class ItemFilter:
    words: tuple[str, ...]
    episode: re.Pattern[str] | None

    def accepts(self, item: RssItem) -> bool:
        if self.words:
            haystack = normalize(f"{item.release_name} {item.title}")
            if not all(word in haystack for word in self.words):
                return False
        if self.episode is not None:
            return self.episode.search(item.release_name.casefold()) is not None
        return True


def make_filter(params: SearchParams, *, tv: bool) -> ItemFilter:
    """`season` and `ep` only apply to a tv search (the other modes ignore them)."""
    pattern = _episode_pattern(params.season, params.episode) if tv else None
    return ItemFilter(params.words, pattern)
