"""Field mapping (ADR 0015): grammar, validation, and how the parser reads each kind of source."""

import pytest

from app.rss_mapping import (
    FIELDS,
    REQUIRED_FIELDS,
    default_mapping,
    mapping_errors,
    parse_source,
    read_mapping,
)
from app.rss_parser import FeedParseError, ParsedFeed, parse_feed
from tests.rss_support import (
    FICTIONAL_PASSWORD,
    NAMESPACED_MAPPING,
    NAMESPACED_PASSWORD,
    NEWZNAB_MAPPING,
    NEWZNAB_PASSWORD,
    feed_with,
    item,
    mapping_with,
    namespaced_feed,
    newznab_feed,
    sample_feed,
)

NS_ROOT = '<rss version="2.0" xmlns:x="https://ns.example.invalid/nzb"><channel>'


def _doc(*items: str, root: str = NS_ROOT) -> bytes:
    return (root + "".join(items) + "</channel></rss>").encode()


def _parse(document: bytes, **fields: list[str]) -> ParsedFeed:
    return parse_feed(document, mapping_with(**fields))


# --- defaults ----------------------------------------------------------------------------------


def test_the_default_mapping_has_every_field_in_order() -> None:
    assert list(default_mapping()) == list(FIELDS)


def test_the_default_mapping_is_the_one_of_adr_0019() -> None:
    assert default_mapping() == {
        "subject": ["filename"],
        "release": ["release", "title"],
        "groups": ["group"],
        "password": ["password"],
        "pub_date": ["pubDate"],
        "title": ["title"],
        "guid": ["guid"],
        "link": ["link"],
        "category": ["category"],
        "language": ["language"],
        "subtitles": ["subtitles"],
        "size": ["size", "enclosure@length"],
        "poster": ["author", "dc:creator"],
    }


def test_five_fields_are_required() -> None:
    assert {"subject", "release", "groups", "pub_date"} == REQUIRED_FIELDS


def test_the_default_mapping_gives_the_same_items_as_no_mapping() -> None:
    assert parse_feed(sample_feed(), default_mapping()) == parse_feed(sample_feed())


def test_the_default_mapping_reads_the_sample_as_before() -> None:
    first = parse_feed(sample_feed(), default_mapping()).items[0]
    assert (first.filename, first.release_name, first.groups) == (
        "FICTIFSUBJ01",
        "La.Fable.Lunaire.2026.FICTIF.1080p",
        ("alt.binaries.fictif",),
    )
    assert (first.password, first.pub_date) == (FICTIONAL_PASSWORD, "2026-01-10T11:30:00Z")


def test_a_stored_value_that_is_not_a_mapping_reads_as_the_defaults() -> None:
    assert read_mapping("nonsense") == default_mapping()
    assert read_mapping(None) == default_mapping()


def test_a_stored_mapping_missing_a_field_is_completed_with_the_default() -> None:
    assert read_mapping({"subject": ["nzb:subject"]})["release"] == ["release", "title"]


def test_a_stored_field_with_a_bad_shape_falls_back_to_the_default() -> None:
    assert read_mapping({"subject": "filename"})["subject"] == ["filename"]


# --- grammar -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("title", (None, "title", None, None, None)),
        ("nzb:subject", ("nzb", "subject", None, None, None)),
        ("enclosure@url", (None, "enclosure", None, None, "url")),
        ("newznab:attr[name=password]@value", ("newznab", "attr", "name", "password", "value")),
        ("attr[name=a b]", (None, "attr", "name", "a b", None)),
        ("dc.x-y:some_name", ("dc.x-y", "some_name", None, None, None)),
    ],
)
def test_valid_sources_are_parsed(text: str, expected: tuple[str | None, ...]) -> None:
    source = parse_source(text)
    assert source is not None
    assert (
        source.prefix,
        source.name,
        source.filter_attr,
        source.filter_value,
        source.attr,
    ) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        " title",
        "title ",
        "1title",
        "a:b:c",
        "a:",
        "title@",
        "title@1x",
        "attr[name=]",
        "attr[name=x",
        "attr[=x]",
        "attr[name=x]]",
        "attr[name=a\nb]",
        "a/b",
        "x" * 201,
    ],
)
def test_invalid_sources_are_refused(text: str) -> None:
    assert parse_source(text) is None


