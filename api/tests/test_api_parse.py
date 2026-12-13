"""POST /api/parse: text, screenshot (OCR mocked), limits, privacy of the content."""

import io
import logging
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.categories import DEFAULT_RULES, CategoryRule
from app.config_store import ConfigStore
from app.ocr import OcrEngine, OcrError, OcrErrorCode
from app.parser import parse_source
from app.routes.parse import read_screenshot
from app.schemas import ParsedFields
from app.services import ServiceOptions
from app.settings_models import AppSettings, CategorySettings
from tests.api_support import CSRF_HEADER, login

Factory = Callable[..., TestClient]

FORUM_TEXT = (
    "Release : T-FICTIF.S00E00.WEB-EXEMPLE\n"
    "Nom à chercher dans les groupes : SUJET-FICTIF-001\n"
    "Catégorie : Séries fictives\n"
    "Date du post : 10.01.2026\n"
    "Groupe(s) : a.b.example\n"
)
OCR_SENTINEL = "OCR-CONTENT-SENTINEL-FICTIF"
NOW_FIXED = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


class FakeOcr(OcrEngine):
    """Records what it receives; returns canned text or raises a canned error."""

    def __init__(self, text: str = "", error: OcrErrorCode | None = None) -> None:
        super().__init__()
        self.text = text
        self.error = error
        self.received: bytes | None = None

    async def extract_text(self, data: bytes) -> str:
        self.received = data
        if self.error is not None:
            raise OcrError(self.error)
        return self.text


def _png(size: tuple[int, int] = (20, 10)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, format="PNG")
    return out.getvalue()


def _upload(client: TestClient, data: bytes, csrf: dict[str, str], name: str = "image"):  # type: ignore[no-untyped-def]
    return client.post("/api/parse", files={name: ("capture.png", data, "image/png")}, headers=csrf)


@pytest.fixture
def ocr_client(
    client_factory: Factory, service_options: ServiceOptions
) -> tuple[TestClient, FakeOcr]:
    ocr = FakeOcr(text=FORUM_TEXT)
    service_options.ocr = ocr
    return client_factory(options=service_options), ocr


def test_text_is_parsed_into_fields(client: TestClient, csrf: dict[str, str]) -> None:
    response = client.post("/api/parse", json={"text": FORUM_TEXT}, headers=csrf)
    assert response.status_code == 200
    body = response.json()
    assert body["ocr_text"] is None
    assert body["fields"]["subject"] == "SUJET-FICTIF-001"
    assert body["fields"]["title"] == "T-FICTIF.S00E00.WEB-EXEMPLE"
    assert body["fields"]["groups"] == ["alt.binaries.example"]
    assert body["fields"]["post_date"] == "10.01.2026"
    assert body["fields"]["category_target"] == "sonarr"


def test_forum_password_is_answered_only_as_the_reference_password(
    client: TestClient, csrf: dict[str, str]
) -> None:
    text = FORUM_TEXT + "Mot de passe : MDP-FORUM-FICTIF\n"
    body = client.post("/api/parse", json={"text": text}, headers=csrf).json()
    assert (body["reference_password"], "MDP-FORUM-FICTIF" in str(body["fields"])) == (
        "MDP-FORUM-FICTIF",
        False,
    )


def test_category_rules_come_from_the_saved_settings(
    client: TestClient, csrf: dict[str, str], data_dir: Path, secret_key: str
) -> None:
    custom = AppSettings(
        categories=CategorySettings(rules=[CategoryRule(pattern="Séries*", target="radarr")])
    )
    ConfigStore(data_dir, secret_key).save(custom)
    response = client.post("/api/parse", json={"text": FORUM_TEXT}, headers=csrf)
    assert response.json()["fields"]["category_target"] == "radarr"


def test_text_request_rejects_empty_and_oversized_text(
    client: TestClient, csrf: dict[str, str]
) -> None:
    assert client.post("/api/parse", json={"text": ""}, headers=csrf).status_code == 422
    too_long = {"text": "x" * 20_001}
    assert client.post("/api/parse", json=too_long, headers=csrf).status_code == 422


