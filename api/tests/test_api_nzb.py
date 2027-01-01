"""NZB files provided by the user: inspection and queue entries sent without search (ADR 0018,
R22). Everything is fictional: fake NZBGet, fake binary, `.invalid` posters."""

import base64
from pathlib import Path
from typing import Any

from app.config_store import ConfigStore
from app.settings_models import AppSettings, NzbgetSettings, UsenetSettings
from tests.conftest import FakeBinary, sample_nzb
from tests.db_support import raw_query
from tests.queue_support import Factory, FakePusher, Indexer, Upstream, build_indexer
from tests.test_api_queue import QUEUE_KEYS

PASSWORD = "mdp-nzb-fictif"
NZB = sample_nzb(
    meta=f'<meta type="name">Serie.Fictive.S01E02</meta><meta type="password">{PASSWORD}</meta>'
).encode()


def encoded(content: bytes = NZB) -> str:
    return base64.b64encode(content).decode()


def inspect(indexer: Indexer, content: bytes = NZB, filename: str | None = "f.nzb") -> Any:
    return indexer.client.post(
        "/api/nzb/inspect",
        json={"nzb": encoded(content), "filename": filename},
        headers=indexer.csrf,
    )


def add(indexer: Indexer, **overrides: Any) -> Any:
    body: dict[str, Any] = {
        "nzb": encoded(),
        "filename": "Serie.Fictive.S01E02.nzb",
        "title": "Serie.Fictive.S01E02",
        "reference_password": PASSWORD,
        "category_target": "sonarr",
    }
    body.update(overrides)
    return indexer.client.post("/api/queue/nzb", json=body, headers=indexer.csrf)


def added(indexer: Indexer, **overrides: Any) -> dict[str, Any]:
    response = add(indexer, **overrides)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


# --- inspection ------------------------------------------------------------------------------


def test_inspecting_prefills_the_release_password_and_category(idle_indexer: Indexer) -> None:
    body = inspect(idle_indexer).json()
    assert (body["release"], body["reference_password"]) == ("Serie.Fictive.S01E02", PASSWORD)
    assert (body["category_target"], body["target_source"]) == ("sonarr", "guess")
    assert body["client_category"] == "tv"


def test_inspecting_returns_the_summary(idle_indexer: Indexer) -> None:
    summary = inspect(idle_indexer).json()["summary"]
    assert (summary["file_count"], summary["total_bytes"], summary["has_par2"]) == (2, 751000, True)
    assert summary["posted_at"] == "2026-01-09T20:20:00Z"


def test_inspecting_stores_nothing(idle_indexer: Indexer, data_dir: Path) -> None:
    inspect(idle_indexer)
    assert raw_query(data_dir, "SELECT COUNT(*) FROM rss_items")[0][0] == 0


def test_inspecting_an_invalid_nzb_is_a_422(idle_indexer: Indexer) -> None:
    response = inspect(idle_indexer, b"<html></html>")
    assert (response.status_code, response.json()["error"]["code"]) == (422, "nzb_invalid")


def test_inspecting_an_nzb_with_an_entity_is_a_422(idle_indexer: Indexer) -> None:
    response = inspect(idle_indexer, b'<!DOCTYPE nzb [<!ENTITY x "y">]><nzb>&x;</nzb>')
    assert (response.status_code, response.json()["error"]["code"]) == (422, "nzb_forbidden_xml")


def test_inspecting_needs_the_csrf_token(idle_indexer: Indexer) -> None:
    response = idle_indexer.client.post("/api/nzb/inspect", json={"nzb": encoded()})
    assert (response.status_code, response.json()["error"]["code"]) == (403, "csrf_invalid")


def test_a_body_beyond_the_nzb_cap_is_a_413(idle_indexer: Indexer) -> None:
    response = idle_indexer.client.post(
        "/api/nzb/inspect",
        content=b"x" * (23 * 1024 * 1024),
        headers={**idle_indexer.csrf, "Content-Type": "application/json"},
    )
    assert response.status_code == 413


def test_an_nzb_already_in_the_queue_is_flagged_as_a_duplicate(idle_indexer: Indexer) -> None:
    created = added(idle_indexer)
    body = inspect(idle_indexer).json()
    assert "nzb_duplicate" in body["warnings"]
    assert (body["duplicate"]["item_id"], body["duplicate"]["visible"]) == (created["id"], True)


def test_a_new_nzb_has_no_duplicate(idle_indexer: Indexer) -> None:
    assert inspect(idle_indexer).json()["duplicate"] is None


# --- queue entry -----------------------------------------------------------------------------


def test_adding_answers_201_with_the_queue_item_shape(idle_indexer: Indexer) -> None:
    created = added(idle_indexer)
    assert set(created) == QUEUE_KEYS
    assert (created["source"], created["status"], created["attempts"]) == ("nzb", "queued", 1)


def test_the_entry_shows_the_file_name_and_the_nzb_groups(idle_indexer: Indexer) -> None:
    created = added(idle_indexer)
    assert created["filename"] == "Serie.Fictive.S01E02.nzb"
    assert created["groups"] == ["alt.binaries.example", "alt.binaries.example.series"]
    assert created["release_name"] == "Serie.Fictive.S01E02"


