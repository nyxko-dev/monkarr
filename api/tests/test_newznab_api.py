"""Newznab API: caps, search modes and filters, paging, enclosure, key, errors, headers."""

import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.newznab_xml import NEWZNAB_NS
from tests.queue_support import FEED_URL, Indexer, Upstream
from tests.rss_support import FICTIONAL_PASSWORD, feed_with, item

NS = {"nn": NEWZNAB_NS}
UNKNOWN_KEY = "cle-inconnue-fictive"


def _root(response: httpx2.Response) -> ET.Element:
    return ET.fromstring(response.content)  # noqa: S314 - our own output


def _titles(response: httpx2.Response) -> list[str]:
    return [node.findtext("title") or "" for node in _root(response).iter("item")]


def _error(response: httpx2.Response) -> tuple[str | None, str | None]:
    root = _root(response)
    assert root.tag == "error"
    return root.get("code"), root.get("description")


# --- caps ------------------------------------------------------------------------------------


def test_caps_root_server_and_limits(indexer: Indexer) -> None:
    root = _root(indexer.newznab(t="caps"))
    assert root.tag == "caps"
    assert root.find("server") is not None
    limits = root.find("limits")
    assert limits is not None
    assert (limits.get("max"), limits.get("default")) == ("100", "100")


def test_caps_search_supports_q(indexer: Indexer) -> None:
    search = _root(indexer.newznab(t="caps")).find("searching/search")
    assert search is not None
    assert search.get("available") == "yes"
    assert "q" in (search.get("supportedParams") or "").split(",")


def test_caps_tv_search_supports_season_and_episode(indexer: Indexer) -> None:
    tv = _root(indexer.newznab(t="caps")).find("searching/tv-search")
    assert tv is not None
    assert tv.get("available") == "yes"
    assert (tv.get("supportedParams") or "").split(",") == ["q", "season", "ep"]


def test_caps_movie_search_is_available(indexer: Indexer) -> None:
    movie = _root(indexer.newznab(t="caps")).find("searching/movie-search")
    assert movie is not None
    assert movie.get("available") == "yes"


def test_caps_lists_the_standard_categories_with_their_subcategories(indexer: Indexer) -> None:
    categories = _root(indexer.newznab(t="caps")).find("categories")
    assert categories is not None
    subs = {
        c.get("id"): [s.get("id") for s in c.findall("subcat")]
        for c in categories.findall("category")
    }
    assert subs["2000"] == ["2030", "2040", "2045", "2050", "2060"]
    assert subs["5000"] == ["5030", "5040", "5045", "5050"]
    assert subs["7000"] == []


def test_caps_adds_the_custom_category_of_an_enabled_feed(indexer: Indexer) -> None:
    indexer.add_feed(name="Flux perso", newznab_category=100001)
    categories = _root(indexer.newznab(t="caps")).find("categories")
    assert categories is not None
    custom = {c.get("id"): c.get("name") for c in categories.findall("category")}
    assert custom["100001"] == "Flux perso"


def test_caps_ignores_the_custom_category_of_a_disabled_feed(indexer: Indexer) -> None:
    indexer.add_feed(name="Flux perso", newznab_category=100001, enabled=False)
    categories = _root(indexer.newznab(t="caps")).find("categories")
    assert categories is not None
    assert "100001" not in [c.get("id") for c in categories.findall("category")]


# --- key and errors --------------------------------------------------------------------------


def test_a_missing_key_is_error_100_with_http_200(indexer: Indexer) -> None:
    response = indexer.client.get("/newznab/api", params={"t": "caps"})
    assert response.status_code == 200
    assert _error(response) == ("100", "Incorrect user credentials")


def test_a_wrong_key_is_error_100(indexer: Indexer) -> None:
    response = indexer.client.get("/newznab/api", params={"t": "caps", "apikey": UNKNOWN_KEY})
    assert _error(response)[0] == "100"


def test_a_wrong_key_is_not_echoed(indexer: Indexer) -> None:
    response = indexer.client.get("/newznab/api", params={"t": "caps", "apikey": UNKNOWN_KEY})
    assert UNKNOWN_KEY not in response.text