def test_image_goes_through_ocr_then_parser(ocr_client: tuple[TestClient, FakeOcr]) -> None:
    client, ocr = ocr_client
    csrf = {CSRF_HEADER: login(client)}
    image = _png()
    response = _upload(client, image, csrf)
    assert response.status_code == 200
    body = response.json()
    assert ocr.received == image
    assert body["ocr_text"] == FORUM_TEXT
    assert body["fields"]["subject"] == "SUJET-FICTIF-001"


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("image_too_large", 413),
        ("image_too_many_pixels", 413),
        ("image_invalid", 400),
        ("image_format_unsupported", 415),
        ("ocr_busy", 503),
        ("ocr_timeout", 504),
        ("ocr_unavailable", 503),
        ("ocr_failed", 502),
    ],
)
def test_ocr_errors_map_to_a_status_and_their_stable_code(
    client_factory: Factory, service_options: ServiceOptions, code: OcrErrorCode, status: int
) -> None:
    service_options.ocr = FakeOcr(error=code)
    client = client_factory(options=service_options)
    response = _upload(client, _png(), {CSRF_HEADER: login(client)})
    assert response.status_code == status
    assert response.json()["error"]["code"] == code


def test_image_over_ten_megabytes_is_refused_with_413(
    ocr_client: tuple[TestClient, FakeOcr],
) -> None:
    client, ocr = ocr_client
    csrf = {CSRF_HEADER: login(client)}
    response = _upload(client, b"\x00" * (10 * 1024 * 1024 + 1), csrf)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "image_too_large"
    assert ocr.received is None


def test_image_of_exactly_ten_megabytes_reaches_the_ocr(
    ocr_client: tuple[TestClient, FakeOcr],
) -> None:
    client, ocr = ocr_client
    csrf = {CSRF_HEADER: login(client)}
    assert _upload(client, b"\x00" * (10 * 1024 * 1024), csrf).status_code == 200
    assert ocr.received is not None
    assert len(ocr.received) == 10 * 1024 * 1024


def test_huge_request_is_cut_by_the_global_body_limit(
    client: TestClient, csrf: dict[str, str]
) -> None:
    response = _upload(client, b"\x00" * (11 * 1024 * 1024), csrf)
    assert response.status_code == 413


def test_non_image_data_is_refused_by_the_real_engine(
    client: TestClient, csrf: dict[str, str]
) -> None:
    response = _upload(client, b"this is not an image", csrf)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "image_invalid"


def test_unsupported_image_format_is_refused_with_415(
    client: TestClient, csrf: dict[str, str]
) -> None:
    out = io.BytesIO()
    Image.new("RGB", (8, 8)).save(out, format="TIFF")
    response = _upload(client, out.getvalue(), csrf)
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "image_format_unsupported"


def test_other_content_type_is_refused_with_415(client: TestClient, csrf: dict[str, str]) -> None:
    response = client.post(
        "/api/parse", content=b"plain text", headers={**csrf, "Content-Type": "text/plain"}
    )
    assert response.status_code == 415


def test_multipart_without_the_image_part_is_a_400(
    client: TestClient, csrf: dict[str, str]
) -> None:
    response = _upload(client, _png(), csrf, name="other")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "image_missing"


def test_multipart_without_boundary_is_a_400(client: TestClient, csrf: dict[str, str]) -> None:
    response = client.post(
        "/api/parse", content=b"--x\r\n", headers={**csrf, "Content-Type": "multipart/form-data"}
    )
    assert response.status_code == 400


def test_truncated_multipart_is_a_400_not_a_crash(client: TestClient, csrf: dict[str, str]) -> None:
    body = b'--b\r\nContent-Disposition: form-data; name="image"; filename="a.png"\r\n\r\nabc'
    response = client.post(
        "/api/parse",
        content=body,
        headers={**csrf, "Content-Type": "multipart/form-data; boundary=b"},
    )
    assert response.status_code in (400, 200)
    assert response.status_code != 500


