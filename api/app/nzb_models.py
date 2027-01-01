"""API models of the NZB files provided by the user (ADR 0018).

The NZB travels as base64 inside JSON (`nzb`), decoded with a 16 MiB cap; the file name is
display data only. The inspection answer carries the prefilled password, like the parse
answer carries the NZBLNK `p`: it goes back to the user who provided the file, nowhere else.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.categories import CategoryTarget
from app.nzb_upload import NzbWarning, TargetSource
from app.validation import MAX_FIELD_LENGTH, check_field

_MAX_ENCODED = (16 * 1024 * 1024 * 4) // 3 + 4


class NzbInspectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    nzb: str = Field(min_length=1, max_length=_MAX_ENCODED)
    filename: str | None = Field(default=None, max_length=1024)


class NzbSummaryOut(BaseModel):
    file_count: int
    total_bytes: int
    segment_count: int
    groups: list[str]
    posters: list[str]
    posted_at: datetime | None
    has_par2: bool


class NzbDuplicate(BaseModel):
    """The same NZB is already in the queue or its history (R22.7)."""

    item_id: int
    status: str
    triggered_at: str | None
    visible: bool
    """False when the entry was removed from the queue view (no link to it)."""


class NzbInspection(BaseModel):
    """Prefilled fields of an NZB file, for the user to check before adding it to the queue."""

    filename: str | None
    release: str
    reference_password: str | None
    """From the NZB `<meta type="password">`, else from a `{{password}}` file name."""
    category_label: str | None
    category_target: CategoryTarget
    target_source: TargetSource
    nzbget_category: str | None
    summary: NzbSummaryOut
    warnings: list[NzbWarning]
    duplicate: NzbDuplicate | None


class NzbQueueRequest(BaseModel):
    """Add an NZB file to the queue: sent to NZBGet without any search (R22.8)."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    nzb: str = Field(min_length=1, max_length=_MAX_ENCODED)
    filename: str | None = Field(default=None, max_length=1024)
    title: str = Field(min_length=1, max_length=MAX_FIELD_LENGTH)
    reference_password: SecretStr | None = Field(default=None, max_length=MAX_FIELD_LENGTH)
    category_target: CategoryTarget = "none"
    category_label: str | None = Field(default=None, max_length=MAX_FIELD_LENGTH)
    nzbget_category: str | None = Field(default=None, max_length=MAX_FIELD_LENGTH)
    priority: bool = Field(default=False, strict=True)

    @field_validator("title", "category_label", "nzbget_category", mode="before")
    @classmethod
    def _trim(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("title", "category_label", "nzbget_category")
    @classmethod
    def _text_valid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        check_field(value, "field")
        return value or None

    @field_validator("reference_password", mode="before")
    @classmethod
    def _empty_password_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("reference_password")
    @classmethod
    def _password_valid(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        secret = value.get_secret_value()
        if not secret.strip():
            raise ValueError("reference password cannot be blank")
        check_field(secret, "reference password")
        return value
