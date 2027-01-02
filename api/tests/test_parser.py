"""Unit tests for the common forum/OCR parser. All data is synthetic."""

from datetime import UTC, datetime

from app.categories import DEFAULT_RULES
from app.parser import LABELS, parse_source
from app.schemas import ParsedFields

NOW = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)

INLINE_EXAMPLE = (
    "Titre : La Fable Lunaire (œuvre fictive) / Release : La-Fable-Lunaire.S00E00.FICTIF.WEB.H265-EXEMPLE"
    " / Nom à chercher dans les groupes : SUJET-FICTIF-EXEMPLE-000 / Catégorie : Séries fictives"
    " / Langues : FR fictif, EN fictif / Posteur : poster@example.invalid / Âge du post : 3 jours, 02h00m"
    " / Groupe(s) : alt.binaries.example\nalt.binaries.example.series\n"
)

MULTILINE_UNACCENTED = """Titre :
La Fable Lunaire (oeuvre fictive)
Release :
La-Fable-Lunaire.S00E00.FICTIF.WEB.H265-EXEMPLE
Nom a chercher dans les groupes :
SUJET-FICTIF-EXEMPLE-000
Categorie :
Series fictives
Langues :
FR fictif, EN fictif
Posteur :
poster@example.invalid
Age du post :
3 jours, 02h00m
Groupe(s) :
alt.binaries.example
alt.binaries.example.series
"""


def parse(text: str) -> ParsedFields:
    return parse_source(text, NOW, DEFAULT_RULES)


def test_full_inline_example() -> None:
    result = parse(INLINE_EXAMPLE)
    assert result.subject == "SUJET-FICTIF-EXEMPLE-000"
    assert result.title == "La-Fable-Lunaire.S00E00.FICTIF.WEB.H265-EXEMPLE"
    assert result.groups == ["alt.binaries.example", "alt.binaries.example.series"]
    assert result.poster == "poster@example.invalid"
    assert result.post_age == "3 jours, 02h00m"
    assert result.category_target == "sonarr"
    assert result.languages == "FR fictif, EN fictif"
    assert result.source == "labels"
    assert result.warnings == ["post_time_from_age"]  # the age also yields a time (R4.7)


def test_full_example_deduces_post_day_from_age() -> None:
    # 2026-01-15 12:00 UTC minus 3 days 2 hours = 2026-01-12 10:00 UTC.
    assert parse(INLINE_EXAMPLE).post_date == "12.01.2026"


def test_forum_age_is_converted_to_post_day() -> None:
    assert parse("Âge du post : 41 jours, 07h00m").post_date == "05.12.2025"


def test_date_label_wins_over_age() -> None:
    result = parse("Âge du post : 41 jours, 07h00m\nDate : 10.01.2026")
    assert result.post_date == "10.01.2026"


def test_nzblnk_date_wins_over_labels() -> None:
    result = parse("Âge du post : 41 jours\nnzblnk:?t=T-FICTIF&h=H-FICTIF&d=11.01.2026")
    assert result.post_date == "11.01.2026"


def test_multiline_unaccented_variant_matches_inline() -> None:
    assert parse(MULTILINE_UNACCENTED) == parse(INLINE_EXAMPLE).model_copy(
        update={"category_label": "Series fictives"}
    )


def test_titre_alone_fills_the_release() -> None:
    result = parse("Titre : Titre affiché fictif\nNom à chercher dans les groupes : SUJET-FICTIF")
    assert result.title == "Titre affiché fictif"


def test_title_alone_fills_the_release() -> None:
    assert parse("Title : Fictive.Release\nSujet : SUJET-FICTIF").title == "Fictive.Release"


def test_title_defaults_to_subject() -> None:
    result = parse("Nom à chercher dans les groupes : SUJET-FICTIF\nGroupe(s) : a.b.example")
    assert result.title == "SUJET-FICTIF"


def test_missing_values_stay_unresolved() -> None:
    result = parse("Release : La-Fable-Lunaire.FICTIF")
    assert result.subject is None
    assert result.groups == []
    assert result.category_target is None


