"""Forum labels of the text parser (ADR 0017): defaults, custom aliases, validation."""

from datetime import UTC, datetime

import pytest

from app.categories import DEFAULT_RULES
from app.label_defaults import IGNORED_LABELS, LABELS
from app.label_matcher import matcher_for
from app.parse_settings import LABEL_FIELDS, LabelSettings, default_labels
from app.parser import parse_source
from app.schemas import ParsedFields
from tests.parse_support import labels_errors, labels_with
from tests.test_parser import INLINE_EXAMPLE, MULTILINE_UNACCENTED

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
CUSTOM_TEXT = (
    "Fichier : SUJET-CUSTOM-FICTIF / Version : T-CUSTOM-FICTIF.WEB-EXEMPLE / Salons : a.b.example\n"
)


def parse(text: str, labels: LabelSettings | None = None) -> ParsedFields:
    return parse_source(text, NOW, DEFAULT_RULES, labels)


def custom() -> LabelSettings:
    return labels_with(subject=["Fichier"], release=["Version"], groups=["Salons"])


# --- defaults ----------------------------------------------------------------------------------


def test_the_default_label_fields_are_the_builtin_aliases() -> None:
    fields = default_labels().fields
    assert {name: tuple(getattr(fields, name)) for name in LABEL_FIELDS} == LABELS


def test_the_default_ignored_labels_are_the_builtin_ones() -> None:
    assert tuple(default_labels().ignored) == IGNORED_LABELS


@pytest.mark.parametrize("text", [INLINE_EXAMPLE, MULTILINE_UNACCENTED])
def test_explicit_default_labels_parse_exactly_like_no_labels(text: str) -> None:
    assert parse(text, default_labels()) == parse(text)


# --- custom labels -----------------------------------------------------------------------------


def test_a_custom_alias_is_recognised_for_the_subject() -> None:
    assert parse(CUSTOM_TEXT, custom()).subject == "SUJET-CUSTOM-FICTIF"


def test_a_custom_alias_is_recognised_for_the_release() -> None:
    assert parse(CUSTOM_TEXT, custom()).title == "T-CUSTOM-FICTIF.WEB-EXEMPLE"


def test_a_custom_alias_is_recognised_for_the_groups() -> None:
    assert parse(CUSTOM_TEXT, custom()).groups == ["alt.binaries.example"]


def test_a_custom_alias_matches_without_accents_or_case() -> None:
    labels = labels_with(subject=["Fichier à chercher"], groups=["Salons"])
    result = parse("FICHIER A CHERCHER : SUJET-FICTIF\nsalons : a.b.example", labels)
    assert result.subject == "SUJET-FICTIF"


def test_a_removed_default_alias_is_no_longer_recognised() -> None:
    result = parse(CUSTOM_TEXT + "Sujet : AUTRE-FICTIF\n", custom())
    assert result.subject == "SUJET-CUSTOM-FICTIF"  # "Sujet" is not a label any more


def test_without_its_alias_a_default_label_ends_nothing_and_extracts_nothing() -> None:
    result = parse("Sujet : SUJET-FICTIF\nGroupes : a.b.example", custom())
    assert (result.subject, result.groups) == (None, [])


def test_a_field_without_alias_is_never_extracted() -> None:
    labels = labels_with(languages=[])
    assert parse("Langues : FR fictif\nSujet : S-FICTIF", labels).languages is None


def test_a_field_keeps_its_value_when_another_field_is_customised() -> None:
    assert parse(CUSTOM_TEXT + "Langues : FR fictif\n", custom()).languages == "FR fictif"


def test_an_ignored_label_added_stops_the_previous_value() -> None:
    text = "Release : R-FICTIF Poids : 3 Go / Sujet : S-FICTIF"
    assert parse(text).title == "R-FICTIF Poids : 3 Go"  # Poids is no label by default
    labels = labels_with(ignored=[*default_labels().ignored, "Poids"])
    assert parse(text, labels).title == "R-FICTIF"


def test_an_ignored_label_is_never_extracted() -> None:
    labels = labels_with(ignored=[*default_labels().ignored, "Fichier"])
    assert parse(CUSTOM_TEXT, labels).subject is None


