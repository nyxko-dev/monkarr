"""The NZB a search found: held in memory only, capped in size."""

from dataclasses import dataclass

MAX_NZB_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True, repr=False)
class RetrievedNzb:
    """The NZB bytes (held in memory only) and the file name derived from the release."""

    file_name: str
    content: bytes

    def __repr__(self) -> str:
        return "RetrievedNzb(...)"
