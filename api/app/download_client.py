"""The download client interface (ADR 0021): NZBGet or SABnzbd, one active at a time.

The queue worker, the download monitor and the queue routes only talk to a `DownloadClient`:
send an NZB, read where a download stands, stop it. Each implementation maps its own API onto
these calls and onto the shared `DownloadProgress`; it never logs, returns or raises anything
containing the NZB, a password or the credentials: outcomes are fixed diagnostic codes.

A sent entry records the client that accepted its NZB (`download_client`) and the client's id
of it (`download_id`, text: NZBGet's NZBID or SABnzbd's `nzo_id`), so switching the active
client never loses the follow-up or the stop of a download already sent.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from pydantic import SecretStr

from app.api_models import ConnectionDiagnostic
from app.download_models import DownloadPhase, DownloadProgress
from app.settings_models import ClientKind

CLIENT_LABELS: dict[ClientKind, str] = {"nzbget": "NZBGet", "sabnzbd": "SABnzbd"}
"""Product names, for the fixed log lines and error messages."""


@dataclass(frozen=True, repr=False)
class AppendRequest:
    """What to send. Holds the NZB and a secret: never log or serialize it."""

    title: str
    nzb: bytes
    category: str | None
    password: SecretStr | None
    force_duplicate: bool = False
    """True: the client's duplicate check is disabled (NZBGet `DupeMode` `FORCE`, ADR 0019).
    Only asked of a client that `supports_force_duplicate`."""

    def __repr__(self) -> str:
        return "AppendRequest(...)"


@dataclass(frozen=True)
class SendResult:
    """`download_id` is set when (and only when) `diagnostic` is "ok"."""

    diagnostic: ConnectionDiagnostic
    download_id: str | None = None


@dataclass(frozen=True)
class StopResult:
    """`ok`: the client stopped the download; `refused`: it does not have it in that state any
    more; any other value: the client could not be reached or read."""

    outcome: ConnectionDiagnostic | Literal["refused"]

    @property
    def ok(self) -> bool:
        return self.outcome == "ok"


class DownloadClientError(Exception):
    """The client could not be read; `diagnostic` is a fixed code (never server text)."""

    def __init__(self, diagnostic: ConnectionDiagnostic) -> None:
        super().__init__(diagnostic)
        self.diagnostic = diagnostic


class DownloadClient(Protocol):
    """One configured download client, bound to its saved settings."""

    @property
    def kind(self) -> ClientKind: ...

    @property
    def supports_force_duplicate(self) -> bool:
        """True when a duplicate the client deleted can be sent again with its check disabled."""
        ...

    def configured(self) -> bool:
        """True once the settings that authenticate Monkarr are saved."""
        ...

    async def send(self, request: AppendRequest) -> SendResult:
        """Add the NZB, once. Never raises for network or protocol problems."""
        ...

    async def find(self, download_id: str, now: datetime) -> DownloadProgress | None:
        """Where the download stands, or None when the client no longer has it at all.

        Raises DownloadClientError if the client cannot be read.
        """
        ...

    async def stop(self, download_id: str, phase: DownloadPhase | None) -> StopResult:
        """Stop the download (the way to do it depends on its `phase`; None: just sent).
        Never raises for network or protocol problems."""
        ...


def client_label(kind: str | None) -> str:
    """Product name of a client kind (NZBGet for an unknown value: the historical client)."""
    return CLIENT_LABELS["sabnzbd"] if kind == "sabnzbd" else CLIENT_LABELS["nzbget"]
