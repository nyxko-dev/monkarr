"""Settings of the forum text parser: label aliases (ADR 0017) and exclusions (ADR 0016).

Both sections are replaced as a whole by an update. Their validation errors are located on the
offending alias or pattern and carry a fixed code; no message ever echoes a value.
"""

import re
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from app.label_defaults import IGNORED_LABELS, LABELS, fold_text
from app.label_matcher import LabelKey
from app.validation import has_control_chars

LABEL_FIELDS: tuple[str, ...] = (
    "release",
    "subject",
    "category",
    "languages",
    "poster",
    "post_age",
    "post_date",
    "groups",
    "password",
)
"""Fields of the forum text with labels, in the order of the default labels."""
REQUIRED_LABEL_FIELDS: tuple[str, ...] = ("subject", "groups")
MAX_ALIAS_LENGTH = 80
MAX_ALIASES_PER_FIELD = 20
MAX_IGNORED_LABELS = 100
LABEL_SEPARATORS = ":：;"
MAX_EXCLUSIONS = 100
MAX_EXCLUSION_LENGTH = 200

ERROR_LABELS_REQUIRED = "labels_required"
ERROR_LABELS_DUPLICATE = "labels_duplicate"
ERROR_LABELS_SEPARATOR = "labels_separator"
ERROR_LABELS_BLANK = "labels_blank"
ERROR_LABELS_CONTROL = "labels_control_character"
ERROR_EXCLUSION_CONTROL = "exclusion_control_character"
ERROR_EXCLUSION_INVALID_REGEX = "exclusion_invalid_regex"
ERROR_EXCLUSION_EMPTY_MATCH = "exclusion_empty_match"

_BASE_CONFIG = ConfigDict(extra="forbid", hide_input_in_errors=True)


def _alias(value: str) -> str:
    if has_control_chars(value):
        raise PydanticCustomError(
            ERROR_LABELS_CONTROL, "A label must not contain control characters"
        )
    if any(ch in LABEL_SEPARATORS for ch in value):
        raise PydanticCustomError(
            ERROR_LABELS_SEPARATOR, "A label must not contain a colon or a semicolon"
        )
    if not fold_text(value).split():
        raise PydanticCustomError(ERROR_LABELS_BLANK, "A label must not be blank")
    return value


Alias = Annotated[str, Field(min_length=1, max_length=MAX_ALIAS_LENGTH), AfterValidator(_alias)]
Aliases = Annotated[list[Alias], Field(max_length=MAX_ALIASES_PER_FIELD)]


def comparison_form(alias: str) -> str:
    """Alias as the parser compares it: folded (case, accents) and without spaces."""
    return "".join(fold_text(alias).split())


def _located(title: str, errors: list[tuple[str, tuple[str | int, ...], str]]) -> ValidationError:
    return ValidationError.from_exception_data(
        title,
        [
            {"type": PydanticCustomError(code, message), "loc": loc, "input": None}
            for code, loc, message in errors
        ],
    )


class LabelFields(BaseModel):
    """Ordered label aliases of each field of the forum text."""

    model_config = _BASE_CONFIG

    release: Aliases
    subject: Aliases
    category: Aliases
    languages: Aliases
    poster: Aliases
    post_age: Aliases
    post_date: Aliases
    groups: Aliases
    password: Aliases
    """Optional (ADR 0017): its value fills the reference password, never another field."""