def test_text_without_labels_yields_nothing() -> None:
    result = parse("Un message fictif sans aucun libellé reconnu.")
    assert result.source == "none"
    assert result.subject is None and result.title is None


def test_short_group_prefix_is_expanded() -> None:
    assert parse("Groupe(s) : a.b.example").groups == ["alt.binaries.example"]


def test_multiline_groups_are_deduped_until_next_label() -> None:
    text = "Groupe(s) : a.b.example\nalt.binaries.example\na.b.example.series\nPosteur : poster@example.invalid"
    result = parse(text)
    assert result.groups == ["alt.binaries.example", "alt.binaries.example.series"]
    assert result.poster == "poster@example.invalid"


def test_label_with_ocr_spacing_in_groupe_s() -> None:
    assert parse("Groupe (s) : a.b.example").groups == ["alt.binaries.example"]


def test_ocr_damaged_accents_in_labels() -> None:
    result = parse("Nom à chercher dans lés groupès : SUJET-FICTIF\nÀge du post : 2 jours")
    assert result.subject == "SUJET-FICTIF"
    assert result.post_age == "2 jours"


def test_a_value_stops_at_a_tab() -> None:
    result = parse("Release :\tRelease.Fictive.2026\tTaille : 2 Go")
    assert result.title == "Release.Fictive.2026"


def test_a_value_in_the_cell_after_empty_tab_cells_is_found() -> None:
    result = parse("Release :\t\t\tRelease.Fictive.2026")
    assert result.title == "Release.Fictive.2026"


def test_a_tab_separated_value_raises_no_invalid_field_warning() -> None:
    result = parse("Release :\tRelease.Fictive.2026\tTaille : 2 Go")
    assert "field_invalid" not in result.warnings


def test_tab_separated_groups_are_all_kept() -> None:
    result = parse("Groupe(s) :\talt.binaries.example\ta.b.fictif")
    assert result.groups == ["alt.binaries.example", "alt.binaries.fictif"]


def test_copy_icon_artifacts_are_trimmed() -> None:
    text = "Nom à chercher dans les groupes : ⧉ SUJET-FICTIF-EXEMPLE-000 📋\nGroupe(s) : 📋alt.binaries.example"
    result = parse(text)
    assert result.subject == "SUJET-FICTIF-EXEMPLE-000"
    assert result.groups == ["alt.binaries.example"]


def test_brackets_inside_subject_are_kept() -> None:
    result = parse("Nom à chercher dans les groupes : [01/10] SUJET-FICTIF (vol.1)")
    assert result.subject == "[01/10] SUJET-FICTIF (vol.1)"


def test_movies_category_maps_to_radarr() -> None:
    assert parse("Catégorie : Films fictifs").category_target == "radarr"


def test_unknown_category_is_left_for_the_user() -> None:
    result = parse("Catégorie : Documentaires fictifs")
    assert result.category_target is None
    assert result.category_label == "Documentaires fictifs"
    assert "category_unresolved" in result.warnings


def test_invalid_age_is_kept_raw_with_warning() -> None:
    result = parse("Âge du post : bientôt")
    assert result.post_age == "bientôt"
    assert result.post_date is None
    assert "post_age_invalid" in result.warnings


def test_invalid_date_is_dropped_with_warning() -> None:
    result = parse("Date : 31.02.2026")
    assert result.post_date is None
    assert "post_date_invalid" in result.warnings


def test_future_date_is_dropped_with_warning() -> None:
    result = parse("Date : 20.01.2026")
    assert result.post_date is None
    assert "post_date_in_future" in result.warnings


def test_valid_date_is_extracted() -> None:
    assert parse("Date : 12.01.2026 21:30").post_date == "12.01.2026"


def test_invalid_group_tokens_are_reported() -> None:
    result = parse("Groupe(s) : alt.binaries.example n'importe quoi")
    assert result.groups == ["alt.binaries.example"]
    assert "groups_partially_invalid" in result.warnings


