"""XML of the Newznab API: caps, errors and RSS results, built with ElementTree.

Everything that comes from a feed goes through ElementTree (escaping) after `clean`, which
drops the characters XML 1.0 cannot carry (a control character would make the document
unparseable for Prowlarr). The reference password is never an input of this module.
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from datetime import datetime
from email.utils import format_datetime
from urllib.parse import quote

from app.newznab_categories import STANDARD_CATEGORIES
from app.rss_items import RssItem
from app.timefmt import from_iso

NEWZNAB_NS = "http://www.newznab.com/DTD/2010/feeds/attributes/"
MAX_LIMIT = 100
DEFAULT_LIMIT = 100
SERVER_TITLE = "Monkarr"
ERROR_HEADERS = {"Cache-Control": "no-store"}

_INVALID_XML_CHARS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿\ud800-\udfff]")

ET.register_namespace("newznab", NEWZNAB_NS)


def clean(text: str) -> str:
    """Text safe to put in an XML 1.0 document (invalid characters removed)."""
    return _INVALID_XML_CHARS.sub("", text)


def _serialize(root: ET.Element) -> bytes:
    data: bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return data


def error_xml(code: int, description: str) -> bytes:
    """`<error code description/>` (answered with HTTP 200, as Newznab does)."""
    return _serialize(ET.Element("error", {"code": str(code), "description": description}))


def caps_xml(custom: Mapping[int, str]) -> bytes:
    """Capabilities: search modes with their parameters, limits and the categories."""
    root = ET.Element("caps")
    ET.SubElement(root, "server", {"version": "1.0", "title": SERVER_TITLE})
    ET.SubElement(root, "limits", {"max": str(MAX_LIMIT), "default": str(DEFAULT_LIMIT)})
    searching = ET.SubElement(root, "searching")
    ET.SubElement(searching, "search", {"available": "yes", "supportedParams": "q"})
    ET.SubElement(searching, "tv-search", {"available": "yes", "supportedParams": "q,season,ep"})
    ET.SubElement(searching, "movie-search", {"available": "yes", "supportedParams": "q"})
    categories = ET.SubElement(root, "categories")
    for parent, name, subs in STANDARD_CATEGORIES:
        node = ET.SubElement(categories, "category", {"id": str(parent), "name": name})
        for sub, sub_name in subs:
            ET.SubElement(node, "subcat", {"id": str(sub), "name": sub_name})
    for category, feed_name in sorted(custom.items()):
        ET.SubElement(categories, "category", {"id": str(category), "name": clean(feed_name)})
    return _serialize(root)


def _rfc822(item: RssItem) -> str:
    """Publication date, else the first time Monkarr saw the item."""
    moment: datetime = from_iso(item.pub_date or item.created_at)
    return format_datetime(moment, usegmt=True)


def enclosure_url(base_url: str, item_id: int, api_key: str) -> str:
    return f"{base_url.rstrip('/')}/newznab/trigger/{item_id}?apikey={quote(api_key, safe='')}"


def _attr(parent: ET.Element, name: str, value: str) -> None:
    ET.SubElement(parent, f"{{{NEWZNAB_NS}}}attr", {"name": name, "value": clean(value)})


def results_xml(
    entries: Sequence[tuple[RssItem, int]],
    *,
    names: Mapping[int, str],
    offset: int,
    total: int,
    base_url: str,
    api_key: str,
) -> bytes:
    """RSS 2.0 result page: one `<item>` per release, the enclosure being the trigger link.

    The size is advertised (`newznab:attr size` and the enclosure length) only when the feed gave
    one (R14.24); otherwise there is no size attribute and the enclosure length is 0 (required by
    RSS; Sonarr/Radarr read it as unknown). `guid` is `monkarr-<item id>` (stable, not a
    permalink).
    """
    root = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(root, "channel")
    ET.SubElement(channel, "title").text = SERVER_TITLE
    ET.SubElement(channel, "description").text = "Monkarr Newznab indexer"
    ET.SubElement(channel, "link").text = base_url.rstrip("/")
    ET.SubElement(
        channel, f"{{{NEWZNAB_NS}}}response", {"offset": str(offset), "total": str(total)}
    )
    for item, category in entries:
        node = ET.SubElement(channel, "item")
        ET.SubElement(node, "title").text = clean(item.release_name)
        ET.SubElement(node, "guid", {"isPermaLink": "false"}).text = f"monkarr-{item.id}"
        if item.link:
            ET.SubElement(node, "link").text = clean(item.link)
        ET.SubElement(node, "pubDate").text = _rfc822(item)
        ET.SubElement(node, "category").text = clean(names.get(category, str(category)))
        ET.SubElement(
            node,
            "enclosure",
            {
                "url": enclosure_url(base_url, item.id, api_key),
                "length": str(item.size) if item.size else "0",
                "type": "application/x-nzb",
            },
        )
        _attr(node, "category", str(category))
        if item.size:
            _attr(node, "size", str(item.size))
        for group in item.groups:
            _attr(node, "group", group)
    return _serialize(root)
