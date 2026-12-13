"""OCR: image validation (subprocess mocked) and one real Tesseract integration test."""

import asyncio
import io
import shutil
from typing import Any

import pytest
from PIL import Image, ImageDraw, ImageFont

import app.ocr as ocr
from app.ocr import OcrEngine, OcrError, clean_ocr_text, normalize_image, validate_image


def _image_bytes(fmt: str, size: tuple[int, int] = (20, 10), mode: str = "RGB") -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, "white").save(out, format=fmt)
    return out.getvalue()


class _SubprocessGuard:
    """Replaces create_subprocess_exec; records calls and returns a scripted process."""

    def __init__(self, stdout: bytes = b"", returncode: int = 0, delay: float = 0.0) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.kwargs: dict[str, Any] = {}
        self.stdin_data: bytes | None = None
        self._stdout = stdout
        self._returncode = returncode
        self._delay = delay
        self.killed = False

    async def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append(args)
        self.kwargs = kwargs
        guard = self

        class Process:
            returncode: int | None = None

            async def communicate(self, data: bytes) -> tuple[bytes, bytes]:
                guard.stdin_data = data
                await asyncio.sleep(guard._delay)
                self.returncode = guard._returncode
                return guard._stdout, b""

            def kill(self) -> None:
                guard.killed = True

            async def wait(self) -> int:
                return -9

        return Process()


@pytest.fixture
def guard(monkeypatch: pytest.MonkeyPatch) -> _SubprocessGuard:
    fake = _SubprocessGuard(stdout=b"SUJET-FICTIF\n\x0c")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake)
    return fake


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP", "BMP", "GIF"])
def test_allowed_formats_are_accepted(fmt: str) -> None:
    info = validate_image(_image_bytes(fmt))
    assert info.format == fmt
    assert (info.width, info.height) == (20, 10)


async def test_oversized_image_is_rejected_before_any_processing(guard: _SubprocessGuard) -> None:
    data = b"\x89PNG" + b"0" * ocr.MAX_IMAGE_BYTES
    with pytest.raises(OcrError) as excinfo:
        await OcrEngine().extract_text(data)
    assert excinfo.value.code == "image_too_large"
    assert guard.calls == []


def test_image_exactly_at_the_size_limit_passes_the_size_check() -> None:
    data = _image_bytes("PNG")
    padded = data + b"\x00" * (ocr.MAX_IMAGE_BYTES - len(data))
    assert len(padded) == ocr.MAX_IMAGE_BYTES
    assert validate_image(padded).format == "PNG"  # trailing bytes are ignored by the decoder


async def test_unsupported_format_is_rejected(guard: _SubprocessGuard) -> None:
    with pytest.raises(OcrError) as excinfo:
        await OcrEngine().extract_text(_image_bytes("TIFF"))
    assert excinfo.value.code == "image_format_unsupported"
    assert guard.calls == []


@pytest.mark.parametrize("data", [b"", b"not an image", b"<svg xmlns='x'></svg>", b"%PDF-1.4"])
async def test_non_image_data_is_rejected(guard: _SubprocessGuard, data: bytes) -> None:
    with pytest.raises(OcrError) as excinfo:
        await OcrEngine().extract_text(data)
    assert excinfo.value.code == "image_invalid"
    assert guard.calls == []


async def test_too_many_pixels_is_rejected(
    guard: _SubprocessGuard, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ocr, "MAX_IMAGE_PIXELS", 100)
    with pytest.raises(OcrError) as excinfo:
        await OcrEngine().extract_text(_image_bytes("PNG", size=(11, 10)))
    assert excinfo.value.code == "image_too_many_pixels"
    assert guard.calls == []


def test_pixel_limit_is_inclusive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ocr, "MAX_IMAGE_PIXELS", 100)
    assert validate_image(_image_bytes("PNG", size=(10, 10))).width == 10


