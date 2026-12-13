"""NZB files provided by the user on the new download page (ADR 0018).

The file comes from the browser and is untrusted: it is decoded with a size cap, parsed by
the hardened NZB parser (no DOCTYPE, no entity), and only short cleaned strings leave this
module. From it Monkarr prefills as much as it can for the user to check: the release name,
the reference password, the category and the summary shown next to the form.

Never logs the file name, its content or the password: this module has no logger on purpose.
"""

import base64
import binascii
import hashlib
import re
import zlib
from dataclasses import dataclass, field
from typing import Literal

from app.categories import CategoryTarget, match_rule
from app.nzb_summary import NzbParseError, NzbSummary, read_head, summarize_nzb
from app.run_spec import resolve_category
from app.settings_models import AppSettings
from app.validation import MAX_FIELD_LENGTH, has_control_chars

MAX_UPLOAD_NZB_BYTES = 16 * 1024 * 1024
"""Largest NZB a user may provide (16 MiB, decoded)."""

NZB_SUFFIX = ".nzb"
_FILENAME_PASSWORD = re.compile(r"^(?P<name>.*?)\s*\{\{(?P<password>[^{}]+)\}\}\s*$")
"""Common convention: `Release.Name{{password}}.nzb` carries the password in its name."""
_SERIES = re.compile(r"(?i)(?<![a-z0-9])(s\d{1,2}(e\d{1,3})?|\d{1,2}x\d{2,3})(?![a-z0-9])")
_YEAR = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)")

TargetSource = Literal["meta", "guess", "none"]
"""Where the prefilled category target comes from: the NZB's own category matched by a
category rule, a guess on the release name, or nothing (the user chooses)."""

NzbWarning = Literal[
    "nzb_password_from_meta",
    "nzb_password_from_filename",
    "nzb_password_invalid",
    "nzb_category_guessed",
    "nzb_duplicate",
]


class NzbUploadError(Exception):
    """The provided NZB is refused; `code` is stable and the message never quotes the file."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class NzbPrefill:
    """What Monkarr fills in from an NZB. Holds the password: never log it."""

    release: str
    password: str | None = field(repr=False)
    category_label: str | None
    category_target: CategoryTarget
    target_source: TargetSource
    nzbget_category: str | None
    summary: NzbSummary
    sha256: str
    warnings: tuple[NzbWarning, ...]


def decode_nzb(encoded: str) -> bytes:
    """The NZB bytes of a base64 string; refuses a malformed or too large value."""
    if len(encoded) > (MAX_UPLOAD_NZB_BYTES * 4) // 3 + 4:
        raise NzbUploadError("nzb_too_large", "The NZB file is larger than 16 MiB.")
    try:
        content = base64.b64decode(encoded, validate=True)
    except binascii.Error, ValueError:
        raise NzbUploadError("nzb_invalid", "The NZB file could not be read.") from None
    if not content:
        raise NzbUploadError("nzb_invalid", "The NZB file is empty.")
    if len(content) > MAX_UPLOAD_NZB_BYTES:
        raise NzbUploadError("nzb_too_large", "The NZB file is larger than 16 MiB.")
    return content


def clean_filename(filename: str | None) -> str | None:
    """The provided file name as a single safe line (display only), or None."""
    if not filename:
        return None
    base = filename.replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(" " if has_control_chars(ch) else ch for ch in base)
    return " ".join(base.split())[:MAX_FIELD_LENGTH] or None


def split_filename(filename: str | None) -> tuple[str | None, str | None]:
    """(release name, password) read from a file name: `.nzb` and a `{{password}}` removed."""
    name = clean_filename(filename)
    if name is None:
        return None, None
    if name.lower().endswith(NZB_SUFFIX):
        name = name[: -len(NZB_SUFFIX)]
    match = _FILENAME_PASSWORD.match(name)
    if match:
        return match["name"].strip() or None, match["password"].strip() or None
    return name.strip() or None, None


def guess_target(release: str) -> CategoryTarget:
    """Sonarr for a season/episode marker (S01, S01E02, 1x02), Radarr for a year, else none."""
    if _SERIES.search(release):
        return "sonarr"
    if _YEAR.search(release):
        return "radarr"
    return "none"


def _password_ok(value: str | None) -> bool:
    return (
        value is not None
        and bool(value.strip())
        and len(value) <= MAX_FIELD_LENGTH
        and not has_control_chars(value)
    )


def inspect_nzb(content: bytes, filename: str | None, settings: AppSettings) -> NzbPrefill:
    """Validate an NZB and prefill the fields of the form (R22.3 to R22.6).

    Raises NzbUploadError for a document that is not a usable NZB. CPU-bound: call it off the
    event loop for a large file.
    """
    try:
        summary = summarize_nzb(content)
        head = read_head(content)
    except NzbParseError as error:
        raise NzbUploadError(error.code, str(error)) from None
    warnings: list[NzbWarning] = []
    file_release, file_password = split_filename(filename)
    release = head.name or file_release or summary.largest_file_subject or "NZB"
    password: str | None = None
    if head.password is not None:
        if _password_ok(head.password):
            password = head.password
            warnings.append("nzb_password_from_meta")
        else:
            warnings.append("nzb_password_invalid")
    if password is None and file_password is not None:
        if _password_ok(file_password):
            password = file_password
            warnings.append("nzb_password_from_filename")
        elif "nzb_password_invalid" not in warnings:
            warnings.append("nzb_password_invalid")
    rule = match_rule(head.category, settings.categories.rules) if head.category else None
    target: CategoryTarget
    source: TargetSource
    if rule is not None:
        target, source = rule.target, "meta"
    else:
        target = guess_target(release)
        source = "guess" if target != "none" else "none"
        if source == "guess":
            warnings.append("nzb_category_guessed")
    return NzbPrefill(
        release=release[:MAX_FIELD_LENGTH],
        password=password,
        category_label=head.category,
        category_target=target,
        target_source=source,
        nzbget_category=resolve_category(settings, target, head.category),
        summary=summary,
        sha256=hashlib.sha256(content).hexdigest(),
        warnings=tuple(warnings),
    )


def pack_nzb(content: bytes) -> bytes:
    """Compress an NZB before it is encrypted for storage (XML shrinks several times)."""
    return zlib.compress(content, 6)


def unpack_nzb(packed: bytes) -> bytes:
    """Inverse of `pack_nzb`, capped so that a damaged value cannot expand without limit."""
    inflater = zlib.decompressobj()
    content = inflater.decompress(packed, MAX_UPLOAD_NZB_BYTES + 1)
    if len(content) > MAX_UPLOAD_NZB_BYTES or not inflater.eof:
        raise NzbUploadError("nzb_invalid", "The stored NZB is damaged.")
    return content
