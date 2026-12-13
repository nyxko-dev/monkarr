"""The placeholder NZB answered by the trigger link, and its download file name.

Sonarr, Radarr and Prowlarr only check that the file is an `<nzb>` with at least one
`<file>`. The real NZB is found by Monkarr afterwards and sent to NZBGet; this one only
acknowledges the grab. It must never be downloaded: see docs/operations.md (blackhole folder).
"""

import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from urllib.parse import quote

from app.newznab_xml import clean
from app.rss_items import RssItem
from app.timefmt import from_iso

NZB_NAMESPACE = "http://www.newzbin.com/DTD/2003/nzb"
PLACEHOLDER_POSTER = "monkarr@monkarr.invalid"
PLACEHOLDER_SUBJECT = "Monkarr placeholder – real NZB is sent to NZBGet by Monkarr"
MAX_FILENAME_CHARS = 150

_UNSAFE_FILENAME = re.compile(r'[\x00-\x1f\x7f/\\"]')


def safe_filename(release_name: str, item_id: int) -> str:
    """File name without path separators, quotes or control characters (never empty)."""
    name = _UNSAFE_FILENAME.sub("", release_name).strip().lstrip(".")[:MAX_FILENAME_CHARS].strip()
    return f"{name or f'monkarr-{item_id}'}.nzb"


def content_disposition(release_name: str, item_id: int) -> str:
    """`attachment` with a quoted ASCII `filename` and the UTF-8 `filename*` (RFC 5987)."""
    name = safe_filename(release_name, item_id)
    ascii_name = name.encode("ascii", "replace").decode("ascii").replace("?", "_")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"


def placeholder_nzb(item: RssItem, now: datetime) -> bytes:
    """A valid NZB with ONE file carrying the item's groups and one tiny segment."""
    posted = from_iso(item.pub_date) if item.pub_date else now
    root = ET.Element("nzb", {"xmlns": NZB_NAMESPACE})
    head = ET.SubElement(root, "head")
    ET.SubElement(head, "meta", {"type": "title"}).text = clean(item.release_name)
    node = ET.SubElement(
        root,
        "file",
        {
            "poster": PLACEHOLDER_POSTER,
            "date": str(int(posted.astimezone(UTC).timestamp())),
            "subject": PLACEHOLDER_SUBJECT,
        },
    )
    groups = ET.SubElement(node, "groups")
    for group in item.groups or ["alt.binaries.misc"]:
        ET.SubElement(groups, "group").text = clean(group)
    segments = ET.SubElement(node, "segments")
    ET.SubElement(
        segments, "segment", {"bytes": "1", "number": "1"}
    ).text = f"monkarr-{item.id}@monkarr.invalid"
    data: bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return data