def test_a_source_of_exactly_200_characters_is_accepted() -> None:
    assert parse_source("x" * 200) is not None


# --- validation --------------------------------------------------------------------------------


def test_the_default_mapping_is_valid() -> None:
    assert mapping_errors(default_mapping()) == []


@pytest.mark.parametrize("name", sorted(REQUIRED_FIELDS))
def test_a_required_field_without_source_is_refused_with_its_location(name: str) -> None:
    (error,) = mapping_errors(mapping_with(**{name: []}))
    assert (error["type"], error["loc"]) == ("mapping_required", ("body", "mapping", name))


@pytest.mark.parametrize("name", [f for f in FIELDS if f not in REQUIRED_FIELDS])
def test_an_optional_field_may_have_no_source(name: str) -> None:
    assert mapping_errors(mapping_with(**{name: []})) == []


def test_more_than_five_sources_are_refused_on_the_field() -> None:
    (error,) = mapping_errors(mapping_with(title=["a", "b", "c", "d", "e", "f"]))
    assert (error["type"], error["loc"]) == (
        "mapping_too_many_sources",
        ("body", "mapping", "title"),
    )


def test_five_sources_are_accepted() -> None:
    assert mapping_errors(mapping_with(title=["a", "b", "c", "d", "e"])) == []


def test_an_invalid_source_is_located_by_field_and_index() -> None:
    (error,) = mapping_errors(mapping_with(release=["release", "not valid"]))
    assert (error["type"], error["loc"]) == (
        "mapping_invalid_source",
        ("body", "mapping", "release", 1),
    )


def test_an_error_never_echoes_the_source() -> None:
    (error,) = mapping_errors(mapping_with(release=["secret value!"]))
    assert "secret" not in str(error)


def test_a_missing_field_is_refused() -> None:
    mapping = default_mapping()
    del mapping["language"]
    (error,) = mapping_errors(mapping)
    assert (error["type"], error["loc"]) == ("missing", ("body", "mapping", "language"))


def test_an_unknown_field_is_refused_without_echoing_its_name() -> None:
    (error,) = mapping_errors({**default_mapping(), "bogus-name": ["x"]})
    assert error["type"] == "extra_forbidden"
    assert "bogus-name" not in str(error)


# --- sources: elements, fallbacks ----------------------------------------------------------------


def test_the_first_source_with_a_value_wins() -> None:
    document = feed_with("<item><title>T</title><a>one</a><b>two</b></item>")
    assert _parse(document, release=["a", "b"]).items[0].release_name == "one"


def test_an_empty_source_falls_back_to_the_next() -> None:
    document = feed_with("<item><title>T</title><a>  </a><b>two</b></item>")
    assert _parse(document, release=["a", "b"]).items[0].release_name == "two"


def test_a_missing_source_falls_back_to_the_next() -> None:
    document = feed_with("<item><title>T</title><b>two</b></item>")
    assert _parse(document, release=["a", "b"]).items[0].release_name == "two"


def test_the_order_of_the_sources_is_the_order_of_the_fallbacks() -> None:
    document = feed_with("<item><title>T</title><a>one</a><b>two</b></item>")
    assert _parse(document, release=["b", "a"]).items[0].release_name == "two"


def test_the_release_falls_back_to_the_title_with_the_default_mapping() -> None:
    assert (
        parse_feed(feed_with(item("Seul", release=None)), default_mapping()).items[0].release_name
        == "Seul"
    )


