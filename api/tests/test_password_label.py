"""Forum password label mapped to the reference password (R3.6, ADR 0017), fictional data only."""

import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config_store import ConfigStore
from app.label_defaults import LABELS, PASSWORD_LABELS
from app.parse_settings import LabelSettings, default_labels
from app.password_label import LabelPassword, password_from_labels
from app.services import ServiceOptions
from app.settings_models import AppSettings
from tests.api_support import CSRF_HEADER, login
from tests.parse_support import labels_errors, labels_with
from tests.test_api_parse import FORUM_TEXT, Factory, FakeOcr, _png, _upload

SECRET = "MDP-FORUM-FICTIF"
PREVIEW = "/api/settings/parsing/preview"
LINK = "nzblnk:?t=Release.Fictive&h=SUJET-FICTIF-777&g=a.b.fictif&d=10.01.2026"


def found(text: str, labels: LabelSettings | None = None) -> str | None:
    return password_from_labels(text, labels).value


# --- defaults ----------------------------------------------------------------------------------


def test_the_default_password_aliases_are_the_password_labels() -> None:
    assert default_labels().fields.password == [
        "Mot de passe",
        "Mot-de-passe",
        "MDP",
        "Password",
        "Pass",
    ]


def test_the_default_aliases_are_the_builtin_dictionary_entry() -> None:
    assert tuple(default_labels().fields.password) == LABELS["password"]


@pytest.mark.parametrize("alias", ["Mot de passe", "Mot-de-passe", "MDP", "Password", "Pass"])
def test_a_password_alias_is_not_in_the_default_ignored_list(alias: str) -> None:
    assert alias not in default_labels().ignored


def test_the_default_ignored_list_keeps_the_other_labels() -> None:
    assert {"Taille", "Size", "Lien"} <= set(default_labels().ignored)


def test_the_password_field_is_optional() -> None:
    assert labels_errors(password=[]) == []


def test_the_password_field_accepts_at_most_twenty_aliases() -> None:
    assert labels_errors(password=[f"Mdp {i}" for i in range(21)]) == [
        {"loc": ("fields", "password"), "type": "too_long"}
    ]


def test_a_password_alias_cannot_be_another_field_alias() -> None:
    assert labels_errors(password=["Mot de passe", "SUJET"]) == [
        {"loc": ("fields", "password", 1), "type": "labels_duplicate"}
    ]


def test_a_password_alias_cannot_be_an_ignored_label() -> None:
    assert labels_errors(ignored=["Taille", "mdp"]) == [
        {"loc": ("ignored", 1), "type": "labels_duplicate"}
    ]


# --- extraction --------------------------------------------------------------------------------


def test_the_value_of_the_password_label_is_found() -> None:
    assert found(f"Sujet : S-FICTIF\nMot de passe : {SECRET}\nGroupes : a.b.example") == SECRET


def test_every_default_alias_is_recognised() -> None:
    assert [found(f"{alias} : x-fictif") for alias in PASSWORD_LABELS] == ["x-fictif"] * 5


def test_the_label_is_recognised_without_accents_and_case() -> None:
    assert found("MOT DE PASSE : x-fictif") == "x-fictif"


def test_a_custom_alias_is_recognised() -> None:
    assert found("Clé : x-fictif", labels_with(password=["Clé"])) == "x-fictif"


def test_an_alias_removed_from_the_password_field_is_no_longer_read() -> None:
    assert found("MDP : x-fictif", labels_with(password=["Password"])) is None


def test_the_edges_of_the_value_are_trimmed() -> None:
    assert found("Mot de passe :   \t x-fictif \t \n") == "x-fictif"


def test_the_inner_spaces_of_the_value_are_kept_as_written() -> None:
    assert found("Mot de passe : a  b   c") == "a  b   c"


def test_the_decoration_of_the_value_is_kept_as_written() -> None:
    assert found('Mot de passe : "x-fictif"') == '"x-fictif"'


def test_the_value_stops_at_the_end_of_the_line() -> None:
    assert found("Mot de passe : x-fictif\nautre ligne") == "x-fictif"


def test_the_value_on_the_line_after_the_label_is_read() -> None:
    assert found("Mot de passe :\nx-fictif\nautre ligne") == "x-fictif"


def test_the_value_stops_at_the_next_label() -> None:
    assert found("Mot de passe : x-fictif\nPosteur : poster@example.invalid") == "x-fictif"


def test_the_exclusions_are_not_applied_to_the_password() -> None:
    # `password_from_labels` takes no exclusions: the value is the text as written.
    assert found("Sujet : S\nMot de passe : [PUB]-fictif") == "[PUB]-fictif"


