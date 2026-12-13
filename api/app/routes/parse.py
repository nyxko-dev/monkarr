"""POST /api/parse: pasted text (JSON) or screenshot (multipart) -> parsed fields.

Neither the text nor the image nor the OCR output is ever logged or written to
disk: this module has no logger on purpose.
"""

from collections.abc import Callable

from fastapi import APIRouter, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from python_multipart.multipart import MultipartParser, parse_options_header

from app.api_models import ParseResponse
from app.deps import ServicesDep, SessionDep, load_settings
from app.errors import ApiError
from app.nzblnk import NzblnkPasswordError, find_nzblnk, nzblnk_password
from app.ocr import MAX_IMAGE_BYTES, OcrEngine, OcrError, OcrErrorCode
from app.parse_settings import LabelSettings
from app.parser import flag_ocr_ambiguities, parse_source
from app.password_label import password_from_labels
from app.schemas import ParsedFields, ParseTextRequest, ParseWarning

router = APIRouter(prefix="/api/parse", tags=["parse"])

IMAGE_FIELD = "image"

_OCR_STATUS: dict[OcrErrorCode, int] = {
    "image_too_large": 413,
    "image_too_many_pixels": 413,
    "image_invalid": 400,
    "image_format_unsupported": 415,
    "ocr_busy": 503,
    "ocr_timeout": 504,
    "ocr_unavailable": 503,
    "ocr_failed": 502,
}


async def read_image_part(request: Request) -> bytes:
    """Extract the `image` form part into memory with a hard cap (never to disk).

    Starlette's own form parser spools parts above 1 MB to a temporary file, which
    would violate "never written to disk": the streaming parser is driven here.
    """
    _, options = parse_options_header(request.headers.get("content-type", ""))
    boundary = options.get(b"boundary")
    if not boundary:
        raise ApiError(400, "bad_multipart", "Malformed multipart request")

    image = bytearray()
    state: dict[str, bool] = {"in_image": False, "seen": False}
    headers: dict[bytes, bytes] = {}
    current: list[bytes] = [b"", b""]

    def on_part_begin() -> None:
        headers.clear()
        state["in_image"] = False

    def on_header_field(data: bytes, start: int, end: int) -> None:
        current[0] += data[start:end]

    def on_header_value(data: bytes, start: int, end: int) -> None:
        current[1] += data[start:end]

    def on_header_end() -> None:
        headers[current[0].lower()] = current[1]
        current[0] = current[1] = b""

    def on_headers_finished() -> None:
        disposition = headers.get(b"content-disposition", b"")
        _, params = parse_options_header(disposition)
        if params.get(b"name") == IMAGE_FIELD.encode() and not state["seen"]:
            state["in_image"] = True
            state["seen"] = True

    def on_part_data(data: bytes, start: int, end: int) -> None:
        if state["in_image"]:
            image.extend(data[start:end])
            if len(image) > MAX_IMAGE_BYTES:
                raise ApiError(413, "image_too_large", "The image is larger than 10 MB.")

    def on_part_end() -> None:
        state["in_image"] = False

    parser = MultipartParser(
        boundary,
        {
            "on_part_begin": on_part_begin,
            "on_header_field": on_header_field,
            "on_header_value": on_header_value,
            "on_header_end": on_header_end,
            "on_headers_finished": on_headers_finished,
            "on_part_data": on_part_data,
            "on_part_end": on_part_end,
        },
    )
    try:
        async for chunk in request.stream():
            parser.write(chunk)
        parser.finalize()
    except ApiError:
        raise
    except Exception:
        raise ApiError(400, "bad_multipart", "Malformed multipart request") from None
    if not state["seen"]:
        raise ApiError(400, "image_missing", f"The '{IMAGE_FIELD}' part is required.")
    return bytes(image)


def _text_request(body: bytes) -> ParseTextRequest:
    try:
        return ParseTextRequest.model_validate_json(body)
    except ValidationError as error:
        errors = [
            {**item, "loc": ("body", *item["loc"])}
            for item in error.errors(include_input=False, include_url=False)
        ]
        raise RequestValidationError(errors) from None


