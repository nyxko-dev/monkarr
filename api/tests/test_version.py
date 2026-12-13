"""Unit tests for the application version and author (pyproject.toml, ADR 0009)."""

from pathlib import Path

import pytest

from app.config import AppConfig, ConfigError
from app.version import DEFAULT_PYPROJECT, parse_version, read_project_info


def _pyproject(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "pyproject.toml"
    path.write_text(body, encoding="utf-8")
    return path


@pytest.mark.parametrize("value", ["v1.2.3", "1.2.3", "1.2.3-rc1", "v2.0.0+build.7"])
def test_tag_versions_are_accepted(value: str) -> None:
    assert parse_version(value, "dev", "X") == value


@pytest.mark.parametrize("value", [None, "", "   "])
def test_missing_version_uses_default(value: str | None) -> None:
    assert parse_version(value, "dev", "X") == "dev"


@pytest.mark.parametrize("value", ["release/1.0", "-1.0", "v1 2", "<b>1</b>", "x" * 65])
def test_malformed_version_is_rejected(value: str) -> None:
    with pytest.raises(ValueError, match="X must look like a version tag"):
        parse_version(value, "dev", "X")


def test_config_defaults_to_dev_version() -> None:
    config = AppConfig.from_env({})
    assert (config.app_version, config.nzbmonkey_version) == ("dev", "unknown")


def test_config_reads_both_versions(tmp_path: Path) -> None:
    path = _pyproject(tmp_path, '[project]\nversion = "1.4.0"\n')
    config = AppConfig.from_env(
        {"MONKARR_PYPROJECT": str(path), "MONKARR_NZBMONKEY_VERSION": "v0.3.3"}
    )
    assert (config.app_version, config.nzbmonkey_version) == ("1.4.0", "v0.3.3")


def test_malformed_version_stops_startup(tmp_path: Path) -> None:
    path = _pyproject(tmp_path, '[project]\nversion = "release/1.0"\n')
    with pytest.raises(ConfigError, match=r"pyproject\.toml version"):
        AppConfig.from_env({"MONKARR_PYPROJECT": str(path)})


def test_repository_pyproject_holds_the_dev_placeholder_and_the_author() -> None:
    info = read_project_info(DEFAULT_PYPROJECT)
    assert (info.version, info.author) == ("dev", "nyxko-dev")


def test_dev_placeholder_is_shown_as_dev(tmp_path: Path) -> None:
    path = _pyproject(tmp_path, '[project]\nversion = "0.0.0-dev"\n')
    assert read_project_info(path).version == "dev"


def test_release_version_is_shown_as_written(tmp_path: Path) -> None:
    path = _pyproject(tmp_path, '[project]\nversion = "1.0.0-rc21"\n')
    assert read_project_info(path).version == "1.0.0-rc21"


def test_author_joins_the_names_of_the_authors_table(tmp_path: Path) -> None:
    body = (
        '[project]\nversion = "1.0.0"\nauthors = [{ name = "Auteur Fictif" }, { name = "Autre" }]\n'
    )
    assert read_project_info(_pyproject(tmp_path, body)).author == "Auteur Fictif, Autre"


def test_missing_authors_give_no_author(tmp_path: Path) -> None:
    path = _pyproject(tmp_path, '[project]\nversion = "1.0.0"\n')
    assert read_project_info(path).author is None


def test_missing_pyproject_means_dev(tmp_path: Path) -> None:
    info = read_project_info(tmp_path / "absent.toml")
    assert (info.version, info.author) == ("dev", None)


def test_unreadable_pyproject_stops_startup(tmp_path: Path) -> None:
    path = _pyproject(tmp_path, "[project\nversion = ")
    with pytest.raises(ConfigError, match=r"pyproject\.toml cannot be read"):
        AppConfig.from_env({"MONKARR_PYPROJECT": str(path)})
