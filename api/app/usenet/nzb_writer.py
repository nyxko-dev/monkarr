"""NZB document of a found post (R24.12).

The NZB has the shape `nzb_summary` expects: the canonical DOCTYPE
header, the `<head>` metas `title` (the release) and `password` (only when the release has
one), and one `<file>` per post file, in file order. Per file: the poster (From), the date
(the newest of its segments), the subject of its first segment, the searched group and its
segments sorted by number with their size in bytes and Message-ID.

Every text is XML-escaped and stripped of the characters XML 1.0 forbids: the headers come
from the Usenet and are untrusted.
"""

import re
from xml.sax.saxutils import escape

from app.nzb_summary import CANONICAL_DOCTYPE, NZB_NAMESPACE
from app.usenet.post_assembly import Post

_INVALID_XML = re.compile("[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_UNSAFE_NAME = re.compile(r"[^\w.\-()\[\] ]+")
MAX_FILE_NAME = 120


def _text(value: str) -> str:
    return escape(_INVALID_XML.sub("", value), {'"': "&quot;"})


def nzb_file_name(title: str) -> str:
    """`<title>.nzb` with only safe characters (the name the file would have on disk)."""
    cleaned = _UNSAFE_NAME.sub("_", title).strip(" .")[:MAX_FILE_NAME].strip(" .")
    return f"{cleaned or 'release'}.nzb"


def build_nzb(post: Post, *, group: str, title: str, password: str | None) -> bytes:
    """Serialize the post. Every segment must carry its overview (the engine resolves them)."""
    lines = [
        '<?xml version="1.0" encoding="utf-8" ?>',
        CANONICAL_DOCTYPE.decode("ascii"),
        f'<nzb xmlns="{NZB_NAMESPACE}">',
        "  <head>",
        f'    <meta type="title">{_text(title)}</meta>',
    ]
    if password:
        lines.append(f'    <meta type="password">{_text(password)}</meta>')
    lines.append("  </head>")
    for file in post.ordered_files():
        numbered = sorted(
            (number, hit) for number, hit in file.segments.items() if hit.overview is not None
        )
        if not numbered:
            continue
        first = numbered[0][1]
        assert first.overview is not None  # noqa: S101 - filtered above
        newest = max(hit.overview.date for _, hit in numbered if hit.overview is not None)
        lines.append(
            f'  <file poster="{_text(first.overview.poster)}" date="{max(newest, 0)}" '
            f'subject="{_text(first.subject)}">'
        )
        lines.append(f"    <groups><group>{_text(group)}</group></groups>")
        lines.append("    <segments>")
        for number, hit in numbered:
            assert hit.overview is not None  # noqa: S101
            lines.append(
                f'      <segment bytes="{hit.overview.size}" number="{number}">'
                f"{_text(hit.overview.message_id)}</segment>"
            )
        lines += ["    </segments>", "  </file>"]
    lines.append("</nzb>")
    return ("\n".join(lines) + "\n").encode("utf-8")
