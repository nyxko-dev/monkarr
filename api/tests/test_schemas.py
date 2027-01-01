"""Unit tests for the run request model (server-side form validation)."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas import ParseTextRequest, RunRequest


def valid_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "subject": "SUJET-FICTIF-EXEMPLE-000",
        "groups": ["a.b.example", "alt.binaries.example.series"],
        "reference_password": "MDP-FICTIF",
        "category_target": "sonarr",
        "post_date": "05.12.2025",
    }
    payload.update(overrides)
    return payload


def test_minimal_request_is_valid() -> None:
    request = RunRequest.model_validate(valid_payload())
    assert request.groups == ["alt.binaries.example", "alt.binaries.example.series"]


def test_title_defaults_to_subject() -> None:
    assert RunRequest.model_validate(valid_payload()).title == "SUJET-FICTIF-EXEMPLE-000"


def test_blank_title_defaults_to_subject() -> None:
    assert RunRequest.model_validate(valid_payload(title="  ")).title == "SUJET-FICTIF-EXEMPLE-000"


@pytest.mark.parametrize("missing", ["subject", "groups", "post_date"])
def test_mandatory_fields_are_required(missing: str) -> None:
    payload = valid_payload()
    del payload[missing]
    with pytest.raises(ValidationError):
        RunRequest.model_validate(payload)


def test_blank_reference_password_is_rejected() -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(valid_payload(reference_password="   "))


def test_reference_password_is_masked_in_repr_and_dump() -> None:
    request = RunRequest.model_validate(valid_payload())
    assert "MDP-FICTIF" not in repr(request)
    assert "MDP-FICTIF" not in request.model_dump_json()


def test_validation_error_message_never_echoes_the_password() -> None:
    with pytest.raises(ValidationError) as exc_info:
        RunRequest.model_validate(valid_payload(reference_password="MDP-FICTIF\x00" + "y" * 300))
    assert "MDP-FICTIF" not in str(exc_info.value)


def test_validation_error_details_without_input_never_echo_the_password() -> None:
    # The API layer must always serialize errors with include_input=False.
    with pytest.raises(ValidationError) as exc_info:
        RunRequest.model_validate(valid_payload(reference_password="MDP-FICTIF\x00" + "y" * 300))
    assert "MDP-FICTIF" not in str(exc_info.value.errors(include_input=False, include_url=False))


@pytest.mark.parametrize("field", ["subject", "title", "poster"])
def test_field_over_300_characters_is_rejected(field: str) -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(valid_payload(**{field: "x" * 301}))


@pytest.mark.parametrize("field", ["subject", "title", "poster"])
def test_control_characters_are_rejected(field: str) -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(valid_payload(**{field: "abc\ndef"}))


def test_invalid_group_is_rejected() -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(valid_payload(groups=["alt.binaries.example", "pas un groupe"]))


def test_unknown_category_target_is_rejected() -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(valid_payload(category_target="lidarr"))


def test_category_target_defaults_to_none() -> None:
    payload = valid_payload()
    del payload["category_target"]
    assert RunRequest.model_validate(payload).category_target == "none"


@pytest.mark.parametrize("value", ["5.12.2025", "2025-12-05", "05/12/2025 10:00", "3 jours"])
def test_post_date_must_be_day_month_year(value: str) -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(valid_payload(post_date=value))


def test_post_age_is_not_a_run_field() -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(valid_payload(post_age="3 jours"))


def test_unparseable_post_date_is_rejected() -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(valid_payload(post_date="31.02.2026"))


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(valid_payload(command="--debug"))


def test_parse_request_accepts_multiline_text() -> None:
    assert ParseTextRequest(text="a\nb").text == "a\nb"


def test_parse_request_rejects_control_characters() -> None:
    with pytest.raises(ValidationError):
        ParseTextRequest(text="a\x00b")


def test_category_label_rejects_control_characters() -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(valid_payload(category_label="Séries\x00"))


def test_reference_password_keeps_edge_spaces() -> None:
    # A secret is passed to the binary exactly as typed: no silent trimming.
    request = RunRequest.model_validate(valid_payload(reference_password="  MDP-FICTIF  "))
    assert request.reference_password is not None
    assert request.reference_password.get_secret_value() == "  MDP-FICTIF  "


def test_text_fields_are_still_trimmed() -> None:
    request = RunRequest.model_validate(
        valid_payload(subject="  SUJET-FICTIF  ", post_date=" 05.12.2025 ")
    )
    assert (request.subject, request.post_date) == ("SUJET-FICTIF", "05.12.2025")


# --- optional reference password (R1.1) ------------------------------------------------------


def test_reference_password_may_be_absent() -> None:
    payload = valid_payload()
    del payload["reference_password"]
    assert RunRequest.model_validate(payload).reference_password is None


def test_null_reference_password_means_no_password() -> None:
    request = RunRequest.model_validate(valid_payload(reference_password=None))
    assert request.reference_password is None


def test_empty_reference_password_means_no_password() -> None:
    request = RunRequest.model_validate(valid_payload(reference_password=""))
    assert request.reference_password is None


def test_reference_password_with_inner_spaces_is_kept_verbatim() -> None:
    request = RunRequest.model_validate(valid_payload(reference_password="mon mot  de passe"))
    assert request.reference_password is not None
    assert request.reference_password.get_secret_value() == "mon mot  de passe"


def _error_types(payload: dict[str, Any]) -> list[str]:
    with pytest.raises(ValidationError) as caught:
        RunRequest.model_validate(payload)
    return [error["type"] for error in caught.value.errors()]


def test_post_timestamp_is_optional() -> None:
    assert RunRequest.model_validate(valid_payload()).post_timestamp is None


def test_post_timestamp_null_is_accepted() -> None:
    assert RunRequest.model_validate(valid_payload(post_timestamp=None)).post_timestamp is None


def test_post_timestamp_is_accepted() -> None:
    request = RunRequest.model_validate(valid_payload(post_timestamp=1764936000))  # 2025-12-05
    assert request.post_timestamp == 1764936000


@pytest.mark.parametrize("value", [999_999_999, 10_000_000_000, 0, -1])
def test_post_timestamp_out_of_range_is_rejected(value: int) -> None:
    assert _error_types(valid_payload(post_timestamp=value)) == ["post_timestamp_out_of_range"]


def test_post_timestamp_must_be_an_integer() -> None:
    assert _error_types(valid_payload(post_timestamp="1764936000")) == ["int_type"]


def test_post_timestamp_two_days_from_the_post_date_is_rejected() -> None:
    # 2025-12-07 12:00 UTC against a post date of 05.12.2025.
    assert _error_types(valid_payload(post_timestamp=1765108800)) == ["post_timestamp_mismatch"]


def test_post_timestamp_one_day_from_the_post_date_is_accepted() -> None:
    # 2025-12-06 02:00 UTC against a post date of 05.12.2025 (local day behind UTC).
    assert RunRequest.model_validate(valid_payload(post_timestamp=1764986400)).post_timestamp
