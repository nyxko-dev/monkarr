"""Fictional feed documents for the RSS tests (never real data, `.invalid` hosts only)."""

from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "rss_fictional.xml"
FICTIONAL_PASSWORD = "pw-fictif"


def sample_feed() -> bytes:
    return FIXTURE.read_bytes()


def feed_with(*items: str, channel_extra: str = "") -> bytes:
    body = "".join(items)
    return (
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        f"<title>Fictif</title>{channel_extra}{body}</channel></rss>"
    ).encode()


def item(
    title: str | None = "Titre Fictif",
    *,
    guid: str | None = "g-1",
    filename: str | None = "SUJETFICTIF",
    release: str | None = "Titre.Fictif.2026.1080p",
    groups: tuple[str, ...] = ("alt.binaries.fictif",),
    password: str | None = None,
    pub_date: str | None = "Sat, 10 Jan 2026 12:30:00 +0000",
    link: str | None = "https://forum.example.invalid/p/1",
    author: str | None = None,
) -> str:
    parts = []
    for tag, value in (
        ("title", title),
        ("guid", guid),
        ("filename", filename),
        ("release", release),
        ("password", password),
        ("pubDate", pub_date),
        ("link", link),
        ("author", author),
    ):
        if value is not None:
            parts.append(f"<{tag}>{value}</{tag}>")
    parts += [f"<group>{g}</group>" for g in groups]
    return "<item>" + "".join(parts) + "</item>"


NAMESPACED_FIXTURE = Path(__file__).parent / "fixtures" / "rss_namespaced.xml"
NEWZNAB_FIXTURE = Path(__file__).parent / "fixtures" / "rss_newznab_attr.xml"
NAMESPACED_PASSWORD = "pw-ns-fictif"
NEWZNAB_PASSWORD = "pw-nn-fictif"

NAMESPACED_MAPPING: dict[str, list[str]] = {
    "subject": ["nzb:subject"],
    "release": ["nzb:release", "title"],
    "groups": ["nzb:group"],
    "password": ["nzb:password"],
    "pub_date": ["dc:date"],
    "title": ["title"],
    "guid": ["guid"],
    "link": ["enclosure@url", "link"],
    "category": ["category"],
    "language": ["language"],
    "subtitles": ["subtitles"],
    "size": ["size"],
    "poster": ["dc:creator"],
}
NEWZNAB_MAPPING: dict[str, list[str]] = {
    "subject": ["newznab:attr[name=subject]@value"],
    "release": ["title"],
    "groups": ["newznab:attr[name=group]@value"],
    "password": ["newznab:attr[name=password]@value"],
    "pub_date": ["pubDate"],
    "title": ["title"],
    "guid": ["guid"],
    "link": ["enclosure@url"],
    "category": ["newznab:attr[name=category]@value"],
    "language": ["language"],
    "subtitles": ["subtitles"],
    "size": ["newznab:attr[name=size]@value"],
    "poster": ["author"],
}


def namespaced_feed() -> bytes:
    return NAMESPACED_FIXTURE.read_bytes()


def newznab_feed() -> bytes:
    return NEWZNAB_FIXTURE.read_bytes()


def mapping_with(**fields: list[str]) -> dict[str, list[str]]:
    """The default mapping with some fields replaced."""
    from app.rss_mapping import default_mapping

    return {**default_mapping(), **fields}