def test_an_inline_slash_separator_is_removed() -> None:
    assert found("Mot de passe : x-fictif / Posteur : poster@example.invalid") == "x-fictif"


def test_an_inline_pipe_separator_is_removed() -> None:
    assert found("Mot de passe : x-fictif | Posteur : poster@example.invalid") == "x-fictif"


def test_a_slash_glued_to_the_password_is_kept() -> None:
    assert found("Mot de passe : x-fictif/") == "x-fictif/"


def test_a_slash_inside_the_password_is_kept() -> None:
    assert found("Mot de passe : x / fictif") == "x / fictif"


def test_a_value_made_only_of_a_separator_gives_nothing() -> None:
    assert found("Mot de passe : / Posteur : poster@example.invalid") is None


def test_the_first_password_label_wins() -> None:
    assert found("Mot de passe : premier-fictif\nPassword : second-fictif") == "premier-fictif"


def test_a_second_label_is_not_used_when_the_first_value_is_unusable() -> None:
    text = f"Mot de passe : {'x' * 301}\nPassword : second-fictif"
    assert password_from_labels(text) == LabelPassword(invalid=True)


def test_an_empty_value_gives_nothing_and_no_warning() -> None:
    assert password_from_labels("Mot de passe :\n") == LabelPassword()


def test_a_text_without_password_label_gives_nothing() -> None:
    assert password_from_labels(FORUM_TEXT) == LabelPassword()


def test_a_value_longer_than_the_field_limit_is_invalid() -> None:
    assert password_from_labels(f"Mot de passe : {'x' * 301}") == LabelPassword(invalid=True)


def test_a_value_of_the_field_limit_is_accepted() -> None:
    assert found(f"Mot de passe : {'x' * 300}") == "x" * 300


def test_a_value_with_a_control_character_is_invalid() -> None:
    assert password_from_labels("Mot de passe : a\x07b") == LabelPassword(invalid=True)


# --- POST /api/parse (text) --------------------------------------------------------------------


def _parse(client: TestClient, csrf: dict[str, str], text: str) -> dict[str, object]:
    response = client.post("/api/parse", json={"text": text}, headers=csrf)
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


def _warnings(body: dict[str, object]) -> list[str]:
    fields = body["fields"]
    assert isinstance(fields, dict)
    warnings: list[str] = fields["warnings"]
    return warnings


