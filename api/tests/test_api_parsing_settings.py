"""Settings `labels` and `exclusions` (ADRs 0016, 0017) and the parsing preview route."""

import logging
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config_store import ConfigStore
from app.parse_settings import default_labels
from tests.db_support import raw_execute, raw_query

PREVIEW = "/api/settings/parsing/preview"
TEXT = (
    "Fichier : SUJET [PUB] FICTIF\n"
    "Release : T-FICTIF.WEB\n"
    "Salons : a.b.example\n"
    "Date du post : 10.01.2026\n"
    "Mot de passe : secret-fictif\n"
)
LABELS: dict[str, Any] = {
    "fields": {
        **default_labels().fields.model_dump(),
        "subject": ["Fichier"],
        "groups": ["Salons"],
    },
    "ignored": default_labels().ignored,
}
SENTINEL = "TEXTE-SENTINELLE-FICTIF"


def put(client: TestClient, csrf: dict[str, str], body: dict[str, Any]) -> Any:
    return client.put("/api/settings", json=body, headers=csrf)


def error_locs(response: Any) -> list[tuple[list[Any], str]]:
    return [(d["loc"], d["type"]) for d in response.json()["error"]["details"]]


# --- the settings ------------------------------------------------------------------------------


def test_the_labels_default_to_the_builtin_ones(client: TestClient, csrf: dict[str, str]) -> None:
    assert client.get("/api/settings").json()["labels"] == default_labels().model_dump()


def test_the_exclusions_default_to_an_empty_list(client: TestClient, csrf: dict[str, str]) -> None:
    assert client.get("/api/settings").json()["exclusions"] == {"entries": []}


def test_a_database_without_the_sections_reads_the_defaults(
    client: TestClient, csrf: dict[str, str], data_dir: Path
) -> None:
    put(client, csrf, {"labels": LABELS, "exclusions": {"entries": [{"pattern": "x"}]}})
    raw_execute(data_dir, "DELETE FROM app_settings WHERE section IN ('labels', 'exclusions')")
    body = client.get("/api/settings").json()
    assert (body["labels"], body["exclusions"]) == (default_labels().model_dump(), {"entries": []})


def test_saved_labels_are_returned_and_stored(
    client: TestClient, csrf: dict[str, str], data_dir: Path, secret_key: str
) -> None:
    response = put(client, csrf, {"labels": LABELS})
    assert response.status_code == 200
    assert response.json()["labels"]["fields"]["subject"] == ["Fichier"]
    assert ConfigStore(data_dir, secret_key).load().labels.fields.groups == ["Salons"]


def test_saved_exclusions_are_returned_with_their_order(
    client: TestClient, csrf: dict[str, str]
) -> None:
    entries = [{"pattern": "[PUB]", "regex": False}, {"pattern": r"\d+", "regex": True}]
    assert put(client, csrf, {"exclusions": {"entries": entries}}).json()["exclusions"] == {
        "entries": entries
    }


def test_an_update_of_another_section_keeps_the_labels(
    client: TestClient, csrf: dict[str, str]
) -> None:
    put(client, csrf, {"labels": LABELS})
    body = put(client, csrf, {"queue": {"history_days": 5}}).json()
    assert body["labels"]["fields"]["subject"] == ["Fichier"]


def test_invalid_labels_are_a_422_located_on_the_alias(
    client: TestClient, csrf: dict[str, str]
) -> None:
    bad = {**LABELS, "fields": {**LABELS["fields"], "poster": ["Posteur", "a:b"]}}
    response = put(client, csrf, {"labels": bad})
    assert (response.status_code, error_locs(response)) == (
        422,
        [(["body", "labels", "fields", "poster", 1], "labels_separator")],
    )


def test_a_missing_required_label_is_a_422_located_on_the_field(
    client: TestClient, csrf: dict[str, str]
) -> None:
    bad = {**LABELS, "fields": {**LABELS["fields"], "subject": []}}
    assert error_locs(put(client, csrf, {"labels": bad})) == [
        (["body", "labels", "fields", "subject"], "labels_required")
    ]


def test_a_duplicate_label_is_a_422_located_on_the_second_alias(
    client: TestClient, csrf: dict[str, str]
) -> None:
    bad = {**LABELS, "ignored": ["Taille", "FICHIER"]}
    assert error_locs(put(client, csrf, {"labels": bad})) == [
        (["body", "labels", "ignored", 1], "labels_duplicate")
    ]


def test_labels_without_the_fields_are_refused(client: TestClient, csrf: dict[str, str]) -> None:
    response = put(client, csrf, {"labels": {"ignored": ["Taille"]}})
    assert error_locs(response) == [(["body", "labels", "fields"], "missing")]