def test_an_item_without_a_release_value_is_skipped_with_a_warning() -> None:
    feed = _parse(feed_with("<item><title>T</title></item>"), release=["nothing"])
    assert feed.items == []
    assert [(w.code, w.item_index) for w in feed.warnings] == [("item_skipped", 0)]


def test_element_names_are_matched_ignoring_case() -> None:
    document = feed_with(
        "<item><title>T</title><PubDate>Sat, 10 Jan 2026 12:30:00 +0000</PubDate></item>"
    )
    assert parse_feed(document, default_mapping()).items[0].pub_date == "2026-01-10T12:30:00Z"


def test_only_direct_children_of_the_item_are_read() -> None:
    document = feed_with("<item><title>T</title><wrap><filename>DEEP</filename></wrap></item>")
    assert parse_feed(document, default_mapping()).items[0].filename is None


def test_the_subject_can_come_from_another_element() -> None:
    document = feed_with("<item><title>T</title><nom>SUJ</nom></item>")
    assert _parse(document, subject=["nom"]).items[0].filename == "SUJ"


def test_the_display_title_falls_back_to_the_release() -> None:
    document = feed_with("<item><title>T</title></item>")
    first = _parse(document, release=["title"], title=["absent"]).items[0]
    assert first.title == "T"


# --- sources: namespaces ----------------------------------------------------------------------


def test_a_prefixed_source_reads_the_namespaced_element() -> None:
    feed = parse_feed(namespaced_feed(), NAMESPACED_MAPPING)
    first = feed.items[0]
    assert (first.filename, first.release_name) == (
        "NSFICTIF01",
        "Le.Phare.Imaginaire.2026.FICTIF.1080p",
    )
    assert first.password == NAMESPACED_PASSWORD


def test_the_prefix_is_resolved_through_the_namespace_uri_of_the_document() -> None:
    document = _doc("<item><title>T</title><x:subject>SUJ</x:subject></item>")
    assert _parse(document, subject=["x:subject"]).items[0].filename == "SUJ"


def test_another_prefix_declared_for_the_same_uri_gives_the_same_result() -> None:
    root = '<rss version="2.0" xmlns:other="https://ns.example.invalid/nzb"><channel>'
    document = _doc("<item><title>T</title><other:subject>SUJ</other:subject></item>", root=root)
    assert _parse(document, subject=["other:subject"]).items[0].filename == "SUJ"


def test_an_unknown_prefix_matches_nothing() -> None:
    document = _doc("<item><title>T</title><x:subject>SUJ</x:subject></item>")
    assert _parse(document, subject=["nope:subject"]).items[0].filename is None


def test_a_name_without_prefix_does_not_match_a_namespaced_element() -> None:
    document = _doc("<item><title>T</title><x:filename>SUJ</x:filename></item>")
    assert parse_feed(document, default_mapping()).items[0].filename is None


def test_a_prefixed_source_does_not_match_an_element_without_namespace() -> None:
    document = _doc("<item><title>T</title><subject>SUJ</subject></item>")
    assert _parse(document, subject=["x:subject"]).items[0].filename is None


def test_a_prefix_declared_on_the_channel_is_known() -> None:
    root = '<rss version="2.0"><channel xmlns:x="https://ns.example.invalid/nzb">'
    document = _doc("<item><title>T</title><x:subject>SUJ</x:subject></item>", root=root)
    assert _parse(document, subject=["x:subject"]).items[0].filename == "SUJ"


# --- sources: attributes and filters ---------------------------------------------------------


def test_an_attribute_source_reads_the_attribute_value() -> None:
    feed = parse_feed(namespaced_feed(), NAMESPACED_MAPPING)
    assert feed.items[0].link == "https://forum.example.invalid/dl/200001.nzb"


def test_an_attribute_source_falls_back_when_the_attribute_is_missing() -> None:
    feed = parse_feed(namespaced_feed(), NAMESPACED_MAPPING)
    assert feed.items[1].link == "https://forum.example.invalid/?post_id=200002"


