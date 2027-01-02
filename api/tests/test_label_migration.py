"""Saved labels holding the removed `titre` field still load (R3.21)."""

import json
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.config_store import ConfigStore
from app.parse_settings import (
    MAX_ALIASES_PER_FIELD,
    LabelSettings,
    default_labels,
    migrate_saved_fields,
)
from app.settings_models import AppSettings
from tests.db_support import raw_execute, raw_query


@pytest.fixture
def store(tmp_path: Path) -> ConfigStore:
    return ConfigStore(tmp_path, Fernet.generate_key().decode())


def saved_fields(**changes: Any) -> dict[str, Any]:
    fields: dict[str, Any] = default_labels().fields.model_dump()
    fields["titre"] = ["Titre"]
    fields.update(changes)
    return fields


def test_the_saved_titre_aliases_join_the_release_list(store: ConfigStore) -> None:
    write(store, saved_fields(release=["Release"], titre=["Titre", "Intitulé"]))
    assert store.load().labels.fields.release == ["Release", "Titre", "Intitulé"]


def test_the_titre_key_is_gone_after_the_next_save(store: ConfigStore) -> None:
    write(store, saved_fields())
    store.save(store.load())
    assert "titre" not in json.loads(read_fields(store))


def test_an_alias_already_in_the_release_list_is_skipped() -> None:
    fields = saved_fields(release=["Release", "Titre"], titre=["TITRE", "Intitulé"])
    assert migrate_saved_fields(fields)["release"] == ["Release", "Titre", "Intitulé"]


def test_the_comparison_ignores_accents_case_and_spaces() -> None:
    fields = saved_fields(release=["Nom de la release"], titre=["NOM DE LA RELEASE", "Né"])
    assert migrate_saved_fields(fields)["release"] == ["Nom de la release", "Né"]


def test_the_release_aliases_stay_first_when_the_limit_is_reached() -> None:
    release = [f"Rel {i}" for i in range(MAX_ALIASES_PER_FIELD - 1)]
    merged = migrate_saved_fields(saved_fields(release=release, titre=["Un", "Deux"]))["release"]
    assert merged == [*release, "Un"]
    assert len(merged) == MAX_ALIASES_PER_FIELD


def test_fields_without_titre_are_untouched() -> None:
    fields = default_labels().fields.model_dump()
    assert migrate_saved_fields(fields) == fields


def test_a_saved_titre_is_still_refused_by_the_api_model() -> None:
    with pytest.raises(ValidationError):
        LabelSettings.model_validate({"fields": saved_fields(), "ignored": []})


def write(store: ConfigStore, fields: dict[str, Any]) -> None:
    store.save(AppSettings())
    raw_execute(
        store.path.parent,
        "INSERT INTO app_settings (section, key, value, is_secret, updated_at)"
        " VALUES ('labels', 'fields', ?, 0, 'x')"
        " ON CONFLICT(section, key) DO UPDATE SET value = excluded.value",
        (json.dumps(fields),),
    )


def read_fields(store: ConfigStore) -> str:
    rows = raw_query(
        store.path.parent, "SELECT value FROM app_settings WHERE section='labels' AND key='fields'"
    )
    return str(rows[0][0])