def test_an_invalid_exclusion_is_a_422_located_on_the_pattern(
    client: TestClient, csrf: dict[str, str]
) -> None:
    entries = [{"pattern": "ok"}, {"pattern": "(", "regex": True}]
    assert error_locs(put(client, csrf, {"exclusions": {"entries": entries}})) == [
        (["body", "exclusions", "entries", 1, "pattern"], "exclusion_invalid_regex")
    ]


def test_an_exclusion_matching_the_empty_text_is_a_422(
    client: TestClient, csrf: dict[str, str]
) -> None:
    entries = [{"pattern": "x*", "regex": True}]
    assert error_locs(put(client, csrf, {"exclusions": {"entries": entries}})) == [
        (["body", "exclusions", "entries", 0, "pattern"], "exclusion_empty_match")
    ]


def test_a_422_changes_nothing_and_never_echoes_a_value(
    client: TestClient, csrf: dict[str, str]
) -> None:
    before = client.get("/api/settings").json()
    entries = [{"pattern": "PATTERN-SENTINELLE-FICTIF(", "regex": True}]
    response = put(client, csrf, {"exclusions": {"entries": entries}})
    assert ("PATTERN-SENTINELLE" not in response.text, client.get("/api/settings").json()) == (
        True,
        before,
    )


# --- the saved settings drive POST /api/parse --------------------------------------------------


def test_the_saved_labels_drive_the_text_parse(client: TestClient, csrf: dict[str, str]) -> None:
    put(client, csrf, {"labels": LABELS})
    fields = client.post("/api/parse", json={"text": TEXT}, headers=csrf).json()["fields"]
    assert (fields["subject"], fields["groups"]) == ("SUJET [PUB] FICTIF", ["alt.binaries.example"])


def test_the_default_labels_no_longer_apply_once_replaced(
    client: TestClient, csrf: dict[str, str]
) -> None:
    put(client, csrf, {"labels": LABELS})
    text = "Sujet : S-FICTIF\nGroupes : a.b.example"
    fields = client.post("/api/parse", json={"text": text}, headers=csrf).json()["fields"]
    assert (fields["subject"], fields["groups"]) == (None, [])


def test_the_saved_exclusions_drive_the_text_parse(
    client: TestClient, csrf: dict[str, str]
) -> None:
    put(client, csrf, {"labels": LABELS, "exclusions": {"entries": [{"pattern": "[pub]"}]}})
    fields = client.post("/api/parse", json={"text": TEXT}, headers=csrf).json()["fields"]
    assert fields["subject"] == "SUJET FICTIF"


# --- the preview -------------------------------------------------------------------------------


def test_the_preview_uses_the_saved_values_when_none_are_given(
    client: TestClient, csrf: dict[str, str]
) -> None:
    put(client, csrf, {"labels": LABELS, "exclusions": {"entries": [{"pattern": "[PUB]"}]}})
    response = client.post(PREVIEW, json={"text": TEXT}, headers=csrf)
    assert response.json()["fields"]["subject"] == "SUJET FICTIF"


def test_the_preview_uses_the_unsaved_labels(client: TestClient, csrf: dict[str, str]) -> None:
    response = client.post(PREVIEW, json={"text": TEXT, "labels": LABELS}, headers=csrf)
    assert response.json()["fields"]["subject"] == "SUJET [PUB] FICTIF"


def test_the_preview_follows_the_unsaved_alias_order(
    client: TestClient, csrf: dict[str, str]
) -> None:
    text = "Release : R-HAUT\nTitle : R-BAS\nFichier : S-FICTIF\nSalons : a.b.example\n"
    reordered = {**LABELS["fields"], "release": ["Title", "Release"]}
    body = {"text": text, "labels": {**LABELS, "fields": reordered}}
    assert client.post(PREVIEW, json=body, headers=csrf).json()["fields"]["title"] == "R-BAS"
    body = {"text": text, "labels": LABELS}
    assert client.post(PREVIEW, json=body, headers=csrf).json()["fields"]["title"] == "R-HAUT"


def test_the_preview_uses_the_unsaved_exclusions(client: TestClient, csrf: dict[str, str]) -> None:
    body = {"text": TEXT, "labels": LABELS, "exclusions": {"entries": [{"pattern": "[PUB]"}]}}
    assert client.post(PREVIEW, json=body, headers=csrf).json()["fields"]["subject"] == (
        "SUJET FICTIF"
    )


def test_an_empty_unsaved_exclusion_list_overrides_the_saved_one(
    client: TestClient, csrf: dict[str, str]
) -> None:
    put(client, csrf, {"labels": LABELS, "exclusions": {"entries": [{"pattern": "[PUB]"}]}})
    body = {"text": TEXT, "exclusions": {"entries": []}}
    fields = client.post(PREVIEW, json=body, headers=csrf).json()["fields"]
    assert fields["subject"] == "SUJET [PUB] FICTIF"


