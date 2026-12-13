"""RSS parsing: anomalies of forum feeds, safety limits, error codes."""

import pytest

from app.rss_parser import FeedParseError, ParsedFeed, parse_feed, prepare_xml
from tests.rss_support import FICTIONAL_PASSWORD, feed_with, item, sample_feed


def _parse(document: bytes) -> ParsedFeed:
    return parse_feed(document)


def test_the_sample_feed_yields_its_two_items() -> None:
    feed = _parse(sample_feed())
    assert [i.release_name for i in feed.items] == [
        "La.Fable.Lunaire.2026.FICTIF.1080p",
        "Les.Dunes.Autres.Contes.2025.FICTIF.720p",
    ]
    assert feed.warnings == []


def test_bare_ampersands_in_urls_are_escaped() -> None:
    first = _parse(sample_feed()).items[0]
    assert first.link == "https://forum.example.invalid/?page=newsgroups&post_id=100001"
    assert first.guid == "https://forum.example.invalid/?page=newsgroups&post_id=100001"


def test_existing_entities_are_not_doubled() -> None:
    second = _parse(sample_feed()).items[1]
    assert second.title == "Les Dunes & Autres Contes (2025)"
    assert second.link == "https://forum.example.invalid/?page=newsgroups&post_id=100002"


def test_numeric_entities_are_left_alone() -> None:
    assert "&amp;#233;" not in prepare_xml("<a>caf&#233; &#xE9; &amp; &lt;</a>")


def test_ampersands_inside_cdata_are_left_alone() -> None:
    feed = _parse(feed_with("<item><title><![CDATA[Tom & Jerry]]></title></item>"))
    assert feed.items[0].title == "Tom & Jerry"


def test_a_semicolon_after_a_closing_tag_is_dropped() -> None:
    assert prepare_xml("<a><b>x</b>;<c>y</c></a>") == "<a><b>x</b><c>y</c></a>"


def test_a_repeated_group_is_deduplicated() -> None:
    assert _parse(sample_feed()).items[0].groups == ("alt.binaries.fictif",)


def test_groups_are_normalized_with_the_groups_module() -> None:
    assert _parse(sample_feed()).items[1].groups == ("alt.binaries.fictif",)


def test_several_distinct_groups_are_kept_in_order() -> None:
    feed = _parse(feed_with(item(groups=("alt.binaries.b", "a.b.a", "alt.binaries.b"))))
    assert feed.items[0].groups == ("alt.binaries.b", "alt.binaries.a")


def test_an_invalid_group_is_dropped_with_a_warning() -> None:
    feed = _parse(feed_with(item(groups=("alt.binaries.ok", "pas un groupe"))))
    assert feed.items[0].groups == ("alt.binaries.ok",)
    assert [w.code for w in feed.warnings] == ["invalid_group"]


def test_all_the_fields_of_the_sample_are_read() -> None:
    first = _parse(sample_feed()).items[0]
    assert (first.title, first.filename) == ("La Fable Lunaire (2026)", "FICTIFSUBJ01")
    assert first.password == FICTIONAL_PASSWORD
    assert (first.language, first.subtitles, first.category_label) == (
        "Francais",
        "Aucun",
        "Films HD",
    )


def test_the_release_falls_back_to_the_title() -> None:
    feed = _parse(feed_with(item("Titre Seul", release=None)))
    assert feed.items[0].release_name == "Titre Seul"


def test_the_title_falls_back_to_the_release() -> None:
    feed = _parse(feed_with(item(None, release="Release.Seule")))
    assert feed.items[0].title == "Release.Seule"


def test_pub_date_is_converted_to_utc() -> None:
    assert _parse(sample_feed()).items[0].pub_date == "2026-01-10T11:30:00Z"


def test_a_gmt_pub_date_is_read() -> None:
    assert _parse(sample_feed()).items[1].pub_date == "2026-01-11T08:00:00Z"


def test_an_invalid_date_gives_none_and_a_warning_but_keeps_the_item() -> None:
    feed = _parse(feed_with(item(pub_date="pas une date")))
    assert feed.items[0].pub_date is None
    assert [(w.code, w.item_index) for w in feed.warnings] == [("invalid_date", 0)]


def test_a_missing_date_is_tolerated_without_warning() -> None:
    feed = _parse(feed_with(item(pub_date=None)))
    assert feed.items[0].pub_date is None
    assert feed.warnings == []


def test_missing_optional_fields_are_tolerated() -> None:
    feed = _parse(feed_with(item(filename=None, groups=(), password=None, link=None)))
    only = feed.items[0]
    assert (only.filename, only.groups, only.password, only.link) == (None, (), None, None)


