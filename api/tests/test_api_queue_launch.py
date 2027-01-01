"""POST /api/queue: launching a manual search creates a queue entry (ADR 0013, R13)."""

from pathlib import Path
from typing import Any

from app.config_store import ConfigStore
from app.settings_models import AppSettings, NzbgetSettings
from tests.conftest import REFERENCE_PASSWORD, FakeBinary
from tests.db_support import raw_query
from tests.queue_support import (
    Factory,
    FakePusher,
    Indexer,
    Upstream,
    build_indexer,
    launch,
    manual_payload,
)
from tests.test_api_queue import QUEUE_KEYS

POST_TIMESTAMP = 1768046400  # 2026-01-10 12:00 UTC


def _post(indexer: Indexer, body: dict[str, Any]) -> Any:
    return indexer.client.post("/api/queue", json=body, headers=indexer.csrf)


def _locations(response: Any) -> list[list[str]]:
    return [detail["loc"] for detail in response.json()["error"]["details"]]


def _types(response: Any) -> list[str]:
    return [detail["type"] for detail in response.json()["error"]["details"]]


# --- the created entry -----------------------------------------------------------------------


def test_launching_answers_201_with_the_queue_item_shape(idle_indexer: Indexer) -> None:
    assert set(launch(idle_indexer)) == QUEUE_KEYS


def test_a_manual_entry_has_the_manual_source_and_no_feed(idle_indexer: Indexer) -> None:
    created = launch(idle_indexer)
    assert (created["source"], created["feed_id"], created["feed_name"]) == ("manual", None, None)


def test_a_new_entry_is_queued_at_its_first_attempt(idle_indexer: Indexer) -> None:
    created = launch(idle_indexer)
    assert (created["status"], created["attempts"]) == ("queued", 1)
    assert created["triggered_at"]
    assert created["run_id"] is None


def test_the_entry_holds_what_the_search_needs(idle_indexer: Indexer) -> None:
    created = launch(idle_indexer, category_label="Séries VF")
    assert created["filename"] == "SUJET-FICTIF"
    assert created["release_name"] == "T-FICTIF"
    assert created["groups"] == ["alt.binaries.example", "alt.binaries.example.series"]
    assert created["post_date"] == "10.01.2026"
    assert created["category_target"] == "sonarr"
    assert created["category_label"] == "Séries VF"


def test_the_release_defaults_to_the_subject(idle_indexer: Indexer) -> None:
    body = manual_payload()
    del body["title"]
    created = _post(idle_indexer, body).json()
    assert created["release_name"] == "SUJET-FICTIF"


def test_priority_is_off_by_default(idle_indexer: Indexer) -> None:
    assert launch(idle_indexer)["priority"] is False


def test_priority_can_be_asked(idle_indexer: Indexer) -> None:
    assert launch(idle_indexer, priority=True)["priority"] is True


def test_a_post_time_is_shown_as_the_publication_date(idle_indexer: Indexer) -> None:
    created = launch(idle_indexer, post_timestamp=POST_TIMESTAMP)
    assert created["pub_date"] == "2026-01-10T12:00:00Z"


def test_the_client_category_of_the_request_is_the_entry_category(idle_indexer: Indexer) -> None:
    assert launch(idle_indexer, client_category="mon-tv")["client_category"] == "mon-tv"


def test_without_a_forced_category_the_settings_category_of_the_target_is_shown(
    idle_indexer: Indexer,
) -> None:
    assert launch(idle_indexer)["client_category"] == "tv"


def test_the_entry_is_listed_in_the_queue(idle_indexer: Indexer) -> None:
    created = launch(idle_indexer)
    assert [i["id"] for i in idle_indexer.queue()] == [created["id"]]


def test_the_response_never_holds_the_password(idle_indexer: Indexer) -> None:
    response = _post(idle_indexer, manual_payload())
    assert REFERENCE_PASSWORD not in response.text


def test_an_empty_password_means_no_password(idle_indexer: Indexer, data_dir: Path) -> None:
    created = launch(idle_indexer, reference_password="")
    rows = raw_query(data_dir, "SELECT password_enc FROM rss_items WHERE id = ?", (created["id"],))
    assert rows[0]["password_enc"] is None


# --- validation: same rules and locations as a search request --------------------------------


def test_the_post_date_is_mandatory(idle_indexer: Indexer) -> None:
    body = manual_payload()
    del body["post_date"]
    response = _post(idle_indexer, body)
    assert (response.status_code, _locations(response)) == (422, [["body", "post_date"]])


def test_the_subject_is_mandatory(idle_indexer: Indexer) -> None:
    response = _post(idle_indexer, manual_payload(subject=""))
    assert (response.status_code, _locations(response)) == (422, [["body", "subject"]])


def test_a_group_is_mandatory(idle_indexer: Indexer) -> None:
    response = _post(idle_indexer, manual_payload(groups=[]))
    assert (response.status_code, _locations(response)) == (422, [["body", "groups"]])


def test_an_invalid_group_is_refused(idle_indexer: Indexer) -> None:
    response = _post(idle_indexer, manual_payload(groups=["not a group"]))
    assert response.status_code == 422


def test_the_post_date_must_be_a_real_day_month_year(idle_indexer: Indexer) -> None:
    response = _post(idle_indexer, manual_payload(post_date="31.02.2026"))
    assert (response.status_code, _locations(response)) == (422, [["body", "post_date"]])


