"""Builds the `DownloadClient` of a kind from the saved settings (ADR 0022).

The active client (Settings > Download client, NZBGet by default) receives the new NZBs; an
entry already sent keeps talking to the client that accepted it, whatever the active one is.
"""

from dataclasses import dataclass

from app.download_client import DownloadClient
from app.nzbget_client import NzbgetClient, NzbgetPusher
from app.nzbget_progress import JsonRpcTransport
from app.sabnzbd_client import SabnzbdClient
from app.sabnzbd_http import SabnzbdTransport
from app.settings_models import AppSettings, ClientKind


@dataclass(frozen=True)
class DownloadClients:
    """The transports of every client (tests inject fakes)."""

    nzbget_pusher: NzbgetPusher
    nzbget_transport: JsonRpcTransport
    sabnzbd_transport: SabnzbdTransport

    def for_kind(self, kind: ClientKind, settings: AppSettings) -> DownloadClient:
        if kind == "sabnzbd":
            return SabnzbdClient(settings.sabnzbd, self.sabnzbd_transport)
        return NzbgetClient(settings.nzbget, self.nzbget_pusher, self.nzbget_transport)

    def active(self, settings: AppSettings) -> DownloadClient:
        return self.for_kind(settings.download_client.active, settings)

    def of_entry(self, kind: str | None, settings: AppSettings) -> DownloadClient:
        """The client an entry was sent to (`download_client`; NZBGet when unknown)."""
        return self.for_kind("sabnzbd" if kind == "sabnzbd" else "nzbget", settings)
