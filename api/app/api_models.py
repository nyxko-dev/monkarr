"""Request and response models of the HTTP API that are not domain models.

Inputs and outputs are separate models. No output model carries a secret, a
password or a user-submitted value; input models hide their input in errors.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.client_profiles import ProfileId, VersionStatus
from app.schemas import ParsedFields
from app.validation import MAX_FIELD_LENGTH

_INPUT = ConfigDict(extra="forbid", hide_input_in_errors=True)


class LoginRequest(BaseModel):
    model_config = _INPUT

    username: str = Field(min_length=1, max_length=MAX_FIELD_LENGTH)
    password: SecretStr = Field(min_length=1, max_length=MAX_FIELD_LENGTH)


class PasswordChangeRequest(BaseModel):
    """Policy (length, difference...) is enforced by the auth service, not here."""

    model_config = _INPUT

    current_password: SecretStr = Field(min_length=1, max_length=MAX_FIELD_LENGTH)
    new_password: SecretStr = Field(min_length=1, max_length=2 * MAX_FIELD_LENGTH)
    confirm_password: SecretStr = Field(min_length=1, max_length=2 * MAX_FIELD_LENGTH)


class SessionInfo(BaseModel):
    """Session state; `csrf_token` is only present for an authenticated session."""

    authenticated: bool
    username: str | None = None
    csrf_token: str | None = None


class ParseResponse(BaseModel):
    """Parsed fields plus the raw OCR text (display only; None for a text request).

    `reference_password` is the `p` of a valid NZBLNK found in the pasted text or the OCR text
    (ADR 0017), else the value of the forum password label (ADR 0017).
    Never logged nor stored by the parse.
    """

    fields: ParsedFields
    ocr_text: str | None = None
    reference_password: str | None = None


ConnectionDiagnostic = Literal[
    "ok",
    "not_configured",
    "timeout",
    "connection_refused",
    "host_unreachable",
    "tls_certificate",
    "tls_error",
    "connection_closed",
    "unexpected_greeting",
    "too_many_connections",
    "auth_failed",
    "protocol_error",
    "http_error",
    "invalid_response",
    "rejected",
    "challenge_failed",
]


class ConnectionTestResult(BaseModel):
    """Sanitized outcome of a connection test: fixed codes and messages only."""

    ok: bool
    diagnostic_code: ConnectionDiagnostic
    message: str


class ClientTestResult(ConnectionTestResult):
    """Outcome of a download client test, with the sanitized client version and, for NZBGet and
    SABnzbd, the API profile used and how it was chosen (ADR 0024)."""

    version: str | None = None
    api_profile: ProfileId | None = None
    version_status: VersionStatus | None = None


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody


class AboutInfo(BaseModel):
    """Versions shown in the UI "About" menu (authenticated users only)."""

    version: str
    author: str | None
    nzb_monkey_go_version: str