def test_a_text_with_a_password_label_fills_the_reference_password(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = _parse(client, csrf, f"{FORUM_TEXT}Mot de passe : {SECRET}\n")
    assert body["reference_password"] == SECRET


def test_the_password_read_from_a_label_is_flagged_for_proofreading(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = _parse(client, csrf, f"{FORUM_TEXT}Mot de passe : {SECRET}\n")
    assert "password_from_label" in _warnings(body)


def test_the_forum_password_never_reaches_a_parsed_field(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = _parse(client, csrf, f"{FORUM_TEXT}Mot de passe : {SECRET}\n")
    assert SECRET not in json.dumps(body["fields"])


def test_a_text_without_password_label_has_no_password_and_no_warning(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = _parse(client, csrf, FORUM_TEXT)
    assert (body["reference_password"], "password_from_label" in _warnings(body)) == (None, False)


def test_an_unusable_label_value_is_dropped_with_a_warning(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = _parse(client, csrf, f"{FORUM_TEXT}Mot de passe : {'x' * 301}\n")
    assert (body["reference_password"], "password_label_invalid" in _warnings(body)) == (None, True)


def test_a_text_with_only_a_password_label_is_not_a_label_source(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = _parse(client, csrf, f"Mot de passe : {SECRET}")
    fields = body["fields"]
    assert isinstance(fields, dict)
    assert fields["source"] == "none"


def test_the_labels_saved_in_the_settings_decide_the_password_label(
    client: TestClient, csrf: dict[str, str], data_dir: Path, secret_key: str
) -> None:
    ConfigStore(data_dir, secret_key).save(
        AppSettings(labels=labels_with(password=["Clé secrète"]))
    )
    body = _parse(client, csrf, f"{FORUM_TEXT}Mot de passe : ignoré\nClé secrète : {SECRET}\n")
    assert body["reference_password"] == SECRET


def test_the_nzblnk_password_wins_over_the_label(client: TestClient, csrf: dict[str, str]) -> None:
    body = _parse(client, csrf, f"Mot de passe : {SECRET}\n{LINK}&p=pw-nzblnk-fictif")
    assert body["reference_password"] == "pw-nzblnk-fictif"


def test_no_label_warning_when_the_nzblnk_password_wins(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = _parse(client, csrf, f"Mot de passe : {SECRET}\n{LINK}&p=pw-nzblnk-fictif")
    warnings = _warnings(body)
    assert ("password_from_nzblnk" in warnings, "password_from_label" in warnings) == (True, False)


def test_the_label_is_used_when_the_nzblnk_has_no_password(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = _parse(client, csrf, f"Mot de passe : {SECRET}\n{LINK}")
    assert body["reference_password"] == SECRET


def test_the_label_is_used_when_the_nzblnk_password_is_unusable(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = _parse(client, csrf, f"Mot de passe : {SECRET}\n{LINK}&p=a&p=b")
    warnings = _warnings(body)
    assert body["reference_password"] == SECRET
    assert ("nzblnk_password_invalid" in warnings, "password_from_label" in warnings) == (
        True,
        True,
    )


# --- POST /api/parse (screenshot) --------------------------------------------------------------


def _screenshot(
    client_factory: Factory, service_options: ServiceOptions, text: str
) -> dict[str, object]:
    service_options.ocr = FakeOcr(text=text)
    client = client_factory(options=service_options)
    response = _upload(client, _png(), {CSRF_HEADER: login(client)})
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


def test_a_screenshot_with_a_password_label_fills_the_reference_password(
    client_factory: Factory, service_options: ServiceOptions
) -> None:
    body = _screenshot(client_factory, service_options, f"{FORUM_TEXT}Mot de passe : {SECRET}\n")
    assert body["reference_password"] == SECRET


def test_the_password_read_from_a_screenshot_is_flagged_for_proofreading(
    client_factory: Factory, service_options: ServiceOptions
) -> None:
    body = _screenshot(client_factory, service_options, f"{FORUM_TEXT}Mot de passe : {SECRET}\n")
    assert "password_from_label" in _warnings(body)


def test_a_screenshot_without_password_label_has_no_password(
    client_factory: Factory, service_options: ServiceOptions
) -> None:
    body = _screenshot(client_factory, service_options, FORUM_TEXT)
    assert (body["reference_password"], "password_from_label" in _warnings(body)) == (None, False)


def test_an_unusable_label_value_of_a_screenshot_is_dropped_with_a_warning(
    client_factory: Factory, service_options: ServiceOptions
) -> None:
    body = _screenshot(client_factory, service_options, f"{FORUM_TEXT}Mot de passe : {'x' * 301}\n")
    assert (body["reference_password"], "password_label_invalid" in _warnings(body)) == (None, True)


# --- preview -----------------------------------------------------------------------------------


def test_the_preview_answers_the_password_found_with_the_unsaved_labels(
    client: TestClient, csrf: dict[str, str]
) -> None:
    labels = labels_with(password=["Clé secrète"]).model_dump()
    body = {"text": f"Sujet : S\nClé secrète : {SECRET}", "labels": labels}
    response = client.post(PREVIEW, json=body, headers=csrf)
    assert response.json()["reference_password"] == SECRET


def test_the_preview_answers_no_password_when_the_label_is_not_mapped(
    client: TestClient, csrf: dict[str, str]
) -> None:
    labels = labels_with(password=["Clé secrète"]).model_dump()
    body = {"text": f"Sujet : S\nMot de passe : {SECRET}", "labels": labels}
    response = client.post(PREVIEW, json=body, headers=csrf)
    assert response.json()["reference_password"] is None


def test_the_preview_flags_the_password_read_from_a_label(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = {"text": f"Sujet : S\nMot de passe : {SECRET}"}
    fields = client.post(PREVIEW, json=body, headers=csrf).json()["fields"]
    assert "password_from_label" in fields["warnings"]


# --- privacy -----------------------------------------------------------------------------------


def test_the_password_label_value_is_never_logged(
    client: TestClient, csrf: dict[str, str], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        _parse(client, csrf, f"{FORUM_TEXT}Mot de passe : {SECRET}\n")
        client.post(PREVIEW, json={"text": f"Mot de passe : {SECRET}"}, headers=csrf)
    assert SECRET not in caplog.text


def test_the_password_of_a_screenshot_is_never_logged(
    client_factory: Factory, service_options: ServiceOptions, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        _screenshot(client_factory, service_options, f"{FORUM_TEXT}Mot de passe : {SECRET}\n")
    assert SECRET not in caplog.text


def test_the_nzblnk_password_of_a_screenshot_wins_over_the_label(
    client_factory: Factory, service_options: ServiceOptions
) -> None:
    text = f"Mot de passe : {SECRET}\n{LINK}&p=pw-nzblnk-fictif\n"
    body = _screenshot(client_factory, service_options, text)
    warnings = _warnings(body)
    assert (body["reference_password"], "password_from_label" in warnings) == (
        "pw-nzblnk-fictif",
        False,
    )