def test_the_image_is_never_written_to_disk(
    ocr_client: tuple[TestClient, FakeOcr], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = ocr_client
    csrf = {CSRF_HEADER: login(client)}
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    assert _upload(client, b"\x00" * (3 * 1024 * 1024), csrf).status_code == 200
    assert list(scratch.iterdir()) == []


def test_ocr_text_and_pasted_text_are_never_logged(
    ocr_client: tuple[TestClient, FakeOcr], caplog: pytest.LogCaptureFixture
) -> None:
    client, ocr = ocr_client
    ocr.text = f"Nom à chercher dans les groupes : {OCR_SENTINEL}\n"
    csrf = {CSRF_HEADER: login(client)}
    caplog.set_level(logging.DEBUG)
    _upload(client, _png(), csrf)
    client.post("/api/parse", json={"text": f"Release : {OCR_SENTINEL}-TEXT"}, headers=csrf)
    assert OCR_SENTINEL not in caplog.text


def test_parse_text_validation_error_does_not_echo_the_text(
    client: TestClient, csrf: dict[str, str]
) -> None:
    response = client.post(
        "/api/parse", json={"text": "bad\x07control SENTINEL-TEXT", "extra": 1}, headers=csrf
    )
    assert response.status_code == 422
    assert "SENTINEL-TEXT" not in response.text


# --- R3.10: second, sparse OCR pass when the subject or groups are missing ---

INCOMPLETE_OCR = "Release : La-Fable-Lunaire.FICTIF\nNom a chercher : SUJET-FICTIF-000\n"
SPARSE_OCR = INCOMPLETE_OCR + "Groupes : a.b.example\n"


class TwoPassOcr(OcrEngine):
    """Canned results for the default and the sparse OCR passes."""

    def __init__(self, first: str, sparse: str) -> None:
        super().__init__()
        self.first, self.sparse = first, sparse
        self.sparse_calls = 0

    async def extract_text(self, data: bytes) -> str:
        return self.first

    async def extract_text_sparse(self, data: bytes) -> str:
        self.sparse_calls += 1
        return self.sparse


def _two_pass(first: str, sparse: str) -> tuple[TwoPassOcr, Callable[[str], ParsedFields]]:
    return TwoPassOcr(first, sparse), lambda text: parse_source(text, NOW_FIXED, DEFAULT_RULES)


async def test_complete_first_pass_skips_the_sparse_pass() -> None:
    engine, parse = _two_pass(FORUM_TEXT, SPARSE_OCR)
    await read_screenshot(engine, b"img", parse)
    assert engine.sparse_calls == 0


async def test_sparse_pass_is_kept_when_it_resolves_more_fields() -> None:
    engine, parse = _two_pass(INCOMPLETE_OCR, SPARSE_OCR)
    text, fields = await read_screenshot(engine, b"img", parse)
    assert fields.groups == ["alt.binaries.example"]
    assert text == SPARSE_OCR


async def test_sparse_pass_is_dropped_when_not_better() -> None:
    engine, parse = _two_pass(INCOMPLETE_OCR, "rien de lisible")
    text, fields = await read_screenshot(engine, b"img", parse)
    assert text == INCOMPLETE_OCR
    assert fields.subject == "SUJET-FICTIF-000"


async def test_screenshot_subject_with_i_or_l_is_flagged() -> None:
    first = "Nom a chercher : K93lXYZ-000\nGroupes : a.b.example\n"
    engine, parse = _two_pass(first, "")
    _text, fields = await read_screenshot(engine, b"img", parse)
    assert "subject_ambiguous_characters" in fields.warnings


async def test_screenshot_subject_without_ambiguous_characters_is_not_flagged() -> None:
    first = "Nom a chercher : K93XYZ-111\nGroupes : a.b.example\n"
    engine, parse = _two_pass(first, "")
    _text, fields = await read_screenshot(engine, b"img", parse)
    assert "subject_ambiguous_characters" not in fields.warnings


async def test_kept_sparse_pass_is_flagged_too() -> None:
    first = "Nom a chercher : K93XYZ-000\n"
    sparse = "Nom a chercher : K93IXYZ-000\nGroupes : a.b.example\n"
    engine, parse = _two_pass(first, sparse)
    _text, fields = await read_screenshot(engine, b"img", parse)
    assert "subject_ambiguous_characters" in fields.warnings