def test_a_duplicate_can_still_be_added(idle_indexer: Indexer) -> None:
    added(idle_indexer)
    assert add(idle_indexer).status_code == 201


def test_the_nzb_and_the_password_are_stored_encrypted(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    added(idle_indexer)
    row = raw_query(data_dir, "SELECT nzb_enc, password_enc, nzb_sha256 FROM rss_items")[0]
    assert row["nzb_enc"] and row["password_enc"] and len(row["nzb_sha256"]) == 64
    raw = (data_dir / "monkarr.db").read_bytes()
    assert PASSWORD.encode() not in raw
    assert b"Serie.Fictive.S01E02</meta>" not in raw


def test_no_answer_returns_the_password(idle_indexer: Indexer) -> None:
    added(idle_indexer)
    assert PASSWORD not in idle_indexer.client.get("/api/queue").text


def test_adding_an_invalid_nzb_is_a_422_and_stores_nothing(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    response = add(idle_indexer, nzb=encoded(b"<nzb/>"))
    assert (response.status_code, response.json()["error"]["code"]) == (422, "nzb_invalid")
    assert raw_query(data_dir, "SELECT COUNT(*) FROM rss_items")[0][0] == 0


def test_the_release_is_mandatory(idle_indexer: Indexer) -> None:
    assert add(idle_indexer, title="  ").status_code == 422


def test_an_unconfigured_nzbget_is_a_409(
    client_factory: Factory,
    service_options: Any,
    upstream: Upstream,
    pusher: FakePusher,
    fake_binary: FakeBinary,
    settings: AppSettings,
    data_dir: Path,
    secret_key: str,
) -> None:
    ConfigStore(data_dir, secret_key).save(settings.model_copy(update={"nzbget": NzbgetSettings()}))
    indexer = build_indexer(
        client_factory, service_options, upstream, pusher, fake_binary, worker=False
    )
    response = add(indexer)
    assert (response.status_code, response.json()["error"]["code"]) == (
        409,
        "client_not_configured",
    )


def test_the_usenet_provider_is_not_needed(
    client_factory: Factory,
    service_options: Any,
    upstream: Upstream,
    pusher: FakePusher,
    fake_binary: FakeBinary,
    settings: AppSettings,
    data_dir: Path,
    secret_key: str,
) -> None:
    ConfigStore(data_dir, secret_key).save(settings.model_copy(update={"usenet": UsenetSettings()}))
    indexer = build_indexer(
        client_factory, service_options, upstream, pusher, fake_binary, worker=False
    )
    assert add(indexer).status_code == 201


# --- processing ------------------------------------------------------------------------------


def test_the_entry_is_sent_without_any_search(indexer: Indexer) -> None:
    created = added(indexer)
    sent = indexer.wait_status(created["id"], "sent_to_client", "error")
    assert (sent["status"], sent["download_id"]) == ("sent_to_client", "41")
    assert not indexer.binary.has_record


def test_nzbget_receives_the_provided_nzb_with_its_password_and_category(
    indexer: Indexer,
) -> None:
    created = added(indexer)
    indexer.wait_status(created["id"], "sent_to_client")
    request = indexer.pusher.calls[-1][1]
    assert request.nzb == NZB
    assert (request.title, request.category) == ("Serie.Fictive.S01E02", "tv")
    assert request.password is not None and request.password.get_secret_value() == PASSWORD


def test_a_forced_client_category_wins(indexer: Indexer) -> None:
    created = added(indexer, client_category="series-hd")
    indexer.wait_status(created["id"], "sent_to_client")
    assert indexer.pusher.calls[-1][1].category == "series-hd"


def test_the_log_says_that_no_search_was_made(indexer: Indexer) -> None:
    created = added(indexer)
    indexer.wait_status(created["id"], "sent_to_client")
    lines = indexer.client.get(f"/api/queue/{created['id']}/logs").json()["lines"]
    messages = [line["message"] for line in lines]
    assert "NZB file provided: no search, sending it to NZBGet" in messages
    assert "Sent to NZBGet (id 41)" in messages


def test_a_refused_send_is_an_nzbget_error(indexer: Indexer) -> None:
    from app.nzbget_push import PushResult

    indexer.pusher.result = PushResult("rejected", None)
    created = added(indexer)
    failed = indexer.wait_status(created["id"], "error")
    assert failed["error_code"] == "client_failed"


def test_a_retry_sends_the_same_nzb_again(indexer: Indexer) -> None:
    from app.nzbget_push import PushResult

    indexer.pusher.result = PushResult("rejected", None)
    created = added(indexer)
    indexer.wait_status(created["id"], "error")
    indexer.pusher.result = PushResult("ok", 42)
    indexer.client.post(f"/api/queue/{created['id']}/retry", headers=indexer.csrf)
    assert indexer.wait_status(created["id"], "sent_to_client")["download_id"] == "42"
    assert indexer.pusher.calls[-1][1].nzb == NZB
