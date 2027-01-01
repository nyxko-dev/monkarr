"""Choice of the download client (ADR 0022) and the NZBGet client behind the interface."""

from datetime import UTC, datetime

import pytest
from pydantic import SecretStr

from app.download_client import AppendRequest, client_label
from app.download_clients import DownloadClients
from app.nzbget_client import NzbgetClient, nzbid
from app.nzbget_push import PushResult
from app.settings_models import AppSettings, DownloadClientSettings, NzbgetSettings
from tests.nzbget_fakes import FakeNzbget, queue_item
from tests.queue_support import FakePusher
from tests.sabnzbd_fakes import FakeSabnzbd

NOW = datetime(2026, 1, 12, 21, 0, tzinfo=UTC)


def _clients(pusher: FakePusher | None = None, nzbget: FakeNzbget | None = None) -> DownloadClients:
    return DownloadClients(
        nzbget_pusher=pusher or FakePusher(),
        nzbget_transport=nzbget or FakeNzbget(),
        sabnzbd_transport=FakeSabnzbd(),
    )


@pytest.mark.parametrize(("active", "kind"), [("nzbget", "nzbget"), ("sabnzbd", "sabnzbd")])
def test_the_active_client_is_the_one_saved(active: str, kind: str) -> None:
    settings = AppSettings(download_client=DownloadClientSettings(active=active))
    assert _clients().active(settings).kind == kind


@pytest.mark.parametrize(
    ("stored", "kind"), [("sabnzbd", "sabnzbd"), ("nzbget", "nzbget"), (None, "nzbget")]
)
def test_an_entry_talks_to_the_client_it_was_sent_to(stored: str | None, kind: str) -> None:
    settings = AppSettings(download_client=DownloadClientSettings(active="sabnzbd"))
    assert _clients().of_entry(stored, settings).kind == kind


def test_the_client_labels() -> None:
    assert (client_label("nzbget"), client_label("sabnzbd"), client_label(None)) == (
        "NZBGet",
        "SABnzbd",
        "NZBGet",
    )


@pytest.mark.parametrize(
    ("text", "number"), [("41", 41), ("0", None), ("-1", None), ("x", None), ("٣", None)]
)
def test_an_nzbid_is_a_positive_integer(text: str, number: int | None) -> None:
    assert nzbid(text) == number


async def test_the_nzbget_id_is_given_as_text() -> None:
    client = NzbgetClient(
        NzbgetSettings(username="u"), FakePusher(PushResult("ok", 41)), FakeNzbget()
    )
    request = AppendRequest(title="T", nzb=b"<nzb/>", category=None, password=SecretStr("p"))
    result = await client.send(request)
    assert (result.diagnostic, result.download_id) == ("ok", "41")


async def test_a_stored_id_that_is_not_an_nzbid_is_never_sent_to_nzbget() -> None:
    fake = FakeNzbget(queue=[queue_item(41)])
    client = NzbgetClient(NzbgetSettings(username="u"), FakePusher(), fake)
    assert (await client.find("SABnzbd_nzo_x", NOW), fake.calls) == (None, [])
    assert (await client.stop("SABnzbd_nzo_x", "downloading")).outcome == "refused"