def test_a_blank_password_is_refused(idle_indexer: Indexer) -> None:
    response = _post(idle_indexer, manual_payload(reference_password="   "))
    assert (response.status_code, _locations(response)) == (422, [["body", "reference_password"]])


def test_an_unknown_field_is_refused(idle_indexer: Indexer) -> None:
    assert _post(idle_indexer, manual_payload(extra_fictif=1)).status_code == 422


def test_priority_must_be_a_boolean(idle_indexer: Indexer) -> None:
    response = _post(idle_indexer, manual_payload(priority="yes"))
    assert (response.status_code, _locations(response)) == (422, [["body", "priority"]])


def test_a_post_timestamp_of_another_day_is_a_mismatch_located_on_it(
    idle_indexer: Indexer,
) -> None:
    response = _post(idle_indexer, manual_payload(post_timestamp=POST_TIMESTAMP + 5 * 86400))
    assert response.status_code == 422
    assert _types(response) == ["post_timestamp_mismatch"]
    assert _locations(response) == [["body", "post_timestamp"]]


def test_a_post_timestamp_out_of_range_has_its_code(idle_indexer: Indexer) -> None:
    response = _post(idle_indexer, manual_payload(post_timestamp=12345))
    assert _types(response) == ["post_timestamp_out_of_range"]


def test_a_post_time_of_the_same_day_is_accepted(idle_indexer: Indexer) -> None:
    assert _post(idle_indexer, manual_payload(post_timestamp=POST_TIMESTAMP)).status_code == 201


def test_a_refused_request_never_echoes_the_password(idle_indexer: Indexer) -> None:
    response = _post(
        idle_indexer, manual_payload(subject="", reference_password=REFERENCE_PASSWORD)
    )
    assert REFERENCE_PASSWORD not in response.text


def test_a_refused_request_stores_nothing(idle_indexer: Indexer) -> None:
    _post(idle_indexer, manual_payload(subject=""))
    assert idle_indexer.queue() == []


# --- refusals before anything is stored ------------------------------------------------------


def test_a_post_date_in_the_future_is_a_400(idle_indexer: Indexer) -> None:
    response = _post(idle_indexer, manual_payload(post_date="01.01.2099"))
    assert (response.status_code, response.json()["error"]["code"]) == (400, "post_date_in_future")


def test_a_post_time_in_the_future_is_a_400(idle_indexer: Indexer) -> None:
    body = manual_payload(post_date="01.01.2099", post_timestamp=4_070_908_800)
    response = _post(idle_indexer, body)
    assert (response.status_code, response.json()["error"]["code"]) == (400, "post_date_in_future")


def _unconfigured(
    client_factory: Factory,
    service_options: Any,
    upstream: Upstream,
    pusher: FakePusher,
    fake_binary: FakeBinary,
) -> Indexer:
    return build_indexer(
        client_factory, service_options, upstream, pusher, fake_binary, worker=False
    )


def test_an_unconfigured_usenet_provider_is_a_409(
    client_factory: Factory,
    service_options: Any,
    upstream: Upstream,
    pusher: FakePusher,
    fake_binary: FakeBinary,
) -> None:
    indexer = _unconfigured(client_factory, service_options, upstream, pusher, fake_binary)
    response = _post(indexer, manual_payload())
    assert (response.status_code, response.json()["error"]["code"]) == (
        409,
        "usenet_not_configured",
    )
    assert REFERENCE_PASSWORD not in response.text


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
    indexer = _unconfigured(client_factory, service_options, upstream, pusher, fake_binary)
    response = _post(indexer, manual_payload())
    assert (response.status_code, response.json()["error"]["code"]) == (
        409,
        "client_not_configured",
    )


def test_a_409_stores_nothing(
    client_factory: Factory,
    service_options: Any,
    upstream: Upstream,
    pusher: FakePusher,
    fake_binary: FakeBinary,
) -> None:
    indexer = _unconfigured(client_factory, service_options, upstream, pusher, fake_binary)
    _post(indexer, manual_payload())
    assert indexer.queue() == []


# --- access ----------------------------------------------------------------------------------


def test_launching_needs_a_session(idle_indexer: Indexer) -> None:
    idle_indexer.client.cookies.clear()
    response = idle_indexer.client.post("/api/queue", json=manual_payload())
    assert response.status_code == 401


def test_launching_needs_the_csrf_token(idle_indexer: Indexer) -> None:
    response = idle_indexer.client.post("/api/queue", json=manual_payload())
    assert (response.status_code, response.json()["error"]["code"]) == (403, "csrf_invalid")


def test_no_route_reads_or_follows_a_run(idle_indexer: Indexer) -> None:
    paths = ["/api/runs", "/api/runs/current", "/api/runs/x/events", "/api/runs/x/download"]
    assert {idle_indexer.client.get(path).status_code for path in paths} == {404}
    assert (
        idle_indexer.client.post(
            "/api/runs", json=manual_payload(), headers=idle_indexer.csrf
        ).status_code
        == 404
    )


def test_a_queued_entry_is_processed_after_the_launch(indexer: Indexer) -> None:
    created = launch(indexer)
    assert indexer.wait_status(created["id"], "sent_to_client")["download_id"] == "41"