def test_a_filter_selects_the_element_by_attribute_value() -> None:
    feed = parse_feed(newznab_feed(), NEWZNAB_MAPPING)
    first = feed.items[0]
    assert (first.filename, first.password, first.category_label) == (
        "NNFICTIF01",
        NEWZNAB_PASSWORD,
        "Films HD",
    )


def test_a_filter_with_no_matching_element_gives_no_value() -> None:
    feed = parse_feed(newznab_feed(), NEWZNAB_MAPPING)
    assert feed.items[1].password is None


def test_a_filter_value_is_compared_exactly() -> None:
    document = feed_with('<item><title>T</title><attr name="Password" value="x"/></item>')
    assert _parse(document, password=["attr[name=password]@value"]).items[0].password is None


def test_a_filter_without_attribute_reads_the_text() -> None:
    document = feed_with('<item><title>T</title><f kind="s">SUJ</f><f kind="o">OTHER</f></item>')
    assert _parse(document, subject=["f[kind=o]"]).items[0].filename == "OTHER"


# --- groups ------------------------------------------------------------------------------------


def test_every_element_of_the_first_groups_source_is_taken() -> None:
    feed = parse_feed(newznab_feed(), NEWZNAB_MAPPING)
    assert feed.items[0].groups == ("alt.binaries.fictif", "alt.binaries.autre")


def test_group_values_are_split_on_commas_and_spaces_and_deduplicated() -> None:
    feed = parse_feed(namespaced_feed(), NAMESPACED_MAPPING)
    assert feed.items[0].groups == ("alt.binaries.fictif", "alt.binaries.autre")


def test_a_later_groups_source_is_used_only_when_the_first_is_empty() -> None:
    document = feed_with("<item><title>T</title><g1>a.b.un</g1><g2>a.b.deux</g2></item>")
    assert _parse(document, groups=["g1", "g2"]).items[0].groups == ("alt.binaries.un",)
    assert _parse(document, groups=["g0", "g2"]).items[0].groups == ("alt.binaries.deux",)


def test_an_invalid_group_from_a_mapped_source_gives_a_warning() -> None:
    document = feed_with("<item><title>T</title><g>a.b.ok, nope</g></item>")
    feed = _parse(document, groups=["g"])
    assert feed.items[0].groups == ("alt.binaries.ok",)
    assert [w.code for w in feed.warnings] == ["invalid_group"]


# --- publication date ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Sat, 10 Jan 2026 12:30:00 +0100", "2026-01-10T11:30:00Z"),
        ("2026-01-10T12:30:00+01:00", "2026-01-10T11:30:00Z"),
        ("2026-01-10T12:30:00Z", "2026-01-10T12:30:00Z"),
        ("2026-01-10T12:30:00", "2026-01-10T12:30:00Z"),
        ("2026-01-10", "2026-01-10T00:00:00Z"),
    ],
)
def test_the_publication_date_accepts_rfc_822_and_iso_8601(raw: str, expected: str) -> None:
    document = feed_with(f"<item><title>T</title><d>{raw}</d></item>")
    assert _parse(document, pub_date=["d"]).items[0].pub_date == expected


def test_an_iso_date_from_a_namespaced_element_is_read() -> None:
    feed = parse_feed(namespaced_feed(), NAMESPACED_MAPPING)
    assert feed.items[0].pub_date == "2026-01-12T08:15:00Z"


@pytest.mark.parametrize("raw", ["2026-13-45", "2026-01-10 not a date", "yesterday"])
def test_an_invalid_date_gives_a_warning_and_no_date(raw: str) -> None:
    document = feed_with(f"<item><title>T</title><d>{raw}</d></item>")
    feed = _parse(document, pub_date=["d"])
    assert feed.items[0].pub_date is None
    assert [w.code for w in feed.warnings] == ["invalid_date"]


# --- password never in raw_xml -----------------------------------------------------------------