def test_nzblnk_takes_priority_over_labels() -> None:
    text = (
        INLINE_EXAMPLE
        + "\nnzblnk:?t=Titre-NZBLNK-FICTIF&h=SUJET-NZBLNK-FICTIF&g=a.b.other&d=12.01.2026"
    )
    result = parse(text)
    assert result.source == "nzblnk"
    assert result.subject == "SUJET-NZBLNK-FICTIF"
    assert result.title == "Titre-NZBLNK-FICTIF"
    assert result.groups == ["alt.binaries.other"]
    assert result.post_date == "12.01.2026"


def test_nzblnk_keeps_label_fields_it_does_not_carry() -> None:
    text = INLINE_EXAMPLE + "\nnzblnk:?t=T-FICTIF&h=H-FICTIF"
    result = parse(text)
    assert result.groups == ["alt.binaries.example", "alt.binaries.example.series"]
    assert result.category_target == "sonarr"


def test_malformed_nzblnk_falls_back_to_labels() -> None:
    result = parse(INLINE_EXAMPLE + "\nnzblnk:?h=SANS-TITRE")
    assert result.source == "labels"
    assert result.subject == "SUJET-FICTIF-EXEMPLE-000"
    assert "nzblnk_invalid" in result.warnings


def test_parser_never_outputs_forum_password() -> None:
    text = (
        "Nom à chercher dans les groupes : SUJET-FICTIF / Mot de passe : MDP-FICTIF-123"
        " / Posteur : poster@example.invalid\nPassword: MDP-FICTIF-456\n"
        "nzblnk:?t=T-FICTIF&h=SUJET-FICTIF&p=MDP-FICTIF-789"
    )
    dumped = parse(text).model_dump_json()
    assert "MDP-FICTIF" not in dumped


def test_password_label_ends_previous_value() -> None:
    result = parse("Posteur : poster@example.invalid / Mot de passe : MDP-FICTIF")
    assert result.poster == "poster@example.invalid"


def test_parsed_fields_model_has_no_password_field() -> None:
    assert not any("password" in name for name in ParsedFields.model_fields)


def test_labels_dictionary_exposes_canonical_keys() -> None:
    assert {
        "release",
        "subject",
        "category",
        "languages",
        "poster",
        "post_age",
        "groups",
    } <= set(LABELS)


def test_overlong_value_is_left_unresolved() -> None:
    result = parse("Nom à chercher dans les groupes : " + "x" * 301)
    assert result.subject is None
    assert "field_invalid" in result.warnings


def test_label_word_inside_value_is_not_a_label() -> None:
    result = parse("Nom à chercher dans les groupes : SUJET.Date-FICTIF")
    assert result.subject == "SUJET.Date-FICTIF"


# R3.9: OCR emits the first group line without its label, just before « Groupes : ».
OCR_ORPHAN_GROUP = (
    "Nom a chercher dans les groupes : SUJET-FICTIF-EXEMPLE-000\n"
    "Age du post : 3 jours, 02h00m\n"
    "alt.binaries.example\n"
    "Groupes : alt.binaries.example.series\n"
)


def test_orphan_group_line_before_label_is_attached_first() -> None:
    assert parse(OCR_ORPHAN_GROUP).groups == ["alt.binaries.example", "alt.binaries.example.series"]


def test_orphan_group_line_does_not_change_previous_field() -> None:
    assert parse(OCR_ORPHAN_GROUP).post_age == "3 jours, 02h00m"


def test_orphan_group_line_with_copy_artifacts_is_attached() -> None:
    text = (
        "Age du post : 3 jours\n_ alt.binaries.example ⧉\nGroupes : _\nalt.binaries.example.series"
    )
    assert parse(text).groups == ["alt.binaries.example", "alt.binaries.example.series"]


def test_line_with_a_non_group_token_is_not_attached() -> None:
    text = "Age du post : 3 jours\nalt.binaries.example voir aussi\nGroupes : alt.binaries.other"
    assert parse(text).groups == ["alt.binaries.other"]


def test_first_line_of_previous_field_is_never_taken_as_group() -> None:
    text = "Release : alt.binaries.example\nGroupes : alt.binaries.other"
    result = parse(text)
    assert result.groups == ["alt.binaries.other"]
    assert result.title == "alt.binaries.example"