def test_the_previous_key_stops_working_after_a_new_one(indexer: Indexer) -> None:
    old = indexer.key
    indexer.client.post("/api/settings/indexer/api-key", headers=indexer.csrf)
    response = indexer.client.get("/newznab/api", params={"t": "caps", "apikey": old})
    assert _error(response)[0] == "100"


def test_a_missing_function_is_error_200(indexer: Indexer) -> None:
    assert _error(indexer.newznab()) == ("200", "Missing parameter")


def test_an_unknown_function_is_error_202(indexer: Indexer) -> None:
    assert _error(indexer.newznab(t="book")) == ("202", "No such function")


@pytest.mark.parametrize(
    "params",
    [{"limit": "abc"}, {"limit": "-1"}, {"offset": "x"}, {"cat": "5030,abc"}],
)
def test_a_malformed_parameter_is_error_201(indexer: Indexer, params: dict[str, str]) -> None:
    assert _error(indexer.newznab(t="search", **params)) == ("201", "Incorrect parameter")


def test_the_key_is_checked_before_the_function(indexer: Indexer) -> None:
    response = indexer.client.get("/newznab/api", params={"t": "book", "apikey": UNKNOWN_KEY})
    assert _error(response)[0] == "100"


# --- headers ---------------------------------------------------------------------------------


def test_responses_are_never_cached(indexer: Indexer) -> None:
    assert indexer.newznab(t="caps").headers["cache-control"] == "no-store"


def test_responses_keep_the_security_headers(indexer: Indexer) -> None:
    headers = indexer.newznab(t="caps").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert "content-security-policy" in headers


def test_the_api_needs_no_session_and_no_origin(indexer: Indexer) -> None:
    anonymous = TestClient(indexer.client.app, base_url="http://other.invalid")
    response = anonymous.get("/newznab/api", params={"t": "caps", "apikey": indexer.key})
    assert response.status_code == 200
    assert _root(response).tag == "caps"


# --- search ----------------------------------------------------------------------------------


def test_search_without_a_feed_is_an_empty_rss(indexer: Indexer) -> None:
    root = _root(indexer.newznab(t="search"))
    assert root.tag == "rss"
    assert root.find("channel/nn:response", NS) is not None
    assert list(root.iter("item")) == []


def test_search_refreshes_the_feed_and_lists_its_releases(indexer: Indexer) -> None:
    indexer.add_feed()
    titles = _titles(indexer.newznab(t="search"))
    assert sorted(titles) == [
        "Epopee.Fictive.2025.720p",
        "Serie.Fictive.S01E02.1080p",
        "Serie.Fictive.S01E03.1080p",
    ]


def test_search_lists_the_newest_first(indexer: Indexer) -> None:
    indexer.add_feed()
    assert _titles(indexer.newznab(t="search"))[0] == "Epopee.Fictive.2025.720p"


def test_response_element_carries_offset_and_total(indexer: Indexer) -> None:
    indexer.add_feed()
    response = _root(indexer.newznab(t="search", limit="1", offset="1")).find(
        "channel/nn:response", NS
    )
    assert response is not None
    assert (response.get("offset"), response.get("total")) == ("1", "3")


def test_limit_and_offset_page_the_results(indexer: Indexer) -> None:
    indexer.add_feed()
    everything = _titles(indexer.newznab(t="search"))
    assert _titles(indexer.newznab(t="search", limit="1", offset="1")) == everything[1:2]


def test_limit_is_capped_to_the_advertised_maximum(indexer: Indexer, upstream: Upstream) -> None:
    upstream.body = feed_with(
        *(item(f"R{n}", guid=f"g{n}", filename=f"S{n}", release=f"Rel.{n}") for n in range(120))
    )
    indexer.add_feed()
    assert len(_titles(indexer.newznab(t="search", limit="500"))) == 100


