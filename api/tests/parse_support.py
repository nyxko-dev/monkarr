"""Helpers of the parse labels and exclusions tests (fictional data only)."""

from typing import Any

from pydantic import ValidationError

from app.parse_settings import (
    ExclusionSettings,
    LabelSettings,
    default_labels,
)


def labels_with(ignored: list[str] | None = None, **fields: list[str]) -> LabelSettings:
    """The default labels with some fields (and optionally the ignored list) replaced."""
    data = default_labels().model_dump()
    data["fields"].update(fields)
    if ignored is not None:
        data["ignored"] = ignored
    return LabelSettings.model_validate(data)


def labels_errors(**fields: list[str]) -> list[dict[str, Any]]:
    """Validation errors of the default labels with some fields replaced (loc, type)."""
    data = default_labels().model_dump()
    ignored = fields.pop("ignored", None)
    data["fields"].update(fields)
    if ignored is not None:
        data["ignored"] = ignored
    try:
        LabelSettings.model_validate(data)
    except ValidationError as error:
        return [
            {"loc": item["loc"], "type": item["type"]}
            for item in error.errors(include_input=False, include_url=False)
        ]
    return []


def exclusions(*entries: str | tuple[str, bool]) -> ExclusionSettings:
    """Exclusions from texts (exact) or (pattern, regex) pairs."""
    return ExclusionSettings.model_validate(
        {
            "entries": [
                {"pattern": e, "regex": False}
                if isinstance(e, str)
                else {"pattern": e[0], "regex": e[1]}
                for e in entries
            ]
        }
    )