def test_a_removed_ignored_label_no_longer_ends_the_value() -> None:
    text = "Release : R-FICTIF Taille : 3 Go\nSujet : S-FICTIF"
    labels = labels_with(ignored=[a for a in IGNORED_LABELS if a != "Taille"])
    assert parse(text, labels).title == "R-FICTIF Taille : 3 Go"


# --- the cached regex --------------------------------------------------------------------------


def test_the_label_regex_is_cached_by_content() -> None:
    assert matcher_for(custom().cache_key()) is matcher_for(custom().cache_key())


def test_other_labels_get_another_regex() -> None:
    assert matcher_for(custom().cache_key()) is not matcher_for(default_labels().cache_key())


# --- validation --------------------------------------------------------------------------------


def test_an_alias_of_80_characters_is_accepted() -> None:
    assert labels_errors(poster=["a" * 80]) == []


def test_an_alias_longer_than_80_characters_is_refused_at_its_place() -> None:
    assert labels_errors(poster=["Posteur", "a" * 81]) == [
        {"loc": ("fields", "poster", 1), "type": "string_too_long"}
    ]


def test_an_empty_alias_is_refused() -> None:
    assert labels_errors(poster=[""]) == [
        {"loc": ("fields", "poster", 0), "type": "string_too_short"}
    ]


def test_a_blank_alias_is_refused() -> None:
    assert labels_errors(poster=["   "]) == [
        {"loc": ("fields", "poster", 0), "type": "labels_blank"}
    ]


@pytest.mark.parametrize("separator", [":", "：", ";"])
def test_an_alias_with_a_label_separator_is_refused(separator: str) -> None:
    assert labels_errors(poster=[f"Pos{separator}teur"]) == [
        {"loc": ("fields", "poster", 0), "type": "labels_separator"}
    ]


def test_an_alias_with_a_control_character_is_refused() -> None:
    assert labels_errors(poster=["Pos\x07teur"]) == [
        {"loc": ("fields", "poster", 0), "type": "labels_control_character"}
    ]


def test_twenty_aliases_per_field_are_accepted() -> None:
    assert labels_errors(poster=[f"Alias {i}" for i in range(20)]) == []


def test_more_than_twenty_aliases_per_field_are_refused() -> None:
    assert labels_errors(poster=[f"Alias {i}" for i in range(21)]) == [
        {"loc": ("fields", "poster"), "type": "too_long"}
    ]


def test_more_than_a_hundred_ignored_labels_are_refused() -> None:
    assert labels_errors(ignored=[f"Ignore {i}" for i in range(101)]) == [
        {"loc": ("ignored",), "type": "too_long"}
    ]


def test_the_subject_needs_an_alias() -> None:
    assert labels_errors(subject=[]) == [{"loc": ("fields", "subject"), "type": "labels_required"}]


def test_the_groups_need_an_alias() -> None:
    assert labels_errors(groups=[]) == [{"loc": ("fields", "groups"), "type": "labels_required"}]


@pytest.mark.parametrize("name", ["titre", "release", "category", "languages", "poster"])
def test_the_other_fields_may_have_no_alias(name: str) -> None:
    assert labels_errors(**{name: []}) == []


def test_an_alias_used_by_two_fields_is_refused_after_folding() -> None:
    assert labels_errors(poster=["POSTÉ PAR", "Catégorie"]) == [
        {"loc": ("fields", "poster", 1), "type": "labels_duplicate"}
    ]


def test_spaces_do_not_make_two_aliases_different() -> None:
    assert labels_errors(poster=["Nomdelarelease"]) == [
        {"loc": ("fields", "poster", 0), "type": "labels_duplicate"}
    ]


def test_an_ignored_label_cannot_be_a_field_alias() -> None:
    assert labels_errors(ignored=["Taille", "SUJET"]) == [
        {"loc": ("ignored", 1), "type": "labels_duplicate"}
    ]


def test_an_alias_spelled_twice_in_one_list_is_accepted() -> None:
    assert labels_errors(poster=["Posteur", "POSTEUR"]) == []


def test_an_unknown_field_is_refused() -> None:
    data = default_labels().model_dump()
    data["fields"]["extra"] = ["X"]
    with pytest.raises(ValueError, match="extra"):
        LabelSettings.model_validate(data)
