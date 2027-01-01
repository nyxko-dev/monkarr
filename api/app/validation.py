"""Shared validation rules for user-supplied text.

These checks are applied server-side to every user field, whatever the
frontend already validated (see docs/domain/rules.md).
"""

import ipaddress
import re
import unicodedata
from urllib.parse import urlsplit

MAX_FIELD_LENGTH = 300
"""Maximum length of any single user text field."""

MAX_SOURCE_TEXT_LENGTH = 20_000
"""Maximum length of a pasted forum text (or OCR output) sent to the parser."""

SOURCE_TEXT_ALLOWED_CONTROLS = frozenset("\n\r\t")
"""Control characters tolerated in source text only (line separators, tabs)."""


def has_control_chars(value: str, allowed: frozenset[str] = frozenset()) -> bool:
    """Return True if `value` holds a Unicode control character (category Cc).

    `allowed` lists control characters to tolerate (e.g. newlines in source text).
    """
    return any(unicodedata.category(ch) == "Cc" and ch not in allowed for ch in value)


def check_field(value: str, field_name: str) -> str:
    """Validate a single-line user field: no control chars, at most 300 chars.

    Error messages name the field only and never echo the value, which may be secret.
    """
    if len(value) > MAX_FIELD_LENGTH:
        raise ValueError(f"{field_name} must be at most {MAX_FIELD_LENGTH} characters")
    if has_control_chars(value):
        raise ValueError(f"{field_name} must not contain control characters")
    return value


MAX_URL_LENGTH = 2000


def is_http_url(value: str) -> bool:
    """True for an http(s) URL with a host and a valid port."""
    try:
        parts = urlsplit(value)
        _ = parts.port
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def check_http_url(value: str, field_name: str) -> str:
    """Validate a single-line http(s) URL without credentials (never echoed)."""
    if len(value) > MAX_URL_LENGTH or has_control_chars(value) or value != value.strip():
        raise ValueError(f"{field_name} must be a single-line http(s) URL")
    if not is_http_url(value):
        raise ValueError(f"{field_name} must be an http or https URL")
    parts = urlsplit(value)
    if parts.username is not None or parts.password is not None:
        raise ValueError(f"{field_name} must not contain credentials")
    return value


def check_source_text(value: str) -> str:
    """Validate a pasted source text: newlines/tabs allowed, other controls refused."""
    if len(value) > MAX_SOURCE_TEXT_LENGTH:
        raise ValueError(f"text must be at most {MAX_SOURCE_TEXT_LENGTH} characters")
    if has_control_chars(value, SOURCE_TEXT_ALLOWED_CONTROLS):
        raise ValueError("text must not contain control characters")
    return value


_HOST_LABEL_RE = re.compile(r"^(?!-)[A-Za-z0-9-]{1,63}(?<!-)$")
MAX_HOST_LENGTH = 253


def check_host(value: str, field_name: str = "host") -> str:
    """Validate a network host: a hostname or an IP address, nothing else.

    No scheme, port, path, credentials or whitespace. Hostnames follow RFC 1123
    labels; a purely numeric last label is refused (it is a malformed IPv4).
    The error never echoes the value.
    """
    message = f"{field_name} must be a hostname or an IP address (no scheme, port or spaces)"
    if not value or len(value) > MAX_HOST_LENGTH or "%" in value:
        raise ValueError(message)
    try:
        ipaddress.ip_address(value)
    except ValueError:
        labels = value.split(".")
        if labels[-1].isdigit() or not all(_HOST_LABEL_RE.match(label) for label in labels):
            raise ValueError(message) from None
    return value