def test_the_password_element_is_removed_from_the_raw_xml() -> None:
    feed = parse_feed(namespaced_feed(), NAMESPACED_MAPPING)
    assert NAMESPACED_PASSWORD not in feed.items[0].raw_xml


def test_the_password_attribute_is_removed_from_the_raw_xml() -> None:
    first = parse_feed(newznab_feed(), NEWZNAB_MAPPING).items[0]
    assert NEWZNAB_PASSWORD not in first.raw_xml
    assert "NNFICTIF01" in first.raw_xml


def test_a_password_in_a_plain_attribute_is_removed_from_the_raw_xml() -> None:
    document = feed_with('<item><title>T</title><meta pw="secret-fictif" ok="visible"/></item>')
    first = _parse(document, password=["meta@pw"]).items[0]
    assert first.password == "secret-fictif"
    assert "secret-fictif" not in first.raw_xml
    assert "visible" in first.raw_xml


def test_a_password_in_any_fallback_source_is_removed_from_the_raw_xml() -> None:
    document = feed_with("<item><title>T</title><p2>secret-fictif</p2></item>")
    first = _parse(document, password=["p1", "p2"]).items[0]
    assert first.password == "secret-fictif"
    assert "secret-fictif" not in first.raw_xml


def test_a_password_element_is_removed_even_when_the_mapping_reads_another_place() -> None:
    document = feed_with("<item><title>T</title><password>secret-fictif</password></item>")
    first = _parse(document, password=["elsewhere"]).items[0]
    assert "secret-fictif" not in first.raw_xml


# --- document safety ---------------------------------------------------------------------------


def test_a_doctype_is_still_refused_in_a_document_with_namespaces() -> None:
    document = b'<!DOCTYPE rss [<!ENTITY a "b">]><rss xmlns:x="https://ns.example.invalid/nzb"/>'
    with pytest.raises(FeedParseError) as caught:
        parse_feed(document, default_mapping())
    assert caught.value.code == "forbidden_xml"


def test_a_malformed_document_is_still_invalid_xml_with_a_mapping() -> None:
    with pytest.raises(FeedParseError) as caught:
        parse_feed(b"<rss><channel></rss>", default_mapping())
    assert caught.value.code == "invalid_xml"


def test_a_document_larger_than_one_parse_chunk_is_read_whole() -> None:
    items = [item(guid=f"g{n}", title=f"T{n}", filename=f"S{n}") for n in range(1500)]
    document = feed_with(*items)
    assert len(document) > 3 * 64 * 1024
    assert len(parse_feed(document, default_mapping(), max_items=2000).items) == 1500


# --- available sources -------------------------------------------------------------------------


def test_the_available_sources_list_elements_attributes_and_filtered_attributes() -> None:
    sources = parse_feed(newznab_feed(), NEWZNAB_MAPPING).available_sources
    for expected in (
        "title",
        "enclosure@url",
        "newznab:attr",
        "newznab:attr@value",
        "newznab:attr[name=password]@value",
        "newznab:attr[name=group]@value",
    ):
        assert expected in sources


def test_the_available_sources_use_the_prefix_of_the_document() -> None:
    sources = parse_feed(namespaced_feed(), NAMESPACED_MAPPING).available_sources
    assert {"nzb:subject", "nzb:group", "dc:date"} <= set(sources)


def test_the_available_sources_are_sorted_and_without_duplicates() -> None:
    sources = parse_feed(newznab_feed(), NEWZNAB_MAPPING).available_sources
    assert sources == sorted(set(sources))


def test_the_available_sources_are_all_valid_sources() -> None:
    for text in parse_feed(newznab_feed()).available_sources:
        assert parse_source(text) is not None


def test_the_available_sources_are_capped_at_100() -> None:
    elements = "".join(f"<e{n}>x</e{n}>" for n in range(150))
    sources = parse_feed(feed_with(f"<item>{elements}</item>")).available_sources
    assert len(sources) == 100


