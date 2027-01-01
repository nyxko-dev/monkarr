"""SABnzbd as a download client (ADR 0022): sending an NZB and stopping a download. No network."""

import pytest
from pydantic import SecretStr

from app.download_client import AppendRequest
from app.download_models import DownloadPhase
from app.sabnzbd_client import SabnzbdClient, build_add_request, sabnzbd_configured
from app.settings_models import SabnzbdSettings
from tests.sabnzbd_fakes import API_KEY, NZO_ID, FakeSabnzbd

SETTINGS = SabnzbdSettings(api_key=SecretStr(API_KEY))
NZB = b"<nzb>fictif</nzb>"


def _request(**fields: object) -> AppendRequest:
    values: dict[str, object] = {
        "title": "T-FICTIF",
        "nzb": NZB,
        "category": "tv",
        "password": SecretStr("MDP-FICTIF"),
    }
    values.update(fields)
    return AppendRequest(**values)  # type: ignore[arg-type]


async def _send(fake: FakeSabnzbd, request: AppendRequest | None = None) -> tuple[str, str | None]:
    result = await SabnzbdClient(SETTINGS, fake).send(request or _request())
    return result.diagnostic, result.download_id


# --- configuration ------------------------------------------------------------------------------


def test_sabnzbd_is_configured_once_its_api_key_is_saved() -> None:
    assert (sabnzbd_configured(SabnzbdSettings()), sabnzbd_configured(SETTINGS)) == (False, True)


def test_a_duplicate_cannot_be_forced_in_sabnzbd() -> None:
    assert SabnzbdClient(SETTINGS, FakeSabnzbd()).supports_force_duplicate is False


# --- send ---------------------------------------------------------------------------------------


async def test_an_accepted_nzb_gives_the_nzo_id() -> None:
    assert await _send(FakeSabnzbd()) == ("ok", NZO_ID)


async def test_the_nzb_is_uploaded_as_the_release_file() -> None:
    fake = FakeSabnzbd()
    await _send(fake)
    assert fake.calls[0].file == ("T-FICTIF.nzb", NZB)


async def test_the_release_category_and_password_are_sent() -> None:
    fake = FakeSabnzbd()
    await _send(fake)
    assert fake.params_of("addfile")[0] == {
        "mode": "addfile",
        "nzbname": "T-FICTIF",
        "cat": "tv",
        "password": "MDP-FICTIF",
    }


async def test_no_password_parameter_without_a_password() -> None:
    fake = FakeSabnzbd()
    await _send(fake, _request(password=None))
    assert "password" not in fake.params_of("addfile")[0]


async def test_no_category_parameter_without_a_category() -> None:
    fake = FakeSabnzbd()
    await _send(fake, _request(category=None))
    assert "cat" not in fake.params_of("addfile")[0]


async def test_a_refused_nzb_is_rejected() -> None:
    assert await _send(FakeSabnzbd(add_reply={"status": False, "nzo_ids": []})) == (
        "rejected",
        None,
    )


async def test_an_answer_without_id_is_rejected() -> None:
    assert await _send(FakeSabnzbd(add_reply={"status": True, "nzo_ids": []})) == (
        "rejected",
        None,
    )


async def test_a_wrong_api_key_is_auth_failed() -> None:
    fake = FakeSabnzbd(add_reply={"status": False, "error": "API Key Incorrect"})
    assert await _send(fake) == ("auth_failed", None)


async def test_an_id_that_is_not_an_nzo_id_is_invalid() -> None:
    fake = FakeSabnzbd(add_reply={"status": True, "nzo_ids": ["bad id/.."]})
    assert await _send(fake) == ("invalid_response", None)


async def test_an_unreachable_sabnzbd_is_its_diagnostic() -> None:
    assert await _send(FakeSabnzbd(failures={"addfile": "connection_refused"})) == (
        "connection_refused",
        None,
    )


def test_the_request_never_shows_the_password_nor_the_nzb() -> None:
    shown = repr(build_add_request(_request()))
    assert "MDP-FICTIF" not in shown and "fictif</nzb>" not in shown


# --- stop ---------------------------------------------------------------------------------------


async def _stop(fake: FakeSabnzbd, phase: DownloadPhase | None) -> str:
    return (await SabnzbdClient(SETTINGS, fake).stop(NZO_ID, phase)).outcome


@pytest.mark.parametrize("phase", ["queued", "downloading", "paused", None])
async def test_a_queued_job_is_deleted_with_its_files(phase: DownloadPhase | None) -> None:
    fake = FakeSabnzbd()
    assert await _stop(fake, phase) == "ok"
    assert dict(fake.calls[0].params) == {
        "mode": "queue",
        "name": "delete",
        "value": NZO_ID,
        "del_files": "1",
    }


async def test_a_post_processing_job_has_its_post_processing_aborted() -> None:
    fake = FakeSabnzbd()
    assert await _stop(fake, "post_processing") == "ok"
    assert dict(fake.calls[0].params) == {"mode": "cancel_pp", "value": NZO_ID}


async def test_a_job_sabnzbd_no_longer_has_is_refused() -> None:
    fake = FakeSabnzbd(edit_reply={"status": False, "error": "item does not exist"})
    assert await _stop(fake, "post_processing") == "refused"


async def test_a_delete_that_did_not_touch_the_job_is_refused() -> None:
    fake = FakeSabnzbd(edit_reply={"status": True, "nzo_ids": []})
    assert await _stop(fake, "downloading") == "refused"


async def test_a_stop_with_a_wrong_api_key_is_auth_failed() -> None:
    fake = FakeSabnzbd(replies={"queue": {"status": False, "error": "API Key Required"}})
    assert await _stop(fake, "downloading") == "auth_failed"


async def test_a_stop_of_an_unreachable_sabnzbd_is_its_diagnostic() -> None:
    assert await _stop(FakeSabnzbd(failures={"cancel_pp": "timeout"}), "post_processing") == (
        "timeout"
    )


async def test_an_invalid_id_is_never_sent_to_stop() -> None:
    fake = FakeSabnzbd()
    result = await SabnzbdClient(SETTINGS, fake).stop("x&mode=shutdown", "downloading")
    assert (result.outcome, fake.calls) == ("refused", [])
