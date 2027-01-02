"""Alias priority of the forum labels (R3.20): the alias highest in a field's list wins."""

from datetime import UTC, datetime

from app.categories import DEFAULT_RULES
from app.label_defaults import LABELS
from app.parser import parse_source
from app.password_label import password_from_labels
from app.schemas import ParsedFields
from tests.parse_support import labels_with

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


def parse(text: str, **fields: list[str]) -> ParsedFields:
    return parse_source(text, NOW, DEFAULT_RULES, labels_with(**fields))


# --- the display title is a Release alias ------------------------------------------------------


def test_the_default_release_aliases_end_with_title_and_titre() -> None:
    assert LABELS["release"] == ("Release", "Nom de la release", "Title", "Titre")


def test_there_is_no_separate_title_field() -> None:
    assert "titre" not in LABELS
    assert "display_title" not in ParsedFields.model_fields


def test_release_wins_over_titre_when_titre_is_first_in_the_text() -> None:
    result = parse("Titre : Titre fictif\nRelease : Release.Fictive\nSujet : S-FICTIF")
    assert result.title == "Release.Fictive"


def test_release_wins_over_titre_when_titre_is_last_in_the_text() -> None:
    result = parse("Sujet : S-FICTIF\nRelease : Release.Fictive\nTitre : Titre fictif")
    assert result.title == "Release.Fictive"


def test_titre_alone_fills_the_release() -> None:
    assert parse("Titre : Titre fictif\nSujet : S-FICTIF").title == "Titre fictif"


def test_the_order_of_the_aliases_decides_between_title_and_titre() -> None:
    text = "Titre : Valeur titre\nTitle : Valeur title\nSujet : S-FICTIF"
    assert parse(text).title == "Valeur title"


# --- priority of any field ---------------------------------------------------------------------


def test_the_alias_first_in_the_list_wins_for_another_field() -> None:
    text = "Uploader : second@example.invalid\nPosteur : first@example.invalid"
    assert parse(text).poster == "first@example.invalid"


def test_a_reordered_list_changes_the_winner() -> None:
    text = "Posteur : first@example.invalid\nUploader : second@example.invalid"
    assert parse(text, poster=["Uploader", "Posteur"]).poster == "second@example.invalid"


def test_the_priority_applies_to_the_date() -> None:
    text = "Date : 11.01.2026\nDate du post : 10.01.2026"
    assert parse(text).post_date == "10.01.2026"


def test_the_priority_applies_to_the_groups() -> None:
    text = "Group : a.b.low\nGroupe(s) : a.b.high\n"
    assert parse(text).groups == ["alt.binaries.high"]


def test_the_groups_of_a_lower_alias_are_not_merged() -> None:
    text = "Groupe(s) : a.b.high\nGroup : a.b.low\n"
    assert parse(text).groups == ["alt.binaries.high"]


def test_the_orphan_group_lines_follow_the_winning_groups_label() -> None:
    text = (
        "Sujet : S-FICTIF\n"
        "alt.binaries.orphan\n"
        "Groupe(s) : alt.binaries.example\n"
        "Group : alt.binaries.low\n"
    )
    assert parse(text).groups == ["alt.binaries.orphan", "alt.binaries.example"]


def test_the_priority_applies_to_the_password_label() -> None:
    labels = labels_with(password=["Mot de passe", "Pass"])
    assert password_from_labels("Pass : bas\nMot de passe : haut", labels).value == "haut"


# --- within one alias --------------------------------------------------------------------------


def test_within_one_alias_the_first_occurrence_wins() -> None:
    text = "Sujet : PREMIER\nSujet : SECOND"
    assert parse(text).subject == "PREMIER"


def test_within_one_alias_an_empty_occurrence_is_passed_over() -> None:
    assert parse("Sujet :\nRelease : R.Fictive\nSujet : SECOND").subject == "SECOND"


def test_an_empty_higher_alias_gives_way_to_a_filled_lower_one() -> None:
    assert parse("Release :\nTitre : Titre fictif\nSujet : S-FICTIF").title == "Titre fictif"


# --- a lower alias is still a label ------------------------------------------------------------


def test_the_value_of_a_lower_alias_does_not_leak_into_the_previous_field() -> None:
    result = parse("Posteur : poster@example.invalid\nTitre : Titre fictif\nRelease : R.Fictive")
    assert result.poster == "poster@example.invalid"


def test_the_value_of_a_lower_alias_stops_at_the_next_label() -> None:
    result = parse("Release : R.Fictive\nTitre : Titre fictif\nPosteur : poster@example.invalid")
    assert (result.title, result.poster) == ("R.Fictive", "poster@example.invalid")
