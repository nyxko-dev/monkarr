"""Local OCR with Tesseract (`fra+eng`), entirely in memory.

The image is validated with Pillow (size, format, pixel count), normalized to a
grayscale PNG in memory, then piped to `tesseract stdin stdout`: no image is
ever written to disk (pytesseract is deliberately not used, it writes temp files).
The raw OCR text is only returned to the caller: never logged, never persisted.
Errors carry a stable code and a sanitized message, never image or tool output.
"""

import asyncio
import csv
import io
import os
import warnings
from dataclasses import dataclass
from typing import Literal

from PIL import Image, ImageChops, ImageOps, ImageStat, UnidentifiedImageError

from app.validation import MAX_SOURCE_TEXT_LENGTH, SOURCE_TEXT_ALLOWED_CONTROLS, has_control_chars

MAX_IMAGE_BYTES = 10 * 1024 * 1024
"""Maximum size of an uploaded image (10 MB)."""

MAX_IMAGE_PIXELS = 25_000_000
"""Maximum width x height: protects memory against decompression bombs."""

ALLOWED_FORMATS = frozenset({"PNG", "JPEG", "WEBP", "BMP", "GIF"})
"""Accepted image formats (Pillow names). Animated GIFs: first frame only."""

DEFAULT_LANGUAGES = "fra+eng"

# Preprocessing for screenshots (small font, often light text on a dark theme):
# Tesseract reads best dark text on a light background with glyphs ~30 px tall.
OCR_TARGET_WIDTH = 1300
"""Images narrower than this are upscaled (integer factor) before recognition."""
OCR_MAX_UPSCALE = 4
OCR_MAX_PIXELS = 16_000_000
"""Upscaling never produces more pixels than this (bounds memory and OCR time)."""
DARK_MEDIAN_THRESHOLD = 128
"""A grayscale median below this means a dark background: the image is inverted."""
DEFAULT_TIMEOUT_SECONDS = 60.0
DEFAULT_QUEUE_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_CONCURRENCY = 2

OcrErrorCode = Literal[
    "image_too_large",
    "image_invalid",
    "image_format_unsupported",
    "image_too_many_pixels",
    "ocr_busy",
    "ocr_timeout",
    "ocr_unavailable",
    "ocr_failed",
]

_MESSAGES: dict[OcrErrorCode, str] = {
    "image_too_large": "The image is larger than 10 MB.",
    "image_invalid": "The image cannot be read.",
    "image_format_unsupported": "Unsupported image format (use PNG, JPEG, WebP, BMP or GIF).",
    "image_too_many_pixels": "The image has too many pixels.",
    "ocr_busy": "The OCR engine is busy, try again shortly.",
    "ocr_timeout": "The OCR took too long.",
    "ocr_unavailable": "The OCR engine is not available.",
    "ocr_failed": "The OCR failed.",
}


class OcrError(Exception):
    """OCR failure with a stable code and a message safe to show to the user."""

    def __init__(self, code: OcrErrorCode) -> None:
        super().__init__(_MESSAGES[code])
        self.code: OcrErrorCode = code


@dataclass(frozen=True)
class ImageInfo:
    format: str
    width: int
    height: int


def _open_checked(data: bytes) -> Image.Image:
    """Open lazily (headers only) and enforce size/format/pixel limits."""
    if len(data) > MAX_IMAGE_BYTES:
        raise OcrError("image_too_large")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data))
    except UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError:
        raise OcrError("image_invalid") from None
    except Image.DecompressionBombWarning:
        raise OcrError("image_too_many_pixels") from None
    if image.format not in ALLOWED_FORMATS:
        raise OcrError("image_format_unsupported")
    width, height = image.size
    if width < 1 or height < 1 or width * height > MAX_IMAGE_PIXELS:
        raise OcrError("image_too_many_pixels")
    return image


