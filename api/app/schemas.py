"""Pydantic API models. Input and output models are kept separate.

No output model has a reference password field: it is accepted on queue entry
creation only (as a SecretStr) and never returned.
"""

from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from app.categories import CategoryTarget
from app.groups import MAX_GROUPS, normalize_groups
from app.search_window import (
    is_valid_post_timestamp,
    parse_post_day,
    timestamp_matches_day,
)
from app.validation import MAX_FIELD_LENGTH, check_field, check_source_text

ParseSource = Literal["nzblnk", "labels", "none"]

ParseWarning = Literal[
    "nzblnk_invalid",
    "groups_partially_invalid",
    "post_age_invalid",
    "post_date_invalid",
    "post_date_in_future",
    "category_unresolved",
    "field_invalid",
    "subject_ambiguous_characters",
    "post_time_from_age",
    "field_emptied_by_exclusions",
    "password_from_nzblnk",
    "nzblnk_password_invalid",
    "password_from_label",
    "password_label_invalid",
]

EmptiedField = Literal["subject", "title", "display_title", "groups", "category_label"]


class ParseTextRequest(BaseModel):
    """Pasted forum text to parse (newlines allowed)."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)

    @field_validator("text")
    @classmethod
    def _text_valid(cls, value: str) -> str:
        return check_source_text(value)


class ParsedFields(BaseModel):
    """Fields recognized in a source text; all optional and user-editable.

    Deliberately has no password field (extra="forbid" guards against adding one
    by mistake through model construction).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: str | None = None
    title: str | None = None
    groups: list[str] = Field(default_factory=list)
    poster: str | None = None
    post_age: str | None = None
    post_date: str | None = None
    """Post day as DD.MM.YYYY: NZBLNK `d`, else a date label, else deduced from the age."""
    post_timestamp: int | None = None
    """Absolute post time (Unix seconds, UTC): NZBLNK `d` as a timestamp (exact), else
    `now - age` rounded down to the minute (an estimate, flagged `post_time_from_age`)."""
    post_time: str | None = None
    """HH:MM wall-clock time of a date label with a time; no time zone (the browser's own)."""
    category_label: str | None = None
    category_target: CategoryTarget | None = None
    display_title: str | None = None
    languages: str | None = None
    source: ParseSource = "none"
    warnings: list[ParseWarning] = Field(default_factory=list)
    emptied_fields: list[EmptiedField] = Field(default_factory=list)
    """Fields left empty because the exclusions removed their whole value (ADR 0016)."""


class RunRequest(BaseModel):
    """A validated search launch request (form submission).

    Strict server-side validation whatever the frontend did: control characters
    refused, 300 chars max per field, groups normalized and whitelisted by shape.
    """

    # No model-wide str_strip_whitespace: it would also trim the SecretStr, silently
    # altering the reference password. Plain text fields are trimmed explicitly below.
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    subject: str = Field(min_length=1, max_length=MAX_FIELD_LENGTH)
    groups: list[str] = Field(min_length=1, max_length=MAX_GROUPS * 3)
    reference_password: SecretStr | None = Field(default=None, max_length=MAX_FIELD_LENGTH)
    """Optional (R1.1): absent, null or empty means the release has no password."""
    title: str | None = Field(default=None, max_length=MAX_FIELD_LENGTH)
    poster: str | None = Field(default=None, max_length=MAX_FIELD_LENGTH)
    post_date: str = Field(min_length=1, max_length=MAX_FIELD_LENGTH)
    """Mandatory post day, DD.MM.YYYY; the future check happens at launch time."""
    post_timestamp: int | None = Field(default=None, strict=True)
    """Optional post time as a Unix timestamp (seconds, UTC), converted by the browser from
    the user's local date and time. When set it refines the search window (R4.6)."""
    category_target: CategoryTarget = "none"
    category_label: str | None = Field(default=None, max_length=MAX_FIELD_LENGTH)
    """Forum category label, used only to apply a rule's own NZBGet category."""
    nzbget_category: str | None = Field(default=None, max_length=MAX_FIELD_LENGTH)
    """Optional NZBGet category forced for this search (else resolved from the Settings)."""

    @field_validator(
        "subject",
        "title",
        "poster",
        "post_date",
        "category_label",
        "nzbget_category",
        mode="before",
    )
    @classmethod
    def _trim_text_fields(cls, value: object) -> object:
        """Trim edge whitespace of plain text fields (never of the secret)."""
        return value.strip() if isinstance(value, str) else value

    @field_validator("subject", "title", "poster", "category_label", "nzbget_category")
    @classmethod
    def _text_fields_valid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        check_field(value, "field")
        return value or None

    @field_validator("reference_password", mode="before")
    @classmethod
    def _empty_password_is_none(cls, value: object) -> object:
        """An empty password means "no password" (never trimmed otherwise, R1.8)."""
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

    @field_validator("groups")
    @classmethod
    def _groups_valid(cls, value: list[str]) -> list[str]:
        for group in value:
            check_field(group, "group")
        return normalize_groups(value)

    @field_validator("post_date")
    @classmethod
    def _post_date_valid(cls, value: str) -> str:
        check_field(value, "post date")
        if parse_post_day(value) is None:
            raise ValueError("post date must be a valid DD.MM.YYYY date")
        return value

    @field_validator("post_timestamp")
    @classmethod
    def _post_timestamp_valid(cls, value: int | None, info: ValidationInfo) -> int | None:
        """10-digit Unix timestamp (R4.8) whose UTC day is within one day of the post day
        (local vs UTC day). Errors are located on `post_timestamp` so the UI names the field;
        `post_date` is declared before, so it is already validated in `info.data`."""
        if value is None:
            return None
        if not is_valid_post_timestamp(value):
            raise PydanticCustomError(
                "post_timestamp_out_of_range",
                "post timestamp must be a 10-digit Unix timestamp",
            )
        post_date = info.data.get("post_date")
        day = parse_post_day(post_date) if isinstance(post_date, str) else None
        if day is not None and not timestamp_matches_day(value, day):
            raise PydanticCustomError(
                "post_timestamp_mismatch",
                "post timestamp does not match the post date",
            )
        return value

    @model_validator(mode="after")
    def _default_title(self) -> RunRequest:
        """The release title defaults to the subject when not provided."""
        if self.title is None:
            self.title = self.subject
        return self


class QueueRequest(RunRequest):
    """Launch of a manual search from the search page: a queue entry (ADR 0013).

    The search fields are validated exactly like a search request (R1, R2, R4.8); `priority`
    asks for the entry to be processed right after the one in progress.
    """

    priority: bool = Field(default=False, strict=True)
