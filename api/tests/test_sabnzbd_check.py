"""SABnzbd connection test (ADR 0022): `version`, then `get_cats` with the API key. No network."""

from pydantic import SecretStr

from app.sabnzbd_check import check_sabnzbd
from app.settings_models import SabnzbdSettings
from tests.sabnzbd_fakes import API_KEY, FakeSabnzbd

SETTINGS = SabnzbdSettings(api_key=SecretStr(API_KEY))


async def test_a_reachable_sabnzbd_with_a_good_key_is_ok_with_its_version() -> None:
    result = await check_sabnzbd(SETTINGS, transport=FakeSabnzbd(version="4.5.1"))
    assert (result.ok, result.diagnostic_code, result.version) == (True, "ok", "4.5.1")


async def test_the_key_is_proven_by_a_call_that_needs_it() -> None:
    fake = FakeSabnzbd()
    await check_sabnzbd(SETTINGS, transport=fake)
    assert fake.modes == ["version", "get_cats"]


async def test_without_api_key_nothing_is_called() -> None:
    fake = FakeSabnzbd()
    result = await check_sabnzbd(SabnzbdSettings(), transport=fake)
    assert (result.diagnostic_code, fake.calls) == ("not_configured", [])


async def test_a_refused_api_key_is_auth_failed() -> None:
    fake = FakeSabnzbd(replies={"get_cats": {"status": False, "error": "API Key Incorrect"}})
    result = await check_sabnzbd(SETTINGS, transport=fake)
    assert (result.ok, result.diagnostic_code) == (False, "auth_failed")


async def test_an_api_key_refused_with_http_403_is_auth_failed() -> None:
    fake = FakeSabnzbd(failures={"get_cats": "auth_failed"})
    result = await check_sabnzbd(SETTINGS, transport=fake)
    assert (result.ok, result.diagnostic_code) == (False, "auth_failed")


async def test_an_unexpected_version_text_is_invalid() -> None:
    fake = FakeSabnzbd(replies={"version": {"version": "<script>"}})
    assert (await check_sabnzbd(SETTINGS, transport=fake)).diagnostic_code == "invalid_response"


async def test_an_unreachable_sabnzbd_gives_its_diagnostic() -> None:
    fake = FakeSabnzbd(failures={"version": "connection_refused"})
    assert (await check_sabnzbd(SETTINGS, transport=fake)).diagnostic_code == "connection_refused"


async def test_the_message_never_contains_the_api_key() -> None:
    fake = FakeSabnzbd(replies={"get_cats": {"status": False, "error": f"bad key {API_KEY}"}})
    result = await check_sabnzbd(SETTINGS, transport=fake)
    assert API_KEY not in result.model_dump_json()