def validate_image(data: bytes) -> ImageInfo:
    """Check an image without decoding its pixels; raises OcrError when refused."""
    image = _open_checked(data)
    return ImageInfo(format=str(image.format), width=image.width, height=image.height)


def normalize_image(data: bytes) -> bytes:
    """Validate, fully decode the first frame and re-encode it as grayscale PNG.

    Full decoding proves the file is consistent with its header; transparency
    is flattened on white so text on transparent backgrounds stays readable.
    """
    image = _open_checked(data)
    try:
        image.seek(0)
        image.load()
        if image.mode in ("RGBA", "LA") or "transparency" in image.info:
            rgba = image.convert("RGBA")
            background = Image.new("RGBA", rgba.size, "white")
            background.alpha_composite(rgba)
            rgb = background.convert("RGB")
        else:
            rgb = image.convert("RGB")
        gray = prepare_for_ocr(rgb)
        out = io.BytesIO()
        gray.save(out, format="PNG")
    except OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError:
        raise OcrError("image_invalid") from None
    return out.getvalue()


def upscale_factor(width: int, height: int) -> int:
    """Integer factor bringing a small screenshot near OCR_TARGET_WIDTH, within limits."""
    factor = max(1, min(OCR_MAX_UPSCALE, -(-OCR_TARGET_WIDTH // width)))
    while factor > 1 and width * height * factor * factor > OCR_MAX_PIXELS:
        factor -= 1
    return factor


def text_contrast_gray(rgb: Image.Image) -> Image.Image:
    """Grayscale where coloured text contrasts as much as black/white text.

    Luminance makes coloured labels (e.g. blue on a dark theme) much fainter than
    white values, and Tesseract then drops or misreads them. On a dark background
    the brightest channel of each pixel is kept; on a light one, the darkest.
    """
    red, green, blue = rgb.split()
    luminance = rgb.convert("L")
    if ImageStat.Stat(luminance).median[0] < DARK_MEDIAN_THRESHOLD:
        return ImageChops.lighter(ImageChops.lighter(red, green), blue)
    return ImageChops.darker(ImageChops.darker(red, green), blue)


def prepare_for_ocr(rgb: Image.Image) -> Image.Image:
    """Make a screenshot Tesseract-friendly; returns a grayscale image.

    0. Grayscale keeping coloured text contrasted (text_contrast_gray).
    1. Dark theme (median below DARK_MEDIAN_THRESHOLD): invert, so text is dark on light.
    2. Small image: upscale by an integer factor (Lanczos) so small fonts get enough pixels.
    3. Stretch the contrast (1 % cut-off) so coloured labels become as dark as the values.
    Without this, labels on dark themes are dropped and lines get reordered.
    """
    gray = text_contrast_gray(rgb)
    if ImageStat.Stat(gray).median[0] < DARK_MEDIAN_THRESHOLD:
        gray = ImageOps.invert(gray)
    factor = upscale_factor(gray.width, gray.height)
    if factor > 1:
        gray = gray.resize((gray.width * factor, gray.height * factor), Image.Resampling.LANCZOS)
    return ImageOps.autocontrast(gray, cutoff=1)


SPARSE_PAGE_SEGMENTATION = "11"
"""Tesseract `--psm 11`: sparse text, find as much text as possible in no particular order."""

_TSV_WORD_LEVEL = "5"


@dataclass(frozen=True)
class _Word:
    left: int
    top: int
    height: int
    text: str

    @property
    def middle(self) -> float:
        return self.top + self.height / 2


def rebuild_lines(tsv: bytes) -> str:
    """Rebuild text lines from Tesseract TSV words, by vertical position.

    A word joins the first line whose vertical extent contains its middle;
    lines are ordered top to bottom and words left to right. Malformed rows
    are skipped.
    """
    reader = csv.DictReader(
        io.StringIO(tsv.decode("utf-8", errors="replace")),
        delimiter="\t",
        quoting=csv.QUOTE_NONE,
    )
    words: list[_Word] = []
    for row in reader:
        text = (row.get("text") or "").strip()
        if row.get("level") != _TSV_WORD_LEVEL or not text:
            continue
        try:
            words.append(_Word(int(row["left"]), int(row["top"]), int(row["height"]), text))
        except KeyError, TypeError, ValueError:
            continue
    lines: list[list[_Word]] = []
    for word in sorted(words, key=lambda w: w.middle):
        for line in lines:
            if min(w.top for w in line) <= word.middle <= max(w.top + w.height for w in line):
                line.append(word)
                break
        else:
            lines.append([word])
    return "\n".join(" ".join(w.text for w in sorted(line, key=lambda w: w.left)) for line in lines)


def clean_ocr_text(raw: bytes) -> str:
    """Decode Tesseract output and keep only text the parser accepts.

    Drops control characters other than newline/tab (Tesseract emits form feeds)
    and caps the length to the parser's maximum.
    """
    text = raw.decode("utf-8", errors="replace")
    text = "".join(
        ch for ch in text if ch in SOURCE_TEXT_ALLOWED_CONTROLS or not has_control_chars(ch)
    )
    return text.strip()[:MAX_SOURCE_TEXT_LENGTH]


class OcrEngine:
    """Runs the `tesseract` binary with a concurrency limit."""

    def __init__(
        self,
        *,
        binary: str = "tesseract",
        languages: str = DEFAULT_LANGUAGES,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        queue_timeout: float = DEFAULT_QUEUE_TIMEOUT_SECONDS,
        max_concurrency: int = DEFAULT_MAX_CONCURRENCY,
    ) -> None:
        self._binary = binary
        self._languages = languages
        self._timeout = timeout
        self._queue_timeout = queue_timeout
        self._semaphore = asyncio.Semaphore(max_concurrency)

    async def extract_text(self, data: bytes) -> str:
        """Return the raw OCR text of an image (validated first, nothing hits the disk).

        Default page segmentation: right for most screenshots.
        """
        return clean_ocr_text(await self._recognize(data, ()))

    async def extract_text_sparse(self, data: bytes) -> str:
        """Second-chance OCR: every word recognised on its own, lines rebuilt by position.

        Sparse segmentation (`--psm 11`, TSV output) reads a label vertically centred
        between two value lines (« Groupes : » on forums) that the default
        segmentation merges with the next line and misreads.
        """
        tsv = await self._recognize(data, ("--psm", SPARSE_PAGE_SEGMENTATION, "tsv"))
        return clean_ocr_text(rebuild_lines(tsv).encode("utf-8"))

    async def _recognize(self, data: bytes, extra_args: tuple[str, ...]) -> bytes:
        png = normalize_image(data)
        try:
            await asyncio.wait_for(self._semaphore.acquire(), self._queue_timeout)
        except TimeoutError:
            raise OcrError("ocr_busy") from None
        try:
            return await self._run(png, extra_args)
        finally:
            self._semaphore.release()

    async def _run(self, png: bytes, extra_args: tuple[str, ...]) -> bytes:
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "OMP_THREAD_LIMIT": "1"}
        if "TESSDATA_PREFIX" in os.environ:
            env["TESSDATA_PREFIX"] = os.environ["TESSDATA_PREFIX"]
        try:
            process = await asyncio.create_subprocess_exec(
                self._binary,
                "stdin",
                "stdout",
                "-l",
                self._languages,
                *extra_args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=env,
            )
        except OSError:
            raise OcrError("ocr_unavailable") from None
        try:
            stdout, _ = await asyncio.wait_for(process.communicate(png), self._timeout)
        except TimeoutError:
            process.kill()
            await process.wait()
            raise OcrError("ocr_timeout") from None
        except BaseException:
            process.kill()
            await process.wait()
            raise
        if process.returncode != 0:
            raise OcrError("ocr_failed")
        return stdout
