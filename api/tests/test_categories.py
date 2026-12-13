"""Unit tests for forum category mapping."""

import pytest
from pydantic import ValidationError

from app.categories import (
    DEFAULT_RULES,
    CategoryRule,
    glob_match,
    match_rule,
    resolve_nzbget_category,
)


def test_series_label_maps_to_sonarr() -> None:
    rule = match_rule("Séries fictives", DEFAULT_RULES)
    assert rule is not None and rule.target == "sonarr"


def test_movies_label_maps_to_radarr() -> None:
    rule = match_rule("Films fictifs HD", DEFAULT_RULES)
    assert rule is not None and rule.target == "radarr"


def test_forum_path_with_series_maps_to_sonarr() -> None:
    rule = match_rule("Vidéos >> Séries fictives VF", DEFAULT_RULES)
    assert rule is not None and rule.target == "sonarr"


def test_forum_path_with_movies_maps_to_radarr() -> None:
    rule = match_rule("Vidéos >> Films fictifs HD", DEFAULT_RULES)
    assert rule is not None and rule.target == "radarr"


def test_matching_ignores_accents_and_case() -> None:
    rule = match_rule("SERIES FICTIVES", DEFAULT_RULES)
    assert rule is not None and rule.target == "sonarr"


def test_unknown_label_is_unresolved() -> None:
    assert match_rule("Documentaires fictifs", DEFAULT_RULES) is None


def test_prefix_rule_does_not_match_mid_label() -> None:
    prefix_rule = (CategoryRule(pattern="Séries*", target="sonarr"),)
    assert match_rule("Mini-séries fictives", prefix_rule) is None


def test_empty_label_is_unresolved() -> None:
    assert match_rule("   ", DEFAULT_RULES) is None


def test_first_matching_rule_wins() -> None:
    rules = [
        CategoryRule(pattern="Séries anim*", target="none"),
        CategoryRule(pattern="Séries*", target="sonarr"),
    ]
    rule = match_rule("Séries animées fictives", rules)
    assert rule is not None and rule.target == "none"


@pytest.mark.parametrize(
    ("pattern", "text", "expected"),
    [
        ("series*", "series x", True),
        ("*fictives", "series fictives", True),
        ("a*b*c", "axxbyyc", True),
        ("a*b*c", "axxbyy", False),
        ("exact", "exact", True),
        ("exact", "exactly", False),
    ],
)
def test_glob_semantics(pattern: str, text: str, expected: bool) -> None:
    assert glob_match(pattern, text) is expected


def test_glob_with_many_stars_stays_fast() -> None:
    assert glob_match("a*" * 50 + "b", "a" * 300) is False


def test_rule_rejects_star_only_pattern() -> None:
    with pytest.raises(ValidationError):
        CategoryRule(pattern="**", target="sonarr")


def test_rule_rejects_control_characters() -> None:
    with pytest.raises(ValidationError):
        CategoryRule(pattern="Séries\x00*", target="sonarr")


def test_rule_rejects_unknown_target() -> None:
    with pytest.raises(ValidationError):
        CategoryRule(pattern="Séries*", target="lidarr")


def test_none_target_sends_without_category() -> None:
    assert resolve_nzbget_category("none", "tv", "movies") is None


def test_targets_use_configured_names() -> None:
    assert resolve_nzbget_category("sonarr", "tv", "movies") == "tv"
    assert resolve_nzbget_category("radarr", "tv", "movies") == "movies"


def test_rule_category_overrides_configured_name() -> None:
    rule = CategoryRule(pattern="Séries anim*", target="sonarr", nzbget_category="anime")
    assert resolve_nzbget_category("sonarr", "tv", "movies", rule) == "anime"


def test_empty_configured_name_means_no_category() -> None:
    assert resolve_nzbget_category("sonarr", "", "movies") is None
