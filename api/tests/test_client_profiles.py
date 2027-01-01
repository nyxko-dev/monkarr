"""API profiles of the download clients (ADR 0024): registry, resolution, version cache."""

import asyncio

import pytest
from pydantic import SecretStr

from app.client_profiles import (
    PROFILES,
    ApiProfile,
    parse_major,
    profiles_of,
    resolve,
    warning_line,
)
from app.download_clients import (
    CLIENT_FACTORIES,
    UNDETECTED_TTL_SECONDS,
    VERSION_TTL_SECONDS,
    ClientVersionCache,
    DownloadClients,
    clean_version,
)
from app.nzbget_client import NzbgetClient
from app.sabnzbd_client import SabnzbdClient
from app.settings_models import AppSettings, NzbgetSettings, SabnzbdSettings
from tests.nzbget_fakes import FakeNzbget
from tests.queue_support import FakePusher
from tests.sabnzbd_fakes import API_KEY, FakeSabnzbd


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _settings(**nzbget: object) -> AppSettings:
    return AppSettings(
        nzbget=NzbgetSettings(username="u-fictif", **nzbget),
        sabnzbd=SabnzbdSettings(api_key=SecretStr(API_KEY)),
    )


def _clients(
    nzbget: object | None = None, sabnzbd: FakeSabnzbd | None = None, clock: _Clock | None = None
) -> DownloadClients:
    return DownloadClients(
        nzbget_pusher=FakePusher(),
        nzbget_transport=nzbget or FakeNzbget(),  # type: ignore[arg-type]
        sabnzbd_transport=sabnzbd or FakeSabnzbd(),
        versions=ClientVersionCache(clock=clock or _Clock()),
    )


# --- the registry ---------------------------------------------------------------------------------


def test_the_tested_versions_are_nzbget_26_3_and_sabnzbd_5_2_1() -> None:
    assert {(p.id, p.tested) for p in PROFILES} == {
        ("nzbget-26", ("26.3",)),
        ("sabnzbd-5", ("5.2.1",)),
    }


def test_every_profile_has_an_implementation() -> None:
    assert set(CLIENT_FACTORIES) == {p.id for p in PROFILES}


@pytest.mark.parametrize(
    ("version", "major"),
    [
        ("26.3", 26),
        ("v5.2.1", 5),
        ("26.3-testing-2027", 26),
        ("27", 27),
        ("", None),
        ("abc", None),
        (None, None),
    ],
)
def test_the_major_version_is_read_from_the_reported_one(
    version: str | None, major: int | None
) -> None:
    assert parse_major(version) == major


# --- resolution ---------------------------------------------------------------------------------


def test_a_tested_version_is_tested() -> None:
    resolution = resolve("nzbget", "auto", "26.3")
    assert (resolution.profile.id, resolution.status, resolution.warns) == (
        "nzbget-26",
        "tested",
        False,
    )


def test_another_version_of_the_same_major_is_untested() -> None:
    resolution = resolve("sabnzbd", "auto", "5.3.0")
    assert (resolution.profile.id, resolution.status, resolution.warns) == (
        "sabnzbd-5",
        "untested",
        True,
    )


@pytest.mark.parametrize("version", ["27.0", "21.1"])
def test_a_major_without_profile_uses_the_nearest_one(version: str) -> None:
    resolution = resolve("nzbget", "auto", version)
    assert (resolution.profile.id, resolution.status) == ("nzbget-26", "unknown_major")


def test_an_unread_version_uses_the_newest_profile() -> None:
    resolution = resolve("sabnzbd", "auto", None)
    assert (resolution.profile.id, resolution.status, resolution.warns) == (
        "sabnzbd-5",
        "undetected",
        True,
    )


def test_a_forced_profile_is_used_whatever_the_version() -> None:
    resolution = resolve("nzbget", "nzbget-26", "26.3")
    assert (resolution.profile.id, resolution.status, resolution.warns) == (
        "nzbget-26",
        "forced",
        False,
    )