def test_orphan_lines_after_ignored_label_are_not_attached() -> None:
    text = "Mot de passe : secret-fictif\nalt.binaries.example\nGroupes : alt.binaries.other"
    assert parse(text).groups == ["alt.binaries.other"]


def test_only_lines_directly_before_the_label_are_attached() -> None:
    text = (
        "Age du post : 3 jours\nalt.binaries.far\nune phrase quelconque\n"
        "alt.binaries.near\nGroupes : alt.binaries.other"
    )
    assert parse(text).groups == ["alt.binaries.near", "alt.binaries.other"]


def test_group_lines_without_groups_label_are_ignored() -> None:
    assert parse("Age du post : 3 jours\nalt.binaries.example\n").groups == []


# R3.2: OCR may glue the words of a label together.
def test_label_with_glued_words_is_recognized() -> None:
    result = parse(
        "Nom a chercher dansles groupes: SUJET-FICTIF-EXEMPLE-000\nGroupes : a.b.example"
    )
    assert result.subject == "SUJET-FICTIF-EXEMPLE-000"


def test_glued_subject_label_does_not_become_groups_label() -> None:
    result = parse(
        "Nom a chercher dansles groupes: SUJET-FICTIF-EXEMPLE-000\nGroupes : a.b.example"
    )
    assert result.groups == ["alt.binaries.example"]


# R3.11: OCR confuses I with l, and 0 with O / o.
def test_subject_with_lowercase_l_is_flagged() -> None:
    from app.parser import flag_ocr_ambiguities

    fields = flag_ocr_ambiguities(parse("Nom a chercher : k93lFictif\nGroupes : a.b.x"))
    assert "subject_ambiguous_characters" in fields.warnings


def test_subject_with_uppercase_i_is_flagged() -> None:
    from app.parser import flag_ocr_ambiguities

    fields = flag_ocr_ambiguities(parse("Nom a chercher : k93IFictif\nGroupes : a.b.x"))
    assert "subject_ambiguous_characters" in fields.warnings


def test_subject_with_digit_one_only_is_not_flagged() -> None:
    from app.parser import flag_ocr_ambiguities

    fields = flag_ocr_ambiguities(parse("Nom a chercher : K93X1Y\nGroupes : a.b.x"))
    assert "subject_ambiguous_characters" not in fields.warnings


def test_subject_with_zero_is_flagged() -> None:
    from app.parser import flag_ocr_ambiguities

    fields = flag_ocr_ambiguities(parse("Nom a chercher : K930XY\nGroupes : a.b.x"))
    assert "subject_ambiguous_characters" in fields.warnings


def test_subject_with_uppercase_o_is_flagged() -> None:
    from app.parser import flag_ocr_ambiguities

    fields = flag_ocr_ambiguities(parse("Nom a chercher : K93OXY\nGroupes : a.b.x"))
    assert "subject_ambiguous_characters" in fields.warnings


def test_subject_with_lowercase_o_is_flagged() -> None:
    from app.parser import flag_ocr_ambiguities

    fields = flag_ocr_ambiguities(parse("Nom a chercher : K93oXY\nGroupes : a.b.x"))
    assert "subject_ambiguous_characters" in fields.warnings


def test_pasted_text_is_never_flagged() -> None:
    assert "subject_ambiguous_characters" not in parse("Nom a chercher : k93lFictif").warnings


AGE_TIMESTAMP = 1768212000  # 2026-01-12 10:00 UTC = NOW - 3 days 2 hours


def test_age_gives_a_post_timestamp() -> None:
    assert parse("Âge du post : 3 jours, 02h00m").post_timestamp == AGE_TIMESTAMP


def test_age_timestamp_comes_with_the_estimate_warning() -> None:
    assert "post_time_from_age" in parse("Âge du post : 3 jours, 02h00m").warnings


def test_age_timestamp_is_rounded_down_to_the_minute() -> None:
    now = datetime(2026, 1, 15, 12, 0, 45, tzinfo=UTC)
    result = parse_source("Âge du post : 3 jours, 02h00m", now, DEFAULT_RULES)
    assert result.post_timestamp == AGE_TIMESTAMP