def test_q_matches_every_word_in_any_order(indexer: Indexer) -> None:
    indexer.add_feed()
    assert _titles(indexer.newznab(t="search", q="1080p fictive serie")) == [
        "Serie.Fictive.S01E03.1080p",
        "Serie.Fictive.S01E02.1080p",
    ]


def test_q_ignores_case_and_accents(indexer: Indexer) -> None:
    indexer.add_feed()
    assert _titles(indexer.newznab(t="search", q="EPOPÉE")) == ["Epopee.Fictive.2025.720p"]


def test_q_treats_dots_underscores_dashes_and_spaces_alike(indexer: Indexer) -> None:
    indexer.add_feed()
    for query in ("Epopee_Fictive-2025", "epopee fictive 2025", "Epopee.Fictive.2025"):
        assert _titles(indexer.newznab(t="search", q=query)) == ["Epopee.Fictive.2025.720p"]


def test_q_without_a_match_gives_no_item(indexer: Indexer) -> None:
    indexer.add_feed()
    assert _titles(indexer.newznab(t="search", q="introuvable")) == []


def test_tvsearch_season_and_episode_filter_the_release_name(indexer: Indexer) -> None:
    indexer.add_feed()
    assert _titles(indexer.newznab(t="tvsearch", q="serie fictive", season="1", ep="3")) == [
        "Serie.Fictive.S01E03.1080p"
    ]


def test_tvsearch_season_alone_matches_every_episode_of_it(indexer: Indexer) -> None:
    indexer.add_feed()
    assert len(_titles(indexer.newznab(t="tvsearch", season="1"))) == 2


def test_tvsearch_a_season_without_release_gives_nothing(indexer: Indexer) -> None:
    indexer.add_feed()
    assert _titles(indexer.newznab(t="tvsearch", season="2")) == []


def test_tvsearch_episode_one_does_not_match_episode_ten(
    indexer: Indexer, upstream: Upstream
) -> None:
    upstream.body = feed_with(item("x", filename="S", release="Serie.S01E10.1080p"))
    indexer.add_feed()
    assert _titles(indexer.newznab(t="tvsearch", season="1", ep="1")) == []


def test_tvsearch_alias_name_works(indexer: Indexer) -> None:
    indexer.add_feed()
    assert len(_titles(indexer.newznab(t="tv-search", season="1", ep="2"))) == 1


def test_a_non_numeric_season_is_ignored(indexer: Indexer) -> None:
    indexer.add_feed()
    assert len(_titles(indexer.newznab(t="tvsearch", season="2026", ep="03/15"))) == 0
    assert len(_titles(indexer.newznab(t="tvsearch", ep="03/15"))) == 3


def test_search_mode_movie_ignores_season_and_episode(indexer: Indexer) -> None:
    indexer.add_feed()
    assert len(_titles(indexer.newznab(t="movie", season="9", ep="9"))) == 3


def test_movie_alias_name_works(indexer: Indexer) -> None:
    indexer.add_feed()
    assert len(_titles(indexer.newznab(t="movie-search"))) == 3


# --- categories ------------------------------------------------------------------------------


def _two_feeds(indexer: Indexer, upstream: Upstream) -> None:
    upstream.body = feed_with(item("A", guid="a", filename="SA", release="Film.A.2025"))
    indexer.add_feed(name="Films", media_type="movie")
    indexer.add_feed(name="Series", url="https://forum2.example.invalid/rss", media_type="tv")


def test_no_category_searches_every_enabled_feed(indexer: Indexer, upstream: Upstream) -> None:
    _two_feeds(indexer, upstream)
    assert upstream.requests == 0
    assert len(_titles(indexer.newznab(t="search"))) == 2
    assert upstream.requests == 2


def test_a_parent_category_expands_to_its_subcategories(
    indexer: Indexer, upstream: Upstream
) -> None:
    upstream.body = feed_with(item("A", filename="SA", release="Serie.A"))
    indexer.add_feed(media_type="other", newznab_category=5040)
    assert len(_titles(indexer.newznab(t="search", cat="5000"))) == 1