def test_truncated_image_is_rejected() -> None:
    data = _image_bytes("PNG", size=(200, 200))
    with pytest.raises(OcrError) as excinfo:
        normalize_image(data[: len(data) // 2])
    assert excinfo.value.code == "image_invalid"


def test_error_messages_never_contain_input_data() -> None:
    with pytest.raises(OcrError) as excinfo:
        validate_image(b"secret-looking-bytes")
    assert "secret-looking" not in str(excinfo.value)


def test_animated_gif_uses_the_first_frame_only() -> None:
    first = Image.new("RGB", (16, 8), "white")
    second = Image.new("RGB", (16, 8), "black")
    out = io.BytesIO()
    first.save(out, format="GIF", save_all=True, append_images=[second])
    normalized = Image.open(io.BytesIO(normalize_image(out.getvalue())))
    assert normalized.format == "PNG"
    assert normalized.getpixel((0, 0)) == 255


def test_transparency_is_flattened_on_white() -> None:
    rgba = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
    out = io.BytesIO()
    rgba.save(out, format="PNG")
    normalized = Image.open(io.BytesIO(normalize_image(out.getvalue())))
    assert normalized.getpixel((0, 0)) == 255


async def test_tesseract_receives_the_image_on_stdin_and_args_are_a_list(
    guard: _SubprocessGuard,
) -> None:
    text = await OcrEngine().extract_text(_image_bytes("PNG"))
    assert text == "SUJET-FICTIF"
    assert guard.calls == [("tesseract", "stdin", "stdout", "-l", "fra+eng")]
    assert guard.stdin_data is not None
    assert guard.stdin_data.startswith(b"\x89PNG")
    assert guard.kwargs["stdin"] == asyncio.subprocess.PIPE
    assert "shell" not in guard.kwargs


async def test_tesseract_failure_is_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(asyncio, "create_subprocess_exec", _SubprocessGuard(returncode=1))
    with pytest.raises(OcrError) as excinfo:
        await OcrEngine().extract_text(_image_bytes("PNG"))
    assert excinfo.value.code == "ocr_failed"


async def test_missing_tesseract_binary_is_reported(tmp_path: Any) -> None:
    engine = OcrEngine(binary=str(tmp_path / "missing-tesseract"))
    with pytest.raises(OcrError) as excinfo:
        await engine.extract_text(_image_bytes("PNG"))
    assert excinfo.value.code == "ocr_unavailable"


async def test_timeout_kills_the_process(monkeypatch: pytest.MonkeyPatch) -> None:
    slow = _SubprocessGuard(delay=5)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", slow)
    with pytest.raises(OcrError) as excinfo:
        await OcrEngine(timeout=0.05).extract_text(_image_bytes("PNG"))
    assert excinfo.value.code == "ocr_timeout"
    assert slow.killed


async def test_concurrency_is_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    slow = _SubprocessGuard(delay=0.3, stdout=b"ok")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", slow)
    engine = OcrEngine(max_concurrency=1, queue_timeout=0.05)
    first = asyncio.create_task(engine.extract_text(_image_bytes("PNG")))
    await asyncio.sleep(0.05)
    with pytest.raises(OcrError) as excinfo:
        await engine.extract_text(_image_bytes("PNG"))
    assert excinfo.value.code == "ocr_busy"
    assert await first == "ok"


def test_ocr_output_is_cleaned_and_capped() -> None:
    assert clean_ocr_text(b"a\x0c\x00b\n\tc\r\n") == "ab\n\tc"
    assert len(clean_ocr_text(b"x" * 50_000)) == 20_000


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
async def test_real_tesseract_recognizes_synthetic_text() -> None:
    image = Image.new("RGB", (900, 160), "white")
    font = ImageFont.load_default(size=64)
    ImageDraw.Draw(image).text((20, 40), "FICTIVE SUBJECT 12345", fill="black", font=font)
    out = io.BytesIO()
    image.save(out, format="PNG")
    text = (await OcrEngine().extract_text(out.getvalue())).upper()
    assert "FICTIVE" in text
    assert "SUBJECT" in text


# --- Screenshot preprocessing (dark themes, small fonts, coloured labels) ---


def _gray_of(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png))


def _px(image: Image.Image, x: int) -> int:
    value = image.getpixel((x, 0))
    assert isinstance(value, int)
    return value


def test_dark_theme_is_inverted_to_dark_text_on_light() -> None:
    out = _gray_of(normalize_image(_image_bytes("PNG", size=(2000, 50), mode="RGB")))
    assert _px(out, 0) == 255  # white stays the (light) background
    dark = io.BytesIO()
    Image.new("RGB", (2000, 50), (20, 24, 30)).save(dark, format="PNG")
    assert _px(_gray_of(normalize_image(dark.getvalue())), 0) > 200


def test_small_screenshot_is_upscaled_by_an_integer_factor() -> None:
    out = _gray_of(normalize_image(_image_bytes("PNG", size=(430, 170))))
    assert out.size == (430 * 4, 170 * 4)


def test_wide_image_is_not_upscaled() -> None:
    out = _gray_of(normalize_image(_image_bytes("PNG", size=(1400, 100))))
    assert out.size == (1400, 100)


def test_upscale_never_exceeds_the_pixel_budget() -> None:
    factor = ocr.upscale_factor(1000, 5000)
    assert 1000 * 5000 * factor * factor <= ocr.OCR_MAX_PIXELS


def test_coloured_text_on_dark_theme_is_as_bright_as_white_text() -> None:
    image = Image.new("RGB", (10, 1), (20, 24, 30))  # mostly background, like a screenshot
    image.putpixel((1, 0), (90, 160, 230))  # blue label
    image.putpixel((2, 0), (225, 228, 232))  # white value
    gray = ocr.text_contrast_gray(image)
    assert abs(_px(gray, 1) - _px(gray, 2)) < 10


def test_coloured_text_on_light_theme_stays_dark() -> None:
    image = Image.new("RGB", (10, 1), "white")
    image.putpixel((1, 0), (40, 90, 200))
    assert _px(ocr.text_contrast_gray(image), 1) < 60


# --- Sparse pass: words rebuilt into lines from Tesseract TSV ---

_TSV_HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"


def _tsv(*words: tuple[int, int, int, str]) -> bytes:
    rows = [f"5\t1\t1\t1\t1\t1\t{x}\t{y}\t10\t{h}\t90\t{t}" for x, y, h, t in words]
    return (_TSV_HEADER + "\n".join(rows)).encode()


def test_rebuild_lines_orders_lines_and_words_by_position() -> None:
    tsv = _tsv((300, 40, 20, "second"), (10, 40, 20, "Groupes"), (10, 0, 20, "first"))
    assert ocr.rebuild_lines(tsv) == "first\nGroupes second"


def test_rebuild_lines_puts_a_centred_label_on_its_own_line() -> None:
    tsv = _tsv((100, 0, 20, "a.b.one"), (10, 30, 20, "Groupes"), (100, 60, 20, "a.b.two"))
    assert ocr.rebuild_lines(tsv) == "a.b.one\nGroupes\na.b.two"


def test_rebuild_lines_skips_non_word_and_malformed_rows() -> None:
    tsv = (
        _TSV_HEADER.encode()
        + b"4\t1\t1\t1\t1\t0\t0\t0\t9\t9\t-1\t\n5\t1\t1\t1\t1\t1\tx\t0\t9\t9\t90\tbad\n"
    )
    assert ocr.rebuild_lines(tsv + _tsv((0, 0, 10, "ok"))[len(_TSV_HEADER) :]) == "ok"


async def test_sparse_pass_runs_tesseract_in_sparse_tsv_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _SubprocessGuard(stdout=_tsv((0, 0, 10, "FICTIF")))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake)
    assert await OcrEngine().extract_text_sparse(_image_bytes("PNG")) == "FICTIF"
    assert fake.calls[0][-3:] == ("--psm", "11", "tsv")


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
async def test_real_tesseract_reads_dark_forum_screenshot() -> None:
    from datetime import UTC, datetime

    from app.categories import DEFAULT_RULES
    from app.parser import parse_source
    from app.routes.parse import read_screenshot
    from tests.forum_image import FICTIONAL_GROUPS, FICTIONAL_SUBJECT, dark_forum_screenshot

    now = datetime(2026, 12, 10, tzinfo=UTC)
    _text, fields = await read_screenshot(
        OcrEngine(), dark_forum_screenshot(), lambda t: parse_source(t, now, DEFAULT_RULES)
    )
    assert fields.subject == FICTIONAL_SUBJECT
    assert fields.groups == list(FICTIONAL_GROUPS)