def completeness(fields: ParsedFields) -> int:
    """Number of key fields a parse resolved (used to compare two OCR passes)."""
    return sum(
        (
            fields.subject is not None,
            bool(fields.groups),
            fields.title is not None,
            fields.post_date is not None,
            fields.category_label is not None,
        )
    )


async def read_screenshot(
    ocr: OcrEngine, image: bytes, parse: Callable[[str], ParsedFields]
) -> tuple[str, ParsedFields]:
    """OCR a screenshot, with a second, sparse pass when the subject or groups are missing.

    The sparse pass is kept only if it resolves strictly more key fields; the
    returned text is the one the returned fields come from (rule R3.10).
    """
    text = await ocr.extract_text(image)
    fields = parse(text)
    if fields.subject is not None and fields.groups:
        return text, flag_ocr_ambiguities(fields)
    sparse_text = await ocr.extract_text_sparse(image)
    sparse_fields = parse(sparse_text)
    if completeness(sparse_fields) > completeness(fields):
        return sparse_text, flag_ocr_ambiguities(sparse_fields)
    return text, flag_ocr_ambiguities(fields)


def with_nzblnk_password(text: str, fields: ParsedFields) -> tuple[ParsedFields, str | None]:
    """Take the reference password from the NZBLNK of the parsed text (rule R3.6, ADR 0017).

    Only when the link was used (`source == "nzblnk"`). A usable `p` is returned with the
    warning `password_from_nzblnk` (the user proofreads it); an unusable one is dropped
    with `nzblnk_password_invalid`. Used for pasted text and for the OCR text of a screenshot.
    """
    query = find_nzblnk(text)
    if fields.source != "nzblnk" or query is None:
        return fields, None
    try:
        password = nzblnk_password(query)
    except NzblnkPasswordError:
        return add_warning(fields, "nzblnk_password_invalid"), None
    if password is None:
        return fields, None
    return add_warning(fields, "password_from_nzblnk"), password


def with_label_password(
    text: str, fields: ParsedFields, labels: LabelSettings
) -> tuple[ParsedFields, str | None]:
    """Take the reference password from the forum password label (rule R3.6, ADR 0017).

    A usable value comes with the warning `password_from_label` (the user proofreads it); an
    unusable one is dropped with `password_label_invalid`.
    """
    found = password_from_labels(text, labels)
    if found.invalid:
        return add_warning(fields, "password_label_invalid"), None
    if found.value is None:
        return fields, None
    return add_warning(fields, "password_from_label"), found.value


def add_warning(fields: ParsedFields, warning: ParseWarning) -> ParsedFields:
    """Copy of `fields` with one more warning (once)."""
    if warning in fields.warnings:
        return fields
    return fields.model_copy(update={"warnings": [*fields.warnings, warning]})


@router.post("", response_model=ParseResponse)
async def parse(request: Request, services: ServicesDep, _: SessionDep) -> ParseResponse:
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in ("application/json", "multipart/form-data"):
        raise ApiError(
            415, "unsupported_media_type", "Send application/json or multipart/form-data."
        )
    settings = load_settings(services)
    now = services.now()

    def parse_text(text: str) -> ParsedFields:
        return parse_source(
            text, now, settings.categories.rules, settings.labels, settings.exclusions
        )

    if content_type == "application/json":
        text = _text_request(await request.body()).text
        fields, password = with_nzblnk_password(text, parse_text(text))
        if password is None:  # the NZBLNK `p` wins over the label (ADR 0017)
            fields, password = with_label_password(text, fields, settings.labels)
        return ParseResponse(fields=fields, ocr_text=None, reference_password=password)
    image = await read_image_part(request)
    try:
        ocr_text, fields = await read_screenshot(services.ocr, image, parse_text)
    except OcrError as error:
        raise ApiError(_OCR_STATUS[error.code], error.code, str(error)) from None
    finally:
        del image
    fields, password = with_nzblnk_password(ocr_text, fields)
    if password is None:  # the NZBLNK `p` wins over the label (ADR 0017)
        fields, password = with_label_password(ocr_text, fields, settings.labels)
    return ParseResponse(fields=fields, ocr_text=ocr_text, reference_password=password)