def test_a_subcategory_request_reaches_the_feed_of_its_parent(
    indexer: Indexer, upstream: Upstream
) -> None:
    upstream.body = feed_with(item("A", filename="SA", release="Serie.A"))
    indexer.add_feed(media_type="tv")  # 5000
    assert len(_titles(indexer.newznab(t="tvsearch", cat="5030,5040"))) == 1


def test_another_category_does_not_match(indexer: Indexer, upstream: Upstream) -> None:
    upstream.body = feed_with(item("A", filename="SA", release="Serie.A"))
    indexer.add_feed(media_type="tv")
    assert _titles(indexer.newznab(t="search", cat="2000")) == []


def test_a_search_only_refreshes_the_feeds_of_the_requested_categories(
    indexer: Indexer, upstream: Upstream
) -> None:
    _two_feeds(indexer, upstream)
    indexer.newznab(t="search", cat="2000")
    assert upstream.requests == 1


def test_a_disabled_feed_is_neither_refreshed_nor_listed(
    indexer: Indexer, upstream: Upstream
) -> None:
    indexer.add_feed(enabled=False)
    assert _titles(indexer.newznab(t="search")) == []
    assert upstream.requests == 0


def test_a_fresh_cache_is_not_fetched_again(indexer: Indexer, upstream: Upstream) -> None:
    indexer.add_feed()
    indexer.newznab(t="search")
    indexer.newznab(t="search")
    assert upstream.requests == 1


def test_the_custom_category_is_the_item_category(indexer: Indexer) -> None:
    indexer.add_feed(name="Flux perso", newznab_category=100001)
    node = next(_root(indexer.newznab(t="search")).iter("item"))
    assert node.findtext("category") == "Flux perso"
    attrs = {a.get("name"): a.get("value") for a in node.findall("nn:attr", NS)}
    assert attrs["category"] == "100001"


# --- item shape ------------------------------------------------------------------------------


def _first_item(indexer: Indexer) -> ET.Element:
    indexer.add_feed()
    return next(_root(indexer.newznab(t="search", q="S01E02")).iter("item"))


def test_enclosure_is_an_absolute_trigger_link_with_the_request_key(indexer: Indexer) -> None:
    node = _first_item(indexer)
    enclosure = node.find("enclosure")
    assert enclosure is not None
    guid = node.findtext("guid") or ""
    item_id = guid.removeprefix("monkarr-")
    assert enclosure.get("url") == (
        f"http://testserver/newznab/trigger/{item_id}?apikey={indexer.key}"
    )


def test_enclosure_type_and_length(indexer: Indexer) -> None:
    enclosure = _first_item(indexer).find("enclosure")
    assert enclosure is not None
    assert (enclosure.get("type"), enclosure.get("length")) == ("application/x-nzb", "0")


def test_enclosure_uses_the_configured_public_url(indexer: Indexer) -> None:
    indexer.client.put(
        "/api/settings",
        json={"indexer": {"public_url": "https://monkarr.example.invalid/base/"}},
        headers=indexer.csrf,
    )
    enclosure = _first_item(indexer).find("enclosure")
    assert enclosure is not None
    assert (enclosure.get("url") or "").startswith(
        "https://monkarr.example.invalid/base/newznab/trigger/"
    )


def test_an_unknown_size_is_not_advertised(indexer: Indexer) -> None:
    node = _first_item(indexer)
    attrs = {a.get("name"): a.get("value") for a in node.findall("nn:attr", NS)}
    assert "size" not in attrs
    assert node.find("enclosure").get("length") == "0"  # type: ignore[union-attr]


def test_groups_are_exposed_as_attributes(indexer: Indexer) -> None:
    groups = [
        a.get("value")
        for a in _first_item(indexer).findall("nn:attr", NS)
        if a.get("name") == "group"
    ]
    assert groups == ["alt.binaries.fictif"]


def test_guid_is_stable_and_not_a_permalink(indexer: Indexer) -> None:
    first = _first_item(indexer).find("guid")
    again = next(_root(indexer.newznab(t="search", q="S01E02")).iter("item")).find("guid")
    assert first is not None and again is not None
    assert first.text == again.text
    assert first.get("isPermaLink") == "false"


