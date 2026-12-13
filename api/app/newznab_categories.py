"""Newznab categories: the standard ones Monkarr advertises and the feeds' own categories.

A feed has ONE Newznab category (its media type default or a custom one), which every item of
the feed carries. Sonarr and Radarr ask for sub-categories (5030, 5040, 2040...) while a feed
holds the parent (5000, 2000): the items of a feed are not classified more finely than that.
`expand_categories` therefore makes a request for a sub-category also reach the feeds of its
parent category, and a request for a parent reach its sub-category feeds.
"""

from collections.abc import Iterable, Sequence

STANDARD_CATEGORIES: tuple[tuple[int, str, tuple[tuple[int, str], ...]], ...] = (
    (1000, "Console", ()),
    (
        2000,
        "Movies",
        (
            (2030, "Movies/SD"),
            (2040, "Movies/HD"),
            (2045, "Movies/UHD"),
            (2050, "Movies/BluRay"),
            (2060, "Movies/3D"),
        ),
    ),
    (3000, "Audio", ()),
    (4000, "PC", ()),
    (
        5000,
        "TV",
        (
            (5030, "TV/SD"),
            (5040, "TV/HD"),
            (5045, "TV/UHD"),
            (5050, "TV/Other"),
        ),
    ),
    (6000, "XXX", ()),
    (7000, "Books", ()),
    (8000, "Other", ()),
)
"""The parent categories of the Prowlarr standard (ADR 0012); only Movies and TV list their
sub-categories, the ones Sonarr and Radarr ask for."""

_PARENT_OF: dict[int, int] = {
    sub: parent for parent, _, subs in STANDARD_CATEGORIES for sub, _ in subs
}
_CHILDREN_OF: dict[int, tuple[int, ...]] = {
    parent: tuple(sub for sub, _ in subs) for parent, _, subs in STANDARD_CATEGORIES
}
STANDARD_NAMES: dict[int, str] = {
    **{parent: name for parent, name, _ in STANDARD_CATEGORIES},
    **{sub: name for _, _, subs in STANDARD_CATEGORIES for sub, name in subs},
}


def expand_categories(requested: Iterable[int]) -> set[int]:
    """Feed categories a request for `requested` can match (see the module docstring)."""
    expanded: set[int] = set()
    for category in requested:
        expanded.add(category)
        expanded.update(_CHILDREN_OF.get(category, ()))
        parent = _PARENT_OF.get(category)
        if parent is not None:
            expanded.add(parent)
    return expanded


def custom_categories(feeds: Sequence[tuple[int, str]]) -> dict[int, str]:
    """Categories of the enabled feeds that are not standard: `{id: first feed name}`."""
    custom: dict[int, str] = {}
    for category, name in feeds:
        if category not in STANDARD_NAMES:
            custom.setdefault(category, name)
    return custom
