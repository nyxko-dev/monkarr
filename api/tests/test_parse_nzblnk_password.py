"""Reference password read from the NZBLNK `p` of pasted text or a screenshot (R3.6, ADR 0017).

The forum password label (ADR 0017) is covered in `test_password_label.py`.
"""

import logging

import pytest
from fastapi.testclient import TestClient

from app.nzblnk import NzblnkPasswordError, nzblnk_password
from app.services import ServiceOptions
from tests.api_support import CSRF_HEADER, login
from tests.test_api_parse import Factory, FakeOcr, _png, _upload

LINK = "nzblnk:?t=Release.Fictive&h=SUJET-FICTIF-777&g=a.b.fictif&d=10.01.2026"
SECRET = "pw-fictif-42"


def _parse(client: TestClient, csrf: dict[str, str], text: str) -> dict[str, object]:
    response = client.post("/api/parse", json={"text": text}, headers=csrf)
    assert response.status_code == 200
    body: dict[str, object] = response.json()
    return body


# --- nzblnk_password ---------------------------------------------------------------------


def test_password_parameter_is_read() -> None:
    assert nzblnk_password(f"t=T&h=H&p={SECRET}") == SECRET


def test_absent_password_parameter_gives_none() -> None:
    assert nzblnk_password("t=T&h=H") is None


def test_repeated_password_parameter_is_refused() -> None:
    with pytest.raises(NzblnkPasswordError):
        nzblnk_password("t=T&h=H&p=a&p=b")


def test_password_with_control_characters_is_refused() -> None:
    with pytest.raises(NzblnkPasswordError):
        nzblnk_password("t=T&h=H&p=a%07b")


def test_blank_password_parameter_is_refused() -> None:
    with pytest.raises(NzblnkPasswordError):
        nzblnk_password("t=T&h=H&p=%20%20")


# --- POST /api/parse ---------------------------------------------------------------------


def test_pasted_link_fills_the_reference_password(client: TestClient, csrf: dict[str, str]) -> None:
    body = _parse(client, csrf, f"{LINK}&p={SECRET}")
    assert body["reference_password"] == SECRET


def test_prefilled_password_is_flagged_for_proofreading(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = _parse(client, csrf, f"{LINK}&p={SECRET}")
    fields = body["fields"]
    assert isinstance(fields, dict)
    assert "password_from_nzblnk" in fields["warnings"]


def test_link_without_password_gives_none_and_no_warning(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = _parse(client, csrf, LINK)
    fields = body["fields"]
    assert isinstance(fields, dict)
    assert body["reference_password"] is None
    assert "password_from_nzblnk" not in fields["warnings"]


def test_unusable_password_is_dropped_with_a_warning(
    client: TestClient, csrf: dict[str, str]
) -> None:
    body = _parse(client, csrf, f"{LINK}&p=a&p=b")
    fields = body["fields"]
    assert isinstance(fields, dict)
    assert body["reference_password"] is None
    assert "nzblnk_password_invalid" in fields["warnings"]


def test_malformed_link_gives_no_password(client: TestClient, csrf: dict[str, str]) -> None:
    body = _parse(client, csrf, f"nzblnk:?t=Release.Fictive&p={SECRET}")
    assert body["reference_password"] is None


def test_password_label_of_the_forum_is_read_only_into_the_reference_password(
    client: TestClient, csrf: dict[str, str]
) -> None:
    text = "Nom à chercher dans les groupes : SUJET-FICTIF-001\nMot de passe : MDP-FORUM-FICTIF\n"
    body = _parse(client, csrf, text)
    assert (body["reference_password"], "MDP-FORUM-FICTIF" in str(body["fields"])) == (
        "MDP-FORUM-FICTIF",
        False,
    )


def test_password_is_never_logged(
    client: TestClient, csrf: dict[str, str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    _parse(client, csrf, f"{LINK}&p={SECRET}")
    assert SECRET not in caplog.text


def test_screenshot_link_gives_the_password(
    client_factory: Factory, service_options: ServiceOptions
) -> None:
    service_options.ocr = FakeOcr(text=f"{LINK}&p={SECRET}\n")
    client = client_factory(options=service_options)
    token = login(client)
    response = _upload(client, _png(), {CSRF_HEADER: token})
    assert response.status_code == 200
    assert response.json()["reference_password"] == SECRET


def test_screenshot_link_password_is_flagged_for_proofreading(
    client_factory: Factory, service_options: ServiceOptions
) -> None:
    service_options.ocr = FakeOcr(text=f"{LINK}&p={SECRET}\n")
    client = client_factory(options=service_options)
    token = login(client)
    response = _upload(client, _png(), {CSRF_HEADER: token})
    assert "password_from_nzblnk" in response.json()["fields"]["warnings"]
