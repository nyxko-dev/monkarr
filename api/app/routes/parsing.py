"""POST /api/settings/parsing/preview: try unsaved labels and exclusions on a pasted text.

Nothing is saved and nothing leaves the server. Like `routes/parse.py` this module has no
logger on purpose: the pasted text is never logged.
"""

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api_models import ParseResponse
from app.deps import ServicesDep, SessionDep, load_settings
from app.parse_settings import ExclusionSettings, LabelSettings
from app.parser import parse_source
from app.routes.parse import with_label_password
from app.validation import check_source_text

router = APIRouter(prefix="/api/settings/parsing", tags=["settings"])


class ParsingPreviewRequest(BaseModel):
    """A pasted text and, optionally, the unsaved labels and exclusions to try on it."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    text: str = Field(min_length=1)
    labels: LabelSettings | None = None
    """Absent: the saved labels."""
    exclusions: ExclusionSettings | None = None
    """Absent: the saved exclusions."""

    @field_validator("text")
    @classmethod
    def _text_valid(cls, value: str) -> str:
        return check_source_text(value)


@router.post("/preview", response_model=ParseResponse)
async def preview(
    request: ParsingPreviewRequest, services: ServicesDep, _: SessionDep
) -> ParseResponse:
    settings = load_settings(services)
    labels = settings.labels if request.labels is None else request.labels
    exclusions = settings.exclusions if request.exclusions is None else request.exclusions
    fields = parse_source(
        request.text,
        services.now(),
        settings.categories.rules,
        labels,
        exclusions,
    )
    fields, password = with_label_password(request.text, fields, labels)
    return ParseResponse(fields=fields, ocr_text=None, reference_password=password)