def test_a_forced_profile_of_another_major_is_flagged() -> None:
    resolution = resolve("nzbget", "nzbget-26", "27.1")
    assert (resolution.profile.id, resolution.status, resolution.warns) == (
        "nzbget-26",
        "forced_mismatch",
        True,
    )


def test_a_profile_of_the_other_client_is_ignored() -> None:
    assert resolve("nzbget", "sabnzbd-5", "26.3").profile.id == "nzbget-26"


def test_the_profiles_are_sorted_oldest_first() -> None:
    majors = [p.first_major for p in profiles_of("nzbget")]
    assert majors == sorted(majors)


def test_the_warning_lines_name_the_version_and_the_profile() -> None:
    assert warning_line("SABnzbd", resolve("sabnzbd", "auto", "5.3.0")) == (
        "SABnzbd 5.3.0: version not tested, API profile SABnzbd 5.x used"
    )
    assert warning_line("NZBGet", resolve("nzbget", "auto", None)) == (
        "NZBGet version could not be read, API profile NZBGet 26.x used"
    )
    assert warning_line("NZBGet", resolve("nzbget", "auto", "26.3")) is None


@pytest.mark.parametrize("value", ["26.3", "5.2.1", "26.3-testing"])
def test_a_reported_version_is_kept(value: str) -> None:
    assert clean_version(value) == value


@pytest.mark.parametrize("value", ["<script>", "26.3 beta", "", 26, None, "x" * 40])
def test_a_value_that_is_not_a_version_is_dropped(value: object) -> None:
    assert clean_version(value) is None


# --- ranges of major versions -------------------------------------------------------------------

RANGE = ApiProfile("nzbget-26", "nzbget", "NZBGet", 24, ("26.3",), last_major=26)
OLD = ApiProfile("sabnzbd-5", "nzbget", "NZBGet", 20, ())  # a second NZBGet profile, for the tests


@pytest.fixture
def ranged(monkeypatch: pytest.MonkeyPatch) -> None:
    """NZBGet with a 20.x profile and a 24.x-26.x range (fictitious registry)."""
    monkeypatch.setattr("app.client_profiles.PROFILES", (OLD, RANGE))


def test_a_single_major_profile_is_labelled_with_its_major() -> None:
    assert [p.label for p in PROFILES] == ["NZBGet 26.x", "SABnzbd 5.x"]


def test_a_range_profile_is_labelled_with_both_ends() -> None:
    assert RANGE.label == "NZBGet 24.x–26.x"


def test_a_range_must_go_up() -> None:
    with pytest.raises(ValueError, match="last_major"):
        ApiProfile("nzbget-26", "nzbget", "NZBGet", 26, (), last_major=26)


@pytest.mark.usefixtures("ranged")
@pytest.mark.parametrize("version", ["24.0", "25.2", "26.1"])
def test_every_major_of_a_range_uses_it(version: str) -> None:
    resolution = resolve("nzbget", "auto", version)
    assert (resolution.profile.label, resolution.status) == ("NZBGet 24.x–26.x", "untested")


@pytest.mark.usefixtures("ranged")
def test_a_tested_version_of_a_range_is_tested() -> None:
    assert resolve("nzbget", "auto", "26.3").status == "tested"


@pytest.mark.usefixtures("ranged")
@pytest.mark.parametrize(
    ("version", "label"),
    [("27.0", "NZBGet 24.x–26.x"), ("22.0", "NZBGet 24.x–26.x"), ("21.0", "NZBGet 20.x")],
)
def test_outside_every_range_the_nearest_end_wins(version: str, label: str) -> None:
    resolution = resolve("nzbget", "auto", version)
    assert (resolution.profile.label, resolution.status) == (label, "unknown_major")


@pytest.mark.usefixtures("ranged")
def test_a_forced_range_covers_its_majors() -> None:
    assert resolve("nzbget", "nzbget-26", "25.0").status == "forced"
    assert resolve("nzbget", "nzbget-26", "27.0").status == "forced_mismatch"


# --- routing ----------------------------------------------------------------------------------


