"""API error type and the JSON error envelope `{"error": {"code", "message"}}`.

Messages are fixed text chosen by the application: they never echo user input.
"""

from typing import Any

from fastapi import HTTPException


class ApiError(HTTPException):
    """HTTP error with a stable machine-readable `code`.

    Subclasses FastAPI's HTTPException so that FastAPI's body parsing re-raises it
    untouched (it would otherwise turn any other exception into a generic 400).
    """

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, detail=message, headers=headers)
        self.code = code
        self.message = message
        self.details = details
        """Optional fixed, non-sensitive machine-readable data (e.g. a diagnostic code)."""


_STATUS_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "too_many_requests",
}


def error_payload(
    code: str, message: str, details: dict[str, Any] | None = None
) -> dict[str, dict[str, Any]]:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return {"error": error}


def default_code(status_code: int) -> str:
    return _STATUS_CODES.get(status_code, "error")