def test_an_item_without_title_nor_release_is_skipped_with_a_warning() -> None:
    feed = _parse(feed_with(item(None, release=None), item("Bon", guid="g-2")))
    assert [i.title for i in feed.items] == ["Bon"]
    assert [(w.code, w.item_index) for w in feed.warnings] == [("item_skipped", 0)]


def test_the_guid_is_the_dedup_key_when_present() -> None:
    assert _parse(feed_with(item(guid="abc"))).items[0].dedup_key == "abc"


def test_without_a_guid_the_dedup_key_is_a_stable_hash() -> None:
    first = _parse(feed_with(item(guid=None))).items[0].dedup_key
    again = _parse(feed_with(item(guid=None))).items[0].dedup_key
    other = _parse(feed_with(item(guid=None, filename="AUTRE"))).items[0].dedup_key
    assert first == again != other
    assert first.startswith("h:")


def test_a_repeated_item_is_kept_once() -> None:
    assert len(_parse(feed_with(item(), item())).items) == 1


def test_the_raw_xml_never_holds_the_password_and_is_capped() -> None:
    first = _parse(sample_feed()).items[0]
    assert FICTIONAL_PASSWORD not in first.raw_xml
    assert "FICTIFSUBJ01" in first.raw_xml
    big = _parse(feed_with(item(title="x" * 100_000)))
    assert len(big.items[0].raw_xml) <= 16 * 1024


def test_the_password_is_not_in_the_repr() -> None:
    assert FICTIONAL_PASSWORD not in repr(_parse(sample_feed()).items[0])


def test_an_empty_feed_has_no_item_and_no_error() -> None:
    feed = _parse(feed_with())
    assert (feed.items, feed.warnings) == ([], [])


def test_items_beyond_the_limit_are_ignored_with_a_warning() -> None:
    document = feed_with(*(item(guid=f"g{n}", title=f"T{n}") for n in range(5)))
    feed = parse_feed(document, max_items=3)
    assert len(feed.items) == 3
    assert [w.code for w in feed.warnings] == ["too_many_items"]


@pytest.mark.parametrize(
    "document",
    [
        b'<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss/>',
        b'<!DOCTYPE rss SYSTEM "http://forum.example.invalid/x.dtd"><rss version="2.0"/>',
        b'<rss version="2.0"><!ENTITY a "b"><channel/></rss>',
        b"<!doctype rss><rss/>",
    ],
)
def test_doctype_and_entities_are_refused(document: bytes) -> None:
    with pytest.raises(FeedParseError) as caught:
        parse_feed(document)
    assert caught.value.code == "forbidden_xml"


def test_a_doctype_is_refused_before_any_network_access(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    monkeypatch.setattr(socket.socket, "connect", no_network)
    with pytest.raises(FeedParseError):
        parse_feed(b'<!DOCTYPE x SYSTEM "http://forum.example.invalid/a.dtd"><rss/>')


def test_an_oversize_document_is_refused() -> None:
    with pytest.raises(FeedParseError) as caught:
        parse_feed(b"<rss>" + b"x" * 100, max_bytes=50)
    assert caught.value.code == "too_large"


def test_a_document_at_the_limit_is_accepted() -> None:
    document = feed_with()
    assert parse_feed(document, max_bytes=len(document)).items == []


@pytest.mark.parametrize("document", [b"", b"just text", b"<rss><channel></rss>", b"\xff\xfe\x00"])
def test_a_document_that_is_not_xml_has_an_explicit_code(document: bytes) -> None:
    with pytest.raises(FeedParseError) as caught:
        parse_feed(document)
    assert caught.value.code == "invalid_xml"


@pytest.mark.parametrize(
    "document",
    [
        b"<html><body>Just a moment...</body></html>",
        b'<feed xmlns="http://www.w3.org/2005/Atom"><entry/></feed>',
        b'<rss version="2.0"></rss>',
    ],
)
def test_a_document_that_is_not_rss_has_an_explicit_code(document: bytes) -> None:
    with pytest.raises(FeedParseError) as caught:
        parse_feed(document)
    assert caught.value.code == "not_rss"


def test_a_declared_latin1_encoding_is_honoured() -> None:
    document = b'<?xml version="1.0" encoding="ISO-8859-1"?><rss version="2.0"><channel>'
    document += "<item><title>Épée</title></item></channel></rss>".encode("latin-1")
    assert parse_feed(document).items[0].title == "Épée"
