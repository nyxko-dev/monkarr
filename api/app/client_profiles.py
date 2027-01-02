"""API profiles of the download clients (ADR 0023): which API Monkarr speaks to which version.

Each client has one profile per API Monkarr knows. A profile covers one major version
(`first_major` alone) or a range of consecutive major versions with the same API
(`first_major` to `last_major`), with the exact versions that were tested. The setting
`api_profile` is `auto` (the profile follows the version the client reports) or a profile id
(forced). A version that was not tested is never refused: the
nearest profile is used and the status says so, for a warning.

Adding a profile (a major version whose API changed):
1. add its id to `NzbgetProfileId` / `SabnzbdProfileId` and an `ApiProfile` to `PROFILES`;
2. map the id to a client implementation in `download_clients.CLIENT_FACTORIES`;
3. mirror the id and its label in `web/lib/settings/client-profiles.ts`.
A new major version with the same API only extends `last_major` of its profile; a new tested
version only goes into `tested`.

This module imports nothing from the settings, so the settings can type `api_profile` with it.
"""

import re
from dataclasses import dataclass
from typing import Literal

ProfileKind = Literal["nzbget", "sabnzbd"]
NzbgetProfileId = Literal["nzbget-26"]
SabnzbdProfileId = Literal["sabnzbd-5"]
ProfileId = NzbgetProfileId | SabnzbdProfileId
AUTO = "auto"

VersionStatus = Literal[
    "tested", "untested", "unknown_major", "undetected", "forced", "forced_mismatch"
]
"""`tested`: the exact version was tested. `untested`: a profile covers its major version, the
version itself was not tested. `unknown_major`: no profile covers its major version, the
nearest one is used. `undetected`: the version could not be read, the newest profile is used.
`forced`: the profile was chosen by hand and matches the version (or none was read).
`forced_mismatch`: chosen by hand, and the profile does not cover the major version read."""

WARNING_STATUSES: frozenset[VersionStatus] = frozenset(
    {"untested", "unknown_major", "undetected", "forced_mismatch"}
)
"""Statuses the UI and the entry logs warn about."""

_MAJOR = re.compile(r"^v?(\d{1,4})(?:\D|$)")


@dataclass(frozen=True)
class ApiProfile:
    id: ProfileId
    kind: ProfileKind
    product: str
    first_major: int
    tested: tuple[str, ...]
    last_major: int | None = None
    """None: the profile covers `first_major` only; else the range `first_major`..`last_major`."""

    def __post_init__(self) -> None:
        if self.last_major is not None and self.last_major <= self.first_major:
            raise ValueError("last_major must be above first_major")

    @property
    def top_major(self) -> int:
        return self.last_major if self.last_major is not None else self.first_major

    @property
    def label(self) -> str:
        """`NZBGet 26.x` for one major version, `NZBGet 24.x–26.x` for a range."""
        if self.last_major is None:
            return f"{self.product} {self.first_major}.x"
        return f"{self.product} {self.first_major}.x–{self.last_major}.x"

    def covers(self, major: int) -> bool:
        return self.first_major <= major <= self.top_major

    def distance(self, major: int) -> int:
        """0 inside the range, else the number of major versions to its nearest end."""
        if major < self.first_major:
            return self.first_major - major
        return max(major - self.top_major, 0)


PROFILES: tuple[ApiProfile, ...] = (
    ApiProfile("nzbget-26", "nzbget", "NZBGet", 26, ("26.3",)),
    ApiProfile("sabnzbd-5", "sabnzbd", "SABnzbd", 5, ("5.2.1",)),
)


@dataclass(frozen=True)
class ProfileResolution:
    profile: ApiProfile
    status: VersionStatus
    version: str | None

    @property
    def warns(self) -> bool:
        return self.status in WARNING_STATUSES


def profiles_of(kind: ProfileKind) -> tuple[ApiProfile, ...]:
    """The profiles of a client, oldest major version first."""
    return tuple(sorted((p for p in PROFILES if p.kind == kind), key=lambda p: p.first_major))


def parse_major(version: str | None) -> int | None:
    """The major version of a reported version (`26.3`, `v5.2.1`, `26.3-testing`), or None."""
    if version is None:
        return None
    match = _MAJOR.match(version.strip())
    return int(match.group(1)) if match else None


def _nearest(profiles: tuple[ApiProfile, ...], major: int) -> ApiProfile:
    """The profile closest to `major`; between two as close, the newer one."""
    return min(profiles, key=lambda p: (p.distance(major), -p.first_major))


def resolve(kind: ProfileKind, choice: str, version: str | None) -> ProfileResolution:
    """The profile to use for a client, given the setting and the version it reported."""
    profiles = profiles_of(kind)
    major = parse_major(version)
    forced = next((p for p in profiles if p.id == choice), None)
    if forced is not None:
        mismatch = major is not None and not forced.covers(major)
        return ProfileResolution(forced, "forced_mismatch" if mismatch else "forced", version)
    if major is None:
        return ProfileResolution(profiles[-1], "undetected", None)
    same = next((p for p in profiles if p.covers(major)), None)
    if same is None:
        return ProfileResolution(_nearest(profiles, major), "unknown_major", version)
    status: VersionStatus = "tested" if version in same.tested else "untested"
    return ProfileResolution(same, status, version)


def warning_line(client: str, resolution: ProfileResolution) -> str | None:
    """The fixed entry log line for a resolution the user should know about, else None."""
    label = resolution.profile.label
    version = resolution.version
    match resolution.status:
        case "untested":
            return f"{client} {version}: version not tested, API profile {label} used"
        case "unknown_major":
            return f"{client} {version}: no API profile for this version, {label} used"
        case "undetected":
            return f"{client} version could not be read, API profile {label} used"
        case "forced_mismatch":
            return f"{client} {version}: API profile {label} chosen in Settings"
        case _:
            return None