def test_each_client_is_built_from_its_profile() -> None:
    clients = _clients()
    settings = _settings()
    assert isinstance(clients.for_kind("nzbget", settings), NzbgetClient)
    assert isinstance(clients.for_kind("sabnzbd", settings), SabnzbdClient)


def test_routing_follows_the_profile_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[str] = []

    def factory(clients: DownloadClients, settings: AppSettings) -> NzbgetClient:
        built.append("nzbget-26")
        return NzbgetClient(settings.nzbget, clients.nzbget_pusher, clients.nzbget_transport)

    monkeypatch.setitem(CLIENT_FACTORIES, "nzbget-26", factory)
    _clients().for_kind("nzbget", _settings())
    assert built == ["nzbget-26"]


# --- detection and cache ------------------------------------------------------------------------


async def test_the_version_is_read_once_then_cached() -> None:
    fake = FakeNzbget(version="26.3")
    clients = _clients(nzbget=fake)
    settings = _settings()
    first = await clients.detect("nzbget", settings)
    await clients.detect("nzbget", settings)
    assert (first.status, fake.methods.count("version")) == ("tested", 1)


async def test_sabnzbd_reports_its_version_too() -> None:
    fake = FakeSabnzbd(version="5.3.0")
    resolution = await _clients(sabnzbd=fake).detect("sabnzbd", _settings())
    assert (resolution.version, resolution.status) == ("5.3.0", "untested")


async def test_the_version_is_read_again_after_an_hour() -> None:
    fake, clock = FakeNzbget(), _Clock()
    clients, settings = _clients(nzbget=fake, clock=clock), _settings()
    await clients.detect("nzbget", settings)
    clock.now += VERSION_TTL_SECONDS
    await clients.detect("nzbget", settings)
    assert fake.methods.count("version") == 2


async def test_a_failed_read_is_retried_after_five_minutes() -> None:
    fake, clock = FakeNzbget(failures={"version": "timeout"}), _Clock()
    clients, settings = _clients(nzbget=fake, clock=clock), _settings()
    assert (await clients.detect("nzbget", settings)).status == "undetected"
    await clients.detect("nzbget", settings)
    clock.now += UNDETECTED_TTL_SECONDS
    await clients.detect("nzbget", settings)
    assert fake.methods.count("version") == 2


async def test_changing_the_client_address_forgets_the_version() -> None:
    fake = FakeNzbget()
    clients = _clients(nzbget=fake)
    await clients.detect("nzbget", _settings())
    await clients.detect("nzbget", _settings(host="nzbget-autre"))
    assert fake.methods.count("version") == 2


async def test_an_unconfigured_client_is_not_asked() -> None:
    fake = FakeNzbget()
    settings = AppSettings()  # no NZBGet user name
    resolution = await _clients(nzbget=fake).detect("nzbget", settings)
    assert (resolution.status, fake.calls) == ("undetected", [])


async def test_a_broken_answer_is_undetected() -> None:
    fake = FakeNzbget(raw_bodies={"version": b"not json"})
    assert (await _clients(nzbget=fake).detect("nzbget", _settings())).status == "undetected"


class _Hanging:
    """A client that never answers."""

    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self, *args: object, **kwargs: object) -> object:
        self.calls += 1
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


async def test_a_hanging_client_is_given_up_quickly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.download_clients.DETECT_WAIT", 0.05)
    resolution = await _clients(nzbget=_Hanging()).detect("nzbget", _settings())
    assert resolution.status == "undetected"


async def test_a_second_caller_does_not_wait_for_a_read_in_progress(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.download_clients.DETECT_WAIT", 5.0)
    hanging = _Hanging()
    clients, settings = _clients(nzbget=hanging), _settings()
    first = asyncio.create_task(clients.detect("nzbget", settings))
    await asyncio.sleep(0.01)
    second = await asyncio.wait_for(clients.detect("nzbget", settings), 1.0)
    first.cancel()
    assert (second.status, hanging.calls) == ("undetected", 1)
