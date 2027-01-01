"""Exclusion list (ADR 0016): validation, application to the values of the forum parse."""

from collections.abc import Mapping
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.categories import DEFAULT_RULES
from app.exclusions import ExclusionSet
from app.parse_settings import ExclusionSettings
from app.parser import parse_source
from app.schemas import ParsedFields
from tests.parse_support import exclusions

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
TEXT = (
    "Titre : Titre [PUB] Fictif\n"
    "Release : Fable.Fictive [PUB].WEB\n"
    "Sujet : SUJET [PUB] FICTIF\n"
    "Catégorie : Séries [PUB] fictives\n"
    "Langues : FR [PUB]\n"
    "Posteur : poster [PUB]\n"
    "Date du post : 10.01.2026\n"
    "Groupe(s) : alt.binaries.example alt.binaries.other\n"
)


def parse(text: str = TEXT, *entries: str | tuple[str, bool]) -> ParsedFields:
    return parse_source(text, NOW, DEFAULT_RULES, None, exclusions(*entries))


def errors(*entries: Mapping[str, object]) -> list[tuple[tuple[str | int, ...], str]]:
    try:
        ExclusionSettings.model_validate({"entries": list(entries)})
    except ValidationError as error:
        return [(e["loc"], e["type"]) for e in error.errors(include_input=False)]
    return []


def clean(value: str, *entries: str | tuple[str, bool]) -> str | None:
    return ExclusionSet(exclusions(*entries)).clean(value)


# --- validation --------------------------------------------------------------------------------


def test_a_pattern_of_200_characters_is_accepted() -> None:
    assert errors({"pattern": "a" * 200}) == []


def test_a_pattern_longer_than_200_characters_is_refused() -> None:
    assert errors({"pattern": "a" * 201}) == [(("entries", 0, "pattern"), "string_too_long")]


def test_an_empty_pattern_is_refused() -> None:
    assert errors({"pattern": ""}) == [(("entries", 0, "pattern"), "string_too_short")]


def test_a_pattern_with_a_control_character_is_refused() -> None:
    assert errors({"pattern": "a\x00b"}) == [
        (("entries", 0, "pattern"), "exclusion_control_character")
    ]


def test_a_hundred_entries_are_accepted() -> None:
    assert errors(*({"pattern": f"x{i}"} for i in range(100))) == []


def test_more_than_a_hundred_entries_are_refused() -> None:
    assert errors(*({"pattern": f"x{i}"} for i in range(101))) == [(("entries",), "too_long")]


def test_an_invalid_regex_is_refused_at_its_place() -> None:
    assert errors({"pattern": "ok"}, {"pattern": "([", "regex": True}) == [
        (("entries", 1, "pattern"), "exclusion_invalid_regex")
    ]


def test_a_regex_matching_the_empty_text_is_refused() -> None:
    assert errors({"pattern": "a*", "regex": True}) == [
        (("entries", 0, "pattern"), "exclusion_empty_match")
    ]


def test_the_same_text_is_valid_as_an_exact_entry() -> None:
    assert errors({"pattern": "([", "regex": False}) == []


def test_an_unknown_entry_key_is_refused() -> None:
    assert errors({"pattern": "a", "flags": "i"}) == [(("entries", 0, "flags"), "extra_forbidden")]


def test_the_exclusions_are_empty_by_default() -> None:
    from app.settings_models import AppSettings

    assert AppSettings().exclusions.entries == []


# --- how an entry removes text -----------------------------------------------------------------


def test_an_exact_entry_removes_every_occurrence() -> None:
    assert clean("A [x] B [x] C", "[x]") == "A B C"


def test_an_exact_entry_ignores_the_case() -> None:
    assert clean("Fable WEB-DL", "web-dl") == "Fable"


def test_an_exact_entry_is_a_literal_text_not_a_pattern() -> None:
    assert clean("a.b axb", "a.b") == "axb"


def test_a_regex_entry_removes_every_match() -> None:
    assert clean("Fable 2026 et 1999", (r"\b\d{4}\b", True)) == "Fable et"


def test_a_regex_entry_ignores_the_case() -> None:
    assert clean("Fable HD", ("hd$", True)) == "Fable"


def test_entries_apply_in_list_order() -> None:
    assert clean("a-b", "-", "ab") is None
    assert clean("a-b", "ab", "-") == "ab"


def test_the_spaces_left_by_a_removal_are_collapsed() -> None:
    assert clean("Fable [PUB] Lunaire", "[PUB]") == "Fable Lunaire"


def test_the_edges_are_trimmed_after_a_removal() -> None:
    assert clean("Fable | [PUB]", "[PUB]") == "Fable"


def test_a_value_left_empty_is_absent() -> None:
    assert clean("[PUB]", "[PUB]") is None


