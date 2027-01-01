"""Builds the `DownloadClient` of a kind from the saved settings (ADR 0022, ADR 0024).

The active client (Settings > Download client, NZBGet by default) receives the new NZBs; an
entry already sent keeps talking to the client that accepted it, whatever the active one is.

The implementation is chosen by API profile (`client_profiles`): the profile forced in the
client's settings, or the one matching the version the client reports. The version is read
once and cached (`ClientVersionCache`); reading it never blocks a send.
"""

import asyncio
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from app.client_profiles import ProfileId, ProfileResolution, resolve
from app.download_client import DownloadClient, DownloadClientError
from app.nzbget_client import NzbgetClient, NzbgetPusher, nzbget_configured
from app.nzbget_progress import JsonRpcTransport
from app.sabnzbd_client import SabnzbdClient, sabnzbd_configured
from app.sabnzbd_http import SabnzbdTransport, SabRequest, decode_reply
from app.settings_models import AppSettings, ClientKind, NzbgetSettings, SabnzbdSettings

VERSION_TTL_SECONDS = 3600.0
"""A version read is trusted this long, then read again (the client may have been upgraded)."""
UNDETECTED_TTL_SECONDS = 300.0
"""After a failed read, the next attempt waits this long (no extra call before every send)."""
VERSION_TIMEOUT_SECONDS = 3.0
"""Longest wait for the version before a send: the send then goes on with the newest profile."""
DETECT_WAIT = VERSION_TIMEOUT_SECONDS + 0.5
"""Bound of the whole read, whatever the transport does (a hanging client)."""
_MAX_VERSION_BYTES = 64 * 1024
_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_~-]{0,31}$")


def clean_version(value: object) -> str | None:
    """A reported version that looks like one, else None (server text is never kept)."""
    return value if isinstance(value, str) and _VERSION_RE.match(value) else None


def _connection_key(kind: ClientKind, settings: AppSettings) -> str:
    """What identifies the client instance: a change of it forgets the version read."""
    if kind == "sabnzbd":
        s = settings.sabnzbd
        return f"sabnzbd|{s.host}|{s.port}|{s.ssl}|{s.url_base}"
    n = settings.nzbget
    return f"nzbget|{n.host}|{n.port}|{n.ssl}"


@dataclass
class _Entry:
    key: str
    version: str | None
    until: float


@dataclass
class ClientVersionCache:
    """Version last read per client, keyed by its connection settings (in memory only)."""

    clock: Callable[[], float] = time.monotonic
    _entries: dict[ClientKind, _Entry] = field(default_factory=dict)
    reading: set[ClientKind] = field(default_factory=set)
    """Clients whose version is being read."""

    def remember(self, kind: ClientKind, settings: AppSettings, version: str | None) -> None:
        ttl = VERSION_TTL_SECONDS if version is not None else UNDETECTED_TTL_SECONDS
        self._entries[kind] = _Entry(_connection_key(kind, settings), version, self.clock() + ttl)

    def lookup(self, kind: ClientKind, settings: AppSettings) -> tuple[bool, str | None]:
        """(known, version): known is False when the client must be asked again."""
        entry = self._entries.get(kind)
        if entry is None or entry.key != _connection_key(kind, settings):
            return False, None
        if self.clock() >= entry.until:
            return False, None
        return True, entry.version


ClientFactory = Callable[["DownloadClients", AppSettings], DownloadClient]

CLIENT_FACTORIES: dict[ProfileId, ClientFactory] = {
    "nzbget-26": lambda c, s: NzbgetClient(s.nzbget, c.nzbget_pusher, c.nzbget_transport),
    "sabnzbd-5": lambda c, s: SabnzbdClient(s.sabnzbd, c.sabnzbd_transport),
}
"""The implementation behind each API profile; a new profile adds its own here."""


async def _nzbget_version(transport: JsonRpcTransport, settings: NzbgetSettings) -> str | None:
    payload = json.dumps({"version": "1.1", "id": 0, "method": "version", "params": []})
    reply = await transport(
        settings, payload.encode(), VERSION_TIMEOUT_SECONDS, max_bytes=_MAX_VERSION_BYTES
    )
    if reply.diagnostic != "ok" or reply.body is None:
        return None
    try:
        data = json.loads(reply.body)
    except ValueError:
        return None
    return clean_version(data.get("result")) if isinstance(data, dict) else None


async def _sabnzbd_version(transport: SabnzbdTransport, settings: SabnzbdSettings) -> str | None:
    reply = await transport(
        settings,
        SabRequest((("mode", "version"),)),
        VERSION_TIMEOUT_SECONDS,
        max_bytes=_MAX_VERSION_BYTES,
    )
    try:
        return clean_version(decode_reply(reply).get("version"))
    except DownloadClientError:
        return None


@dataclass(frozen=True)
class DownloadClients:
    """The transports of every client (tests inject fakes) and the versions read."""

    nzbget_pusher: NzbgetPusher
    nzbget_transport: JsonRpcTransport
    sabnzbd_transport: SabnzbdTransport
    versions: ClientVersionCache = field(default_factory=ClientVersionCache)

    def resolution(self, kind: ClientKind, settings: AppSettings) -> ProfileResolution:
        """The API profile from the setting and the cached version (no call to the client)."""
        choice = settings.sabnzbd.api_profile if kind == "sabnzbd" else settings.nzbget.api_profile
        _, version = self.versions.lookup(kind, settings)
        return resolve(kind, choice, version)

    async def detect(self, kind: ClientKind, settings: AppSettings) -> ProfileResolution:
        """Read the client's version unless it is cached, then resolve its API profile.

        Never raises: a client that cannot be read (or is not configured) is `undetected`.
        """
        known, _ = self.versions.lookup(kind, settings)
        if not known and kind not in self.versions.reading:
            # One read at a time per client; a caller arriving meanwhile goes on with what is
            # known (the newest profile) rather than wait for a client that may hang.
            self.versions.reading.add(kind)
            try:
                version = await asyncio.wait_for(self._read_version(kind, settings), DETECT_WAIT)
            except Exception:  # timeout, or anything else: a version read never breaks a send
                version = None
            finally:
                self.versions.reading.discard(kind)
            self.versions.remember(kind, settings, version)
        return self.resolution(kind, settings)

    async def _read_version(self, kind: ClientKind, settings: AppSettings) -> str | None:
        if kind == "sabnzbd":
            if not sabnzbd_configured(settings.sabnzbd):
                return None
            return await _sabnzbd_version(self.sabnzbd_transport, settings.sabnzbd)
        if not nzbget_configured(settings.nzbget):
            return None
        return await _nzbget_version(self.nzbget_transport, settings.nzbget)

    def for_kind(self, kind: ClientKind, settings: AppSettings) -> DownloadClient:
        profile = self.resolution(kind, settings).profile
        return CLIENT_FACTORIES[profile.id](self, settings)

    def active(self, settings: AppSettings) -> DownloadClient:
        return self.for_kind(settings.download_client.active, settings)

    def of_entry(self, kind: str | None, settings: AppSettings) -> DownloadClient:
        """The client an entry was sent to (`download_client`; NZBGet when unknown)."""
        return self.for_kind("sabnzbd" if kind == "sabnzbd" else "nzbget", settings)