def test_no_age_means_no_timestamp_and_no_warning() -> None:
    result = parse("Date : 10.01.2026")
    assert result.post_timestamp is None
    assert "post_time_from_age" not in result.warnings


def test_date_label_with_time_gives_post_time() -> None:
    result = parse("Date du post : 10.01.2026 14:35")
    assert (result.post_date, result.post_time) == ("10.01.2026", "14:35")


def test_date_label_with_time_gives_no_timestamp() -> None:
    assert parse("Date du post : 10.01.2026 14:35").post_timestamp is None


def test_date_label_without_time_has_no_post_time() -> None:
    assert parse("Date du post : 10.01.2026").post_time is None


def test_date_label_time_wins_over_age() -> None:
    result = parse("Âge du post : 3 jours, 02h00m\nDate du post : 12.01.2026 08:15")
    assert (result.post_time, result.post_timestamp) == ("08:15", None)
    assert "post_time_from_age" not in result.warnings


def test_nzblnk_unix_date_gives_exact_timestamp_without_warning() -> None:
    result = parse("nzblnk:?t=T-FICTIF&h=H-FICTIF&d=1768046455")
    assert result.post_timestamp == 1768046455
    assert "post_time_from_age" not in result.warnings


def test_nzblnk_unix_date_fills_the_post_day() -> None:
    assert parse("nzblnk:?t=T-FICTIF&h=H-FICTIF&d=1768046400").post_date == "10.01.2026"


def test_nzblnk_unix_date_wins_over_label_time_and_age() -> None:
    text = "Âge du post : 3 jours\nDate : 12.01.2026 08:15\nnzblnk:?t=T&h=H&d=1768046400"
    result = parse(text)
    assert (result.post_timestamp, result.post_time) == (1768046400, None)
    assert "post_time_from_age" not in result.warnings


def test_label_day_without_time_keeps_its_day_and_takes_the_age_time() -> None:
    result = parse("Âge du post : 3 jours, 02h00m\nDate : 12.01.2026")
    assert (result.post_date, result.post_timestamp) == ("12.01.2026", AGE_TIMESTAMP)
    assert "post_time_from_age" in result.warnings


def test_age_timestamp_is_dropped_when_label_day_is_over_a_day_away() -> None:
    result = parse("Âge du post : 3 jours, 02h00m\nDate : 05.01.2026")
    assert (result.post_date, result.post_timestamp) == ("05.01.2026", None)
    assert "post_time_from_age" not in result.warnings


def test_nzblnk_unix_date_in_the_future_gives_no_timestamp() -> None:
    result = parse("nzblnk:?t=T-FICTIF&h=H-FICTIF&d=4070908800")
    assert result.post_timestamp is None
    assert "post_date_in_future" in result.warnings


def test_subject_with_lowercase_i_is_flagged() -> None:
    from app.parser import flag_ocr_ambiguities

    fields = flag_ocr_ambiguities(parse("Nom a chercher : K93iXY\nGroupes : a.b.x"))
    assert "subject_ambiguous_characters" in fields.warnings


def test_subject_with_uppercase_l_is_flagged() -> None:
    from app.parser import flag_ocr_ambiguities

    fields = flag_ocr_ambiguities(parse("Nom a chercher : K93LXY\nGroupes : a.b.x"))
    assert "subject_ambiguous_characters" in fields.warnings


def test_a_repeated_label_keeps_its_first_occurrence() -> None:
    text = (
        "Release : PREMIERE-RELEASE-FICTIVE\n"
        "Nom à chercher dans les groupes : SUJET-FICTIF-000\n"
        "Release : SECONDE-RELEASE-FICTIVE\n"
    )
    assert parse(text).title == "PREMIERE-RELEASE-FICTIVE"


# --- date label with seconds and an explicit zone (R4.2, R4.3, R4.7) ----------------------------

LATER = datetime(2027, 1, 2, 12, 0, tzinfo=UTC)