def test_only_the_first_twenty_items_are_scanned_for_sources() -> None:
    items = [f"<item><title>T{n}</title><late{n}>x</late{n}></item>" for n in range(25)]
    sources = parse_feed(feed_with(*items)).available_sources
    assert "late19" in sources
    assert "late20" not in sources


def test_an_element_in_a_default_namespace_is_not_offered() -> None:
    root = '<rss version="2.0" xmlns:q="https://ns.example.invalid/q"><channel>'
    document = _doc(
        '<item><title>T</title><z xmlns="https://ns.example.invalid/z">v</z></item>', root=root
    )
    assert "z" not in parse_feed(document).available_sources


# --- matched source ----------------------------------------------------------------------------


def test_the_matched_source_is_the_one_that_gave_the_value() -> None:
    first = parse_feed(newznab_feed(), NEWZNAB_MAPPING).items[0]
    assert first.matched["subject"] == "newznab:attr[name=subject]@value"


def test_the_matched_source_is_the_fallback_when_the_first_gave_nothing() -> None:
    first = parse_feed(namespaced_feed(), NAMESPACED_MAPPING).items[1]
    assert (first.matched["release"], first.matched["link"]) == ("nzb:release", "link")


def test_the_matched_source_is_none_when_no_source_gave_a_value() -> None:
    assert parse_feed(newznab_feed(), NEWZNAB_MAPPING).items[1].matched["password"] is None


def test_the_matched_source_of_the_groups_is_the_one_read() -> None:
    assert (
        parse_feed(namespaced_feed(), NAMESPACED_MAPPING).items[0].matched["groups"] == "nzb:group"
    )


def test_every_field_has_a_matched_entry() -> None:
    assert set(parse_feed(sample_feed()).items[0].matched) == set(FIELDS)


# --- size (R14.24) -------------------------------------------------------------------------------


def test_the_size_is_read_from_a_size_element_by_default() -> None:
    document = _doc("<item><title>T</title><size>1468006400</size></item>")
    first = parse_feed(document).items[0]
    assert (first.size, first.matched["size"]) == (1468006400, "size")


def test_the_size_falls_back_to_the_enclosure_length() -> None:
    document = _doc('<item><title>T</title><enclosure url="u" length="2048"/></item>')
    first = parse_feed(document).items[0]
    assert (first.size, first.matched["size"]) == (2048, "enclosure@length")


def test_an_enclosure_length_of_zero_is_no_size() -> None:
    document = _doc('<item><title>T</title><enclosure url="u" length="0"/></item>')
    first = parse_feed(document).items[0]
    assert (first.size, first.matched["size"]) == (None, None)


def test_a_value_that_is_not_a_size_moves_on_to_the_next_source() -> None:
    document = _doc(
        '<item><title>T</title><size>inconnue</size><enclosure url="u" length="99"/></item>'
    )
    assert parse_feed(document).items[0].size == 99


def test_a_size_with_a_unit_is_read_in_bytes() -> None:
    document = _doc("<item><title>T</title><x:taille>1,5 Go</x:taille></item>")
    assert _parse(document, size=["x:taille"]).items[0].size == 3 * 1024**3 // 2


def test_an_item_without_a_size_has_none() -> None:
    first = parse_feed(_doc("<item><title>T</title></item>")).items[0]
    assert (first.size, first.matched["size"]) == (None, None)


def test_a_size_from_an_attribute_source_is_read() -> None:
    document = _doc(
        '<item><title>T</title><newznab:attr name="size" value="4096"/></item>',
        root='<rss version="2.0" xmlns:newznab="http://www.newznab.com/DTD/2010/feeds/attributes/">'
        "<channel>",
    )
    assert _parse(document, size=["newznab:attr[name=size]@value"]).items[0].size == 4096


def test_the_size_can_have_no_source() -> None:
    document = _doc("<item><title>T</title><size>1468006400</size></item>")
    assert _parse(document, size=[]).items[0].size is None
