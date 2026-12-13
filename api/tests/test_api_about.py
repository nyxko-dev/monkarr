"""API tests for the About route."""

from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient

from tests.api_support import login


def test_about_requires_a_session(client: TestClient) -> None:
    assert client.get("/api/about").status_code == 401


def test_about_returns_the_injected_versions(
    client_factory: Callable[..., TestClient], tmp_path: Path
) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        '[project]\nversion = "1.4.0"\nauthors = [{ name = "Auteur Fictif" }]\n', encoding="utf-8"
    )
    client = client_factory(
        env={"MONKARR_PYPROJECT": str(pyproject), "MONKARR_NZBMONKEY_VERSION": "v0.3.3"}
    )
    login(client)
    response = client.get("/api/about")
    assert response.status_code == 200
    assert response.json() == {
        "version": "1.4.0",
        "author": "Auteur Fictif",
        "nzb_monkey_go_version": "v0.3.3",
    }


def test_about_defaults_to_dev(client: TestClient) -> None:
    login(client)
    assert client.get("/api/about").json()["version"] == "dev"
