"""Safe retrieval of the single NZB file nzb-monkey-go saves into the run directory.

The binary (target EXECUTE) writes `<sanitized title>.nzb` into a directory that
Monkarr created beforehand. Only a lone regular file is accepted (never a
symlink, a FIFO, a device...), capped in size, read in memory and deleted at once.
"""

import contextlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path

MAX_NZB_BYTES = 64 * 1024 * 1024
NZB_SUFFIX = ".nzb"
_READ_CHUNK = 1024 * 1024


class NzbFileError(Exception):
    """The saved NZB cannot be accepted. `code` is stable; messages never contain file names."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, repr=False)
class RetrievedNzb:
    """The NZB bytes (held in memory only) and the name the binary gave the file."""

    file_name: str
    content: bytes

    def __repr__(self) -> str:
        return "RetrievedNzb(...)"


def read_single_nzb(directory: Path) -> RetrievedNzb:
    """Read, then delete, the only `*.nzb` of `directory`.

    Raises NzbFileError: `nzb_missing` (0 file), `nzb_multiple` (more than one),
    `nzb_unsafe` (symlink or not a regular file), `nzb_too_large`.
    """
    try:
        candidates = sorted(
            entry for entry in os.listdir(directory) if entry.lower().endswith(NZB_SUFFIX)
        )
    except OSError:
        raise NzbFileError("nzb_missing", "The search did not produce an NZB file") from None
    if not candidates:
        raise NzbFileError("nzb_missing", "The search did not produce an NZB file")
    if len(candidates) > 1:
        raise NzbFileError("nzb_multiple", "The search produced more than one NZB file")
    path = directory / candidates[0]
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise NzbFileError("nzb_unsafe", "The NZB file is not a regular file")
        if info.st_size > MAX_NZB_BYTES:
            raise NzbFileError("nzb_too_large", "The NZB file is too large")
        content = _read_capped(path)
    except OSError:
        raise NzbFileError("nzb_unsafe", "The NZB file cannot be read safely") from None
    finally:
        with contextlib.suppress(OSError):  # a directory cannot be unlinked: rmtree handles it
            path.unlink(missing_ok=True)  # never keep it on disk, whatever happened
    return RetrievedNzb(file_name=candidates[0], content=content)


def _read_capped(path: Path) -> bytes:
    """Open without following links (a swapped symlink fails), re-check, read at most the cap."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise NzbFileError("nzb_unsafe", "The NZB file is not a regular file")
        chunks: list[bytes] = []
        total = 0
        while chunk := handle.read(_READ_CHUNK):
            total += len(chunk)
            if total > MAX_NZB_BYTES:
                raise NzbFileError("nzb_too_large", "The NZB file is too large")
            chunks.append(chunk)
    return b"".join(chunks)