def test_link_is_the_forum_link_of_the_item(indexer: Indexer) -> None:
    assert _first_item(indexer).findtext("link") == "https://forum.example.invalid/p/1"


def test_pub_date_is_rfc_822(indexer: Indexer) -> None:
    moment = parsedate_to_datetime(_first_item(indexer).findtext("pubDate") or "")
    assert moment.isoformat() == "2026-01-10T12:30:00+00:00"


def test_an_item_without_pub_date_falls_back_to_its_first_sighting(
    indexer: Indexer, upstream: Upstream
) -> None:
    upstream.body = feed_with(item("A", filename="SA", release="Rel.A", pub_date=None))
    indexer.add_feed()
    node = next(_root(indexer.newznab(t="search")).iter("item"))
    assert parsedate_to_datetime(node.findtext("pubDate") or "").year >= 2026


def test_the_namespace_is_declared_on_the_document(indexer: Indexer) -> None:
    indexer.add_feed()
    text = indexer.newznab(t="search").text
    assert f'xmlns:newznab="{NEWZNAB_NS}"' in text


def test_the_reference_password_never_appears(indexer: Indexer) -> None:
    indexer.add_feed()
    assert FICTIONAL_PASSWORD not in indexer.newznab(t="search").text
    assert FICTIONAL_PASSWORD not in indexer.newznab(t="caps").text


def test_special_characters_are_escaped_and_the_document_stays_valid(
    indexer: Indexer, upstream: Upstream
) -> None:
    upstream.body = feed_with(
        item("A &amp; B", guid="g&amp;1", filename="SA", release="Rel.&lt;b&gt;.&amp;.2025")
    )
    indexer.add_feed()
    titles = _titles(indexer.newznab(t="search"))
    assert titles == ["Rel.<b>.&.2025"]


def test_the_feed_url_is_not_exposed(indexer: Indexer) -> None:
    indexer.add_feed()
    assert FEED_URL not in indexer.newznab(t="search").text


def test_caps_lists_the_standard_parent_categories_in_order(indexer: Indexer) -> None:
    categories = _root(indexer.newznab(t="caps")).find("categories")
    assert categories is not None
    standard = [(c.get("id"), c.get("name")) for c in categories.findall("category")]
    assert standard == [
        ("1000", "Console"),
        ("2000", "Movies"),
        ("3000", "Audio"),
        ("4000", "PC"),
        ("5000", "TV"),
        ("6000", "XXX"),
        ("7000", "Books"),
        ("8000", "Other"),
    ]


def _sized(size: str) -> bytes:
    return feed_with(
        "<item><title>Serie Fictive S01E02</title><guid>g-s</guid><filename>SUJ</filename>"
        "<release>Serie.Fictive.S01E02.1080p</release><group>alt.binaries.fictif</group>"
        f"<pubDate>Sat, 10 Jan 2026 12:30:00 +0000</pubDate><size>{size}</size></item>"
    )


def test_a_known_size_is_advertised_as_attribute_and_enclosure_length(indexer: Indexer) -> None:
    indexer.upstream.body = _sized("1468006400")
    node = _first_item(indexer)
    attrs = {a.get("name"): a.get("value") for a in node.findall("nn:attr", NS)}
    assert attrs["size"] == "1468006400"
    assert node.find("enclosure").get("length") == "1468006400"  # type: ignore[union-attr]


def test_a_size_with_a_unit_is_advertised_in_bytes(indexer: Indexer) -> None:
    indexer.upstream.body = _sized("700 Mo")
    attrs = {a.get("name"): a.get("value") for a in _first_item(indexer).findall("nn:attr", NS)}
    assert attrs["size"] == str(700 * 1024**2)


def test_an_unreadable_size_is_not_advertised(indexer: Indexer) -> None:
    indexer.upstream.body = _sized("inconnue")
    attrs = {a.get("name"): a.get("value") for a in _first_item(indexer).findall("nn:attr", NS)}
    assert "size" not in attrs