def parse_later(text: str) -> ParsedFields:
    return parse_source(text, LATER, DEFAULT_RULES)


EXACT = 1_798_525_020  # 29.12.2026 06:17:00 UTC


def test_a_date_label_with_seconds_and_utc_gives_an_exact_timestamp() -> None:
    result = parse_later("Date du post : 29.12.2026 06:17:00 UTC")
    assert result.post_timestamp == EXACT


def test_a_date_label_with_seconds_and_utc_fills_the_utc_post_day() -> None:
    result = parse_later("Date du post : 29.12.2026 06:17:00 UTC")
    assert (result.post_date, result.post_time) == ("29.12.2026", None)


def test_a_date_label_with_an_explicit_zone_has_no_warning() -> None:
    result = parse_later("Date du post : 29.12.2026 06:17:00 UTC")
    assert result.warnings == []


def test_each_zone_form_gives_the_same_instant() -> None:
    forms = ["UTC", "GMT", "Z", "+00:00", "+0000", "-00:00", "utc", "+02:00"]
    stamps = [
        parse_later(f"Date du post : 29.12.2026 06:17:00 {zone}").post_timestamp for zone in forms
    ]
    assert stamps == [EXACT] * 7 + [EXACT - 2 * 3600]


def test_an_offset_can_change_the_utc_day() -> None:
    result = parse_later("Date du post : 30.12.2026 01:30:00 +02:00")  # 29.12 23:30 UTC
    assert (result.post_date, result.post_timestamp) == ("29.12.2026", 1_798_587_000)


def test_seconds_without_a_zone_stay_a_wall_clock_time() -> None:
    result = parse_later("Date du post : 29.12.2026 06:17:45")
    assert (result.post_time, result.post_timestamp) == ("06:17", None)


def test_a_date_label_with_a_zone_wins_over_the_age() -> None:
    result = parse_later("Âge du post : 3 jours, 02h00m\nDate du post : 29.12.2026 06:17:00 UTC")
    assert result.post_timestamp == EXACT
    assert "post_time_from_age" not in result.warnings


def test_the_slash_and_iso_dates_take_seconds_and_a_zone() -> None:
    slash = parse_later("Date du post : 29/12/2026 06:17:00 UTC")
    iso = parse_later("Date du post : 2026-12-29 06:17:00 UTC")
    assert (slash.post_timestamp, iso.post_timestamp) == (EXACT, EXACT)


def test_an_invalid_time_is_a_date_warning() -> None:
    result = parse_later("Date du post : 29.12.2026 25:00:00 UTC")
    assert (result.post_date, result.post_timestamp) == (None, None)
    assert "post_date_invalid" in result.warnings


def test_an_invalid_offset_is_a_date_warning() -> None:
    result = parse_later("Date du post : 29.12.2026 06:17:00 +25:00")
    assert result.post_timestamp is None
    assert "post_date_invalid" in result.warnings


def test_an_instant_in_the_future_is_dropped_with_a_warning() -> None:
    result = parse_later("Date du post : 02.01.2027 15:00:00 UTC")
    assert (result.post_date, result.post_timestamp) == (None, None)
    assert "post_date_in_future" in result.warnings


def test_an_nzblnk_timestamp_wins_over_a_date_label_with_a_zone() -> None:
    result = parse_later(
        "Date du post : 29.12.2026 06:17:00 UTC\nnzblnk:?t=T-FICTIF&h=H-FICTIF&d=1798525100"
    )
    assert result.post_timestamp == 1_798_525_100


def test_an_nzblnk_day_of_another_day_drops_the_instant_of_the_label() -> None:
    result = parse_later(
        "Date du post : 29.12.2026 06:17:00 UTC\nnzblnk:?t=T-FICTIF&h=H-FICTIF&d=30.12.2026"
    )
    assert (result.post_date, result.post_timestamp) == ("30.12.2026", None)


def test_ocr_text_with_spaces_around_the_colons_is_read_the_same() -> None:
    result = parse_later("Date du post : 29.12.2026 06 : 17 : 00 UTC")
    assert result.post_timestamp == EXACT
