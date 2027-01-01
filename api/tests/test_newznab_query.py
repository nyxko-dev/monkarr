"""Pure helpers of the Newznab search: normalization, parameters, categories, episode filter."""

import pytest

from app.newznab_categories import custom_categories, expand_categories
from app.newznab_query import NewznabParamError, make_filter, normalize, parse_params
from app.rss_items import RssItem


def _item(release: str = "Serie.Fictive.S01E02.1080p", title: str = "Titre") -> RssItem:
    return RssItem(
        id=1, feed_id=1, guid=None, dedup_key="k", title=title, release_name=release,
        filename="F", groups=["a.b.c"], password_enc=None, language=None, subtitles=None,
        category_label=None, pub_date=None, link=None, status="indexed", attempts=0,
        triggered_at=None, started_at=None, finished_at=None, error_code=None,
        error_message=None, download_id=None, run_id=None, hidden_at=None, created_at="x",
        updated_at="x", last_seen_at="x",
    )  # fmt: skip


def _accepts(release: str, **query: str) -> bool:
    return make_filter(parse_params(query), tv=True).accepts(_item(release))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Épopée.Fictive_2025-HD", "epopee fictive 2025 hd"),
        ("  A   B  ", "a b"),
        ("ÀÉÎÕÜ", "aeiou"),
        ("", ""),
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert normalize(raw) == expected


def test_the_default_limit_and_offset() -> None:
    params = parse_params({})
    assert (params.limit, params.offset, params.categories) == (100, 0, None)


def test_limit_is_capped_to_100() -> None:
    assert parse_params({"limit": "250"}).limit == 100


def test_categories_are_a_comma_separated_list() -> None:
    assert parse_params({"cat": "5030, 5040"}).categories == (5030, 5040)


@pytest.mark.parametrize(
    "query", [{"limit": "x"}, {"offset": "-1"}, {"cat": "a"}, {"cat": "5030,,"}, {"q": "x" * 301}]
)
def test_a_bad_parameter_is_refused(query: dict[str, str]) -> None:
    with pytest.raises(NewznabParamError):
        parse_params(query)


def test_an_empty_cat_means_every_category() -> None:
    assert parse_params({"cat": ""}).categories is None


def test_a_season_and_an_episode_are_read_as_numbers() -> None:
    params = parse_params({"season": "02", "ep": "7"})
    assert (params.season, params.episode) == (2, 7)


def test_a_non_numeric_season_or_episode_is_ignored() -> None:
    params = parse_params({"season": "x", "ep": "03/15"})
    assert (params.season, params.episode) == (None, None)


def test_the_words_of_q_must_all_be_present() -> None:
    assert _accepts("Serie.Fictive.S01E02", q="fictive serie")
    assert not _accepts("Serie.Fictive.S01E02", q="fictive film")


def test_q_also_searches_the_forum_title() -> None:
    accepted = make_filter(parse_params({"q": "titre"}), tv=False).accepts(_item("Autre.Nom"))
    assert accepted


def test_an_episode_filter_matches_the_season_and_episode_of_the_release() -> None:
    assert _accepts("Serie.S01E02.1080p", season="1", ep="2")
    assert not _accepts("Serie.S01E03.1080p", season="1", ep="2")


def test_an_episode_filter_does_not_match_a_longer_number() -> None:
    assert not _accepts("Serie.S01E12.1080p", season="1", ep="1")
    assert not _accepts("Serie.S10E01.1080p", season="1", ep="1")


def test_an_episode_filter_accepts_a_separator_between_season_and_episode() -> None:
    assert _accepts("Serie.S01.E02.1080p", season="1", ep="2")


def test_an_episode_alone_matches_in_any_season() -> None:
    assert _accepts("Serie.S04E02", ep="2")


def test_the_episode_filter_is_ignored_outside_a_tv_search() -> None:
    assert make_filter(parse_params({"season": "9"}), tv=False).accepts(_item("Film.2025"))


# --- categories ------------------------------------------------------------------------------


def test_a_parent_expands_to_its_subcategories() -> None:
    assert expand_categories([5000]) == {5000, 5030, 5040, 5045, 5050}


def test_a_subcategory_expands_to_itself_and_its_parent() -> None:
    assert expand_categories([2040]) == {2040, 2000}


def test_a_custom_category_expands_to_itself() -> None:
    assert expand_categories([100001]) == {100001}


def test_the_expansion_of_several_categories_is_their_union() -> None:
    assert expand_categories([5030, 2040]) == {5030, 5000, 2040, 2000}


def test_only_non_standard_categories_are_custom() -> None:
    assert custom_categories([(5000, "A"), (100001, "B"), (100001, "C"), (5040, "D")]) == {
        100001: "B"
    }