def test_the_preview_has_the_shape_of_the_text_parse(
    client: TestClient, csrf: dict[str, str]
) -> None:
    preview = client.post(PREVIEW, json={"text": TEXT}, headers=csrf).json()
    parsed = client.post("/api/parse", json={"text": TEXT}, headers=csrf).json()
    assert preview == parsed


def test_the_preview_saves_nothing(
    client: TestClient, csrf: dict[str, str], data_dir: Path
) -> None:
    client.post(PREVIEW, json={"text": TEXT, "labels": LABELS}, headers=csrf)
    stored = raw_query(data_dir, "SELECT * FROM app_settings WHERE section = 'labels'")
    assert (stored, client.get("/api/settings").json()["labels"]) == (
        [],
        default_labels().model_dump(),
    )


def test_the_preview_reports_the_emptied_fields(client: TestClient, csrf: dict[str, str]) -> None:
    body = {
        "text": "Sujet : [PUB]\nGroupes : a.b.example",
        "exclusions": {"entries": [{"pattern": "[PUB]"}]},
    }
    fields = client.post(PREVIEW, json=body, headers=csrf).json()["fields"]
    assert (fields["warnings"], fields["emptied_fields"]) == (
        ["field_emptied_by_exclusions"],
        ["subject"],
    )


def test_the_preview_returns_the_password_only_as_the_reference_password(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = client.post(PREVIEW, json={"text": TEXT}, headers=csrf).json()
    assert (body["reference_password"], "secret-fictif" in str(body["fields"])) == (
        "secret-fictif",
        False,
    )


def test_the_preview_refuses_invalid_unsaved_labels_with_their_location(
    client: TestClient, csrf: dict[str, str]
) -> None:
    bad = {**LABELS, "fields": {**LABELS["fields"], "groups": []}}
    response = client.post(PREVIEW, json={"text": TEXT, "labels": bad}, headers=csrf)
    assert (response.status_code, error_locs(response)) == (
        422,
        [(["body", "labels", "fields", "groups"], "labels_required")],
    )


def test_the_preview_refuses_an_empty_text(client: TestClient, csrf: dict[str, str]) -> None:
    assert client.post(PREVIEW, json={"text": ""}, headers=csrf).status_code == 422


def test_the_preview_never_logs_the_text(
    client: TestClient, csrf: dict[str, str], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        client.post(PREVIEW, json={"text": f"Sujet : {SENTINEL}"}, headers=csrf)
    assert SENTINEL not in caplog.text


def test_the_preview_requires_a_session(client: TestClient) -> None:
    assert client.post(PREVIEW, json={"text": TEXT}).status_code == 401


def test_the_preview_requires_the_csrf_token(client: TestClient, csrf: dict[str, str]) -> None:
    assert client.post(PREVIEW, json={"text": TEXT}).status_code == 403


# --- feeds are read again when the exclusions change -------------------------------------------


def _mark_checked(client: TestClient, csrf: dict[str, str], data_dir: Path) -> None:
    body = {"name": "Flux", "url": "https://forum.example.invalid/rss"}
    assert client.post("/api/rss/feeds", json=body, headers=csrf).status_code == 201
    raw_execute(data_dir, "UPDATE rss_feeds SET last_checked_at = '2026-01-10T12:00:00Z'")


def _checked(data_dir: Path) -> str | None:
    value = raw_query(data_dir, "SELECT last_checked_at FROM rss_feeds")[0]["last_checked_at"]
    return None if value is None else str(value)


def test_changing_the_exclusions_forgets_when_the_feeds_were_checked(
    client: TestClient, csrf: dict[str, str], data_dir: Path
) -> None:
    _mark_checked(client, csrf, data_dir)
    put(client, csrf, {"exclusions": {"entries": [{"pattern": "[PUB]"}]}})
    assert _checked(data_dir) is None


def test_saving_the_same_exclusions_keeps_the_check_dates(
    client: TestClient, csrf: dict[str, str], data_dir: Path
) -> None:
    put(client, csrf, {"exclusions": {"entries": [{"pattern": "[PUB]"}]}})
    _mark_checked(client, csrf, data_dir)
    put(client, csrf, {"exclusions": {"entries": [{"pattern": "[PUB]"}]}})
    assert _checked(data_dir) == "2026-01-10T12:00:00Z"


def test_changing_the_labels_keeps_the_check_dates(
    client: TestClient, csrf: dict[str, str], data_dir: Path
) -> None:
    _mark_checked(client, csrf, data_dir)
    put(client, csrf, {"labels": LABELS})
    assert _checked(data_dir) == "2026-01-10T12:00:00Z"