def test_a_value_no_entry_touched_is_returned_unchanged() -> None:
    assert clean("Fable  Lunaire", "[PUB]") == "Fable  Lunaire"


def test_without_entries_nothing_changes() -> None:
    assert clean(" Fable  Lunaire ") == " Fable  Lunaire "


def test_a_group_left_empty_is_dropped() -> None:
    assert (
        ExclusionSet(exclusions("alt.binaries.example")).clean_group("alt.binaries.example") is None
    )


def test_a_group_left_invalid_is_dropped() -> None:
    assert ExclusionSet(exclusions("alt.binaries.")).clean_group("alt.binaries.example") is None


def test_a_group_left_valid_is_kept() -> None:
    cleaned = ExclusionSet(exclusions("-old")).clean_group("alt.binaries.example-old")
    assert cleaned == "alt.binaries.example"


# --- applied to the forum parse ----------------------------------------------------------------


def test_the_subject_is_cleaned() -> None:
    assert parse(TEXT, "[PUB]").subject == "SUJET FICTIF"


def test_the_release_is_cleaned() -> None:
    assert parse(TEXT, "[PUB]").title == "Fable.Fictive .WEB"


def test_the_display_title_is_cleaned() -> None:
    assert parse(TEXT, "[PUB]").display_title == "Titre Fictif"


def test_the_category_label_is_cleaned() -> None:
    assert parse(TEXT, "[PUB]").category_label == "Séries fictives"


def test_a_category_cleaned_still_resolves_its_target() -> None:
    assert parse(TEXT, "[PUB]").category_target == "sonarr"


def test_each_group_is_cleaned_and_one_left_empty_is_dropped() -> None:
    result = parse(TEXT, (r"^alt\.binaries\.example$", True), "other")
    assert result.groups == []
    assert result.emptied_fields == ["groups"]


def test_a_group_dropped_leaves_the_others() -> None:
    assert parse(TEXT, (r"^alt\.binaries\.example$", True)).groups == ["alt.binaries.other"]


def test_the_languages_are_not_cleaned() -> None:
    assert parse(TEXT, "[PUB]").languages == "FR [PUB]"


def test_the_poster_is_not_cleaned() -> None:
    assert parse(TEXT, "[PUB]").poster == "poster [PUB]"


def test_the_post_date_is_never_cleaned() -> None:
    assert parse(TEXT, "2026", ".").post_date == "10.01.2026"


def test_the_post_age_is_never_cleaned() -> None:
    text = "Sujet : S-FICTIF\nÂge du post : 3 jours, 02h00m\nGroupes : a.b.example"
    assert parse(text, "jours").post_age == "3 jours, 02h00m"


def test_the_nzblnk_values_are_never_cleaned() -> None:
    link = "nzblnk:?t=Titre-PUB-FICTIF&h=SUJET-PUB-FICTIF&g=a.b.pub&d=12.01.2026"
    result = parse(link, "PUB")
    assert (result.subject, result.title, result.groups) == (
        "SUJET-PUB-FICTIF",
        "Titre-PUB-FICTIF",
        ["alt.binaries.pub"],
    )


def test_a_subject_emptied_is_absent_and_warned() -> None:
    result = parse("Sujet : [PUB]\nGroupes : a.b.example", "[PUB]")
    assert (result.subject, result.warnings, result.emptied_fields) == (
        None,
        ["field_emptied_by_exclusions"],
        ["subject"],
    )


def test_a_release_emptied_falls_back_to_the_subject() -> None:
    result = parse("Release : [PUB]\nSujet : S-FICTIF", "[PUB]")
    assert (result.title, result.emptied_fields) == ("S-FICTIF", ["title"])


def test_an_emptied_field_covered_by_an_nzblnk_is_not_reported() -> None:
    text = "Sujet : [PUB]\nnzblnk:?t=T-FICTIF&h=H-FICTIF&g=a.b.example"
    result = parse(text, "[PUB]")
    assert (result.subject, result.warnings, result.emptied_fields) == ("H-FICTIF", [], [])


def test_no_warning_when_the_exclusions_leave_every_value() -> None:
    result = parse(TEXT, "zzz-absent")
    assert (result.warnings, result.emptied_fields) == ([], [])


def test_empty_exclusions_give_the_same_parse_as_none() -> None:
    assert parse(TEXT) == parse_source(TEXT, NOW, DEFAULT_RULES)


def test_the_password_label_still_never_reaches_a_field() -> None:
    result = parse("Sujet : S-FICTIF\nMot de passe : secret-fictif\nGroupes : a.b.example", "S")
    assert "secret-fictif" not in result.model_dump_json()


@pytest.mark.parametrize("regex", [True, False])
def test_exclusions_never_touch_a_value_without_a_match(regex: bool) -> None:
    assert parse(TEXT, ("Zz", regex)).subject == "SUJET [PUB] FICTIF"