class LabelSettings(BaseModel):
    """Forum labels recognised per field, plus the labels whose value is ignored."""

    model_config = _BASE_CONFIG

    fields: LabelFields
    ignored: Annotated[list[Alias], Field(max_length=MAX_IGNORED_LABELS)]

    @model_validator(mode="after")
    def _check(self) -> LabelSettings:
        errors: list[tuple[str, tuple[str | int, ...], str]] = []
        for name in REQUIRED_LABEL_FIELDS:
            if not getattr(self.fields, name):
                errors.append((ERROR_LABELS_REQUIRED, ("fields", name), "This field needs a label"))
        # An alias spelled twice inside one list (the defaults hold "Categorie" next to
        # "Catégorie") is harmless; the same alias in two lists would be ambiguous.
        owner: dict[str, str] = {}
        places: list[tuple[str, tuple[str | int, ...], str]] = [
            (name, ("fields", name, index), alias)
            for name in LABEL_FIELDS
            for index, alias in enumerate(getattr(self.fields, name))
        ]
        places += [
            ("ignored", ("ignored", index), alias) for index, alias in enumerate(self.ignored)
        ]
        for list_name, loc, alias in places:
            first = owner.setdefault(comparison_form(alias), list_name)
            if first != list_name:
                errors.append((ERROR_LABELS_DUPLICATE, loc, "This label is already used"))
        if errors:
            raise _located("LabelSettings", errors)
        return self

    def cache_key(self) -> LabelKey:
        """Hashable content, the key of the cached label regex."""
        fields = tuple((name, tuple(getattr(self.fields, name))) for name in LABEL_FIELDS)
        return fields, tuple(self.ignored)


def migrate_saved_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Saved `fields` in the current shape: a former `titre` list joins the release aliases.

    The aliases of the removed display-title field are appended after the release ones,
    skipping those already there (same comparison as the parser), and only as many as fit
    in the limit of a list: the release aliases always stay.
    """
    if "titre" not in fields:
        return fields
    migrated = {name: value for name, value in fields.items() if name != "titre"}
    release = list(migrated.get("release", []))
    known = {comparison_form(alias) for alias in release if isinstance(alias, str)}
    for alias in fields["titre"]:
        if len(release) >= MAX_ALIASES_PER_FIELD:
            break
        if isinstance(alias, str) and comparison_form(alias) not in known:
            known.add(comparison_form(alias))
            release.append(alias)
    migrated["release"] = release
    return migrated


def default_label_fields() -> LabelFields:
    return LabelFields.model_validate({name: list(LABELS[name]) for name in LABEL_FIELDS})


def default_labels() -> LabelSettings:
    """Today's `LABELS` and `IGNORED_LABELS`: parsing is unchanged until the user edits them."""
    return LabelSettings(fields=default_label_fields(), ignored=list(IGNORED_LABELS))


def compile_exclusion(pattern: str, regex: bool) -> re.Pattern[str]:
    """Case-insensitive pattern of one exclusion (an exact text is escaped)."""
    return re.compile(pattern if regex else re.escape(pattern), re.IGNORECASE)


class ExclusionEntry(BaseModel):
    """One exclusion: an exact text or a regular expression, case ignored."""

    model_config = _BASE_CONFIG

    pattern: Annotated[str, Field(min_length=1, max_length=MAX_EXCLUSION_LENGTH)]
    regex: bool = False

    @field_validator("pattern")
    @classmethod
    def _no_control(cls, value: str) -> str:
        if has_control_chars(value):
            raise PydanticCustomError(
                ERROR_EXCLUSION_CONTROL, "A pattern must not contain control characters"
            )
        return value

    @model_validator(mode="after")
    def _regex_usable(self) -> ExclusionEntry:
        if not self.regex:
            return self
        try:
            compiled = compile_exclusion(self.pattern, True)
        except re.error, RecursionError, OverflowError:
            raise _located(
                "ExclusionEntry",
                [(ERROR_EXCLUSION_INVALID_REGEX, ("pattern",), "Not a valid regular expression")],
            ) from None
        if compiled.search("") is not None:
            raise _located(
                "ExclusionEntry",
                [(ERROR_EXCLUSION_EMPTY_MATCH, ("pattern",), "The pattern matches the empty text")],
            )
        return self


class ExclusionSettings(BaseModel):
    """Ordered exclusion list applied to the parsed values."""

    model_config = _BASE_CONFIG

    entries: Annotated[list[ExclusionEntry], Field(max_length=MAX_EXCLUSIONS)]


def default_exclusions() -> ExclusionSettings:
    return ExclusionSettings(entries=[])
