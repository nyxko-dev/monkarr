"""RSS feeds routes: CRUD, write-only header values, test endpoint, busy delete."""

import dataclasses
import sqlite3
from collections.abc import Callable
from pathlib import Path

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.db import DB_FILENAME
from app.services import ServiceOptions
from tests.api_support import CSRF_HEADER, login
from tests.db_support import disk_bytes, raw_execute, raw_query
from tests.rss_support import FICTIONAL_PASSWORD, sample_feed

URL = "https://forum.example.invalid/rss"
SECRET = "jeton-secret-fictif-777"
BYPARR = "http://byparr.example.invalid:8191"
Factory = Callable[..., TestClient]


class Upstream:
    """Mock of the feed site and of Byparr; records every request."""

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.status = 200
        self.body = sample_feed()

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if request.url.host == "byparr.example.invalid":
            return httpx2.Response(
                200,
                json={
                    "status": "ok",
                    "solution": {
                        "cookies": [{"name": "cf", "value": "cookie-fictif"}],
                        "userAgent": "Navigateur-Fictif/1",
                    },
                },
            )
        return httpx2.Response(self.status, content=self.body)


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture
def api(
    client_factory: Factory, service_options: ServiceOptions, upstream: Upstream
) -> tuple[TestClient, dict[str, str]]:
    options = dataclasses.replace(service_options, rss_transport=httpx2.MockTransport(upstream))
    client = client_factory(options=options)
    return client, {CSRF_HEADER: login(client)}


def _create(client: TestClient, csrf: dict[str, str], **fields: object) -> dict[str, object]:
    body = {"name": "Flux fictif", "url": URL, **fields}
    response = client.post("/api/rss/feeds", json=body, headers=csrf)
    assert response.status_code == 201, response.text
    created: dict[str, object] = response.json()
    return created


# --- authentication ------------------------------------------------------------------------------


def test_the_routes_need_a_session(client: TestClient) -> None:
    assert client.get("/api/rss/feeds").status_code == 401


def test_writes_need_the_csrf_token(api: tuple[TestClient, dict[str, str]]) -> None:
    client, _ = api
    assert client.post("/api/rss/feeds", json={"name": "x", "url": URL}).status_code == 403


# --- create / read -------------------------------------------------------------------------------


def test_create_returns_201_with_the_contract_fields(
    api: tuple[TestClient, dict[str, str]],
) -> None:
    client, csrf = api
    feed = _create(client, csrf, media_type="tv")
    assert set(feed) == {
        "id", "name", "url", "media_type", "newznab_category", "category_target",
        "client_category", "user_agent", "headers", "use_byparr", "enabled",
        "last_checked_at", "last_status", "created_at", "updated_at", "mapping", "item_stats",
        "retention_days",
    }  # fmt: skip
    assert feed["last_checked_at"] is None
    assert feed["last_status"] is None
    assert feed["enabled"] is True


@pytest.mark.parametrize(
    ("media_type", "category", "target"),
    [("movie", 2000, "radarr"), ("tv", 5000, "sonarr"), ("other", 8000, "none")],
)
def test_media_type_sets_the_default_category_and_target(
    api: tuple[TestClient, dict[str, str]], media_type: str, category: int, target: str
) -> None:
    client, csrf = api
    feed = _create(client, csrf, media_type=media_type)
    assert (feed["newznab_category"], feed["category_target"]) == (category, target)


def test_without_a_media_type_the_feed_is_other(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    feed = _create(client, csrf)
    assert (feed["media_type"], feed["newznab_category"], feed["category_target"]) == (
        "other",
        8000,
        "none",
    )


def test_explicit_category_and_target_override_the_defaults(
    api: tuple[TestClient, dict[str, str]],
) -> None:
    client, csrf = api
    feed = _create(client, csrf, media_type="tv", newznab_category=5040, category_target="none")
    assert (feed["newznab_category"], feed["category_target"]) == (5040, "none")


def test_list_returns_the_feeds_in_creation_order(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    _create(client, csrf, name="A")
    _create(client, csrf, name="B")
    assert [f["name"] for f in client.get("/api/rss/feeds").json()] == ["A", "B"]


def test_feeds_persist_across_a_restart(
    client_factory: Factory, api: tuple[TestClient, dict[str, str]]
) -> None:
    client, csrf = api
    created = _create(client, csrf, name="Persistant")
    again = client_factory()
    login(again)
    assert [f["id"] for f in again.get("/api/rss/feeds").json()] == [created["id"]]


# --- validation ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fields",
    [
        {"url": "ftp://forum.example.invalid/rss"},
        {"url": "file:///etc/passwd"},
        {"url": "not a url"},
        {"url": "https://user:pw@forum.example.invalid/rss"},
        {"name": ""},
        {"name": " padded "},
        {"media_type": "music"},
        {"newznab_category": "5000"},
        {"newznab_category": 0},
        {"category_target": "lidarr"},
        {"headers": {"Bad Name": "v"}},
        {"headers": {"X-Ok": "line\nbreak"}},
        {"headers": {"Host": "x.example.invalid"}},
        {"headers": {"X-Api": None}},
        {"headers": ["not", "an", "object"]},
        {"use_byparr": True},
        {"byparr_url": "ftp://byparr.example.invalid"},
        {"enabled": None},
        {"unknown_field": 1},
    ],
)
def test_invalid_feeds_are_refused_with_a_422(
    api: tuple[TestClient, dict[str, str]], fields: dict[str, object]
) -> None:
    client, csrf = api
    response = client.post(
        "/api/rss/feeds", json={"name": "Flux", "url": URL, **fields}, headers=csrf
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert client.get("/api/rss/feeds").json() == []


def test_a_validation_error_never_echoes_a_header_value(
    api: tuple[TestClient, dict[str, str]],
) -> None:
    client, csrf = api
    response = client.post(
        "/api/rss/feeds",
        json={"name": "F", "url": URL, "headers": {"Bad Name": SECRET}},
        headers=csrf,
    )
    assert SECRET not in response.text


def test_name_and_url_are_required_on_creation(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    assert client.post("/api/rss/feeds", json={"url": URL}, headers=csrf).status_code == 422
    assert client.post("/api/rss/feeds", json={"name": "x"}, headers=csrf).status_code == 422


# --- header secrets ------------------------------------------------------------------------------


def test_header_values_are_never_returned(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    created = _create(client, csrf, headers={"X-Api-Token": SECRET})
    assert created["headers"] == [{"name": "X-Api-Token", "configured": True}]
    assert SECRET not in client.get("/api/rss/feeds").text


def test_header_values_are_encrypted_in_the_database(
    api: tuple[TestClient, dict[str, str]], data_dir: Path
) -> None:
    client, csrf = api
    _create(client, csrf, headers={"X-Api-Token": SECRET})
    assert SECRET.encode() not in disk_bytes(data_dir)
    (row,) = raw_query(data_dir, "SELECT headers_enc FROM rss_feeds")
    assert row["headers_enc"]


def test_a_null_header_value_keeps_the_stored_one(
    api: tuple[TestClient, dict[str, str]], upstream: Upstream
) -> None:
    client, csrf = api
    feed = _create(client, csrf, headers={"X-Api-Token": SECRET})
    updated = client.put(
        f"/api/rss/feeds/{feed['id']}",
        json={"headers": {"X-Api-Token": None, "X-Other": "autre"}},
        headers=csrf,
    ).json()
    assert [h["name"] for h in updated["headers"]] == ["X-Api-Token", "X-Other"]
    client.post("/api/rss/feeds/test", json={"feed_id": feed["id"]}, headers=csrf)
    assert upstream.requests[-1].headers["x-api-token"] == SECRET


def test_a_new_header_value_replaces_the_stored_one(
    api: tuple[TestClient, dict[str, str]], upstream: Upstream
) -> None:
    client, csrf = api
    feed = _create(client, csrf, headers={"X-Api-Token": SECRET})
    client.put(
        f"/api/rss/feeds/{feed['id']}", json={"headers": {"X-Api-Token": "nouveau"}}, headers=csrf
    )
    client.post("/api/rss/feeds/test", json={"feed_id": feed["id"]}, headers=csrf)
    assert upstream.requests[-1].headers["x-api-token"] == "nouveau"


def test_an_absent_header_name_is_removed(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    feed = _create(client, csrf, headers={"X-A": "1", "X-B": "2"})
    updated = client.put(
        f"/api/rss/feeds/{feed['id']}", json={"headers": {"X-A": None}}, headers=csrf
    ).json()
    assert [h["name"] for h in updated["headers"]] == ["X-A"]


def test_an_update_without_headers_keeps_them_all(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    feed = _create(client, csrf, headers={"X-A": "1"})
    updated = client.put(
        f"/api/rss/feeds/{feed['id']}", json={"name": "Autre"}, headers=csrf
    ).json()
    assert updated["name"] == "Autre"
    assert [h["name"] for h in updated["headers"]] == ["X-A"]


def test_an_empty_headers_object_removes_them_all(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    feed = _create(client, csrf, headers={"X-A": "1"})
    updated = client.put(f"/api/rss/feeds/{feed['id']}", json={"headers": {}}, headers=csrf).json()
    assert updated["headers"] == []


# --- update / delete -------------------------------------------------------------------------------


def test_a_partial_update_changes_only_the_given_fields(
    api: tuple[TestClient, dict[str, str]],
) -> None:
    client, csrf = api
    feed = _create(client, csrf, media_type="tv", user_agent="UA-Fictif")
    updated = client.put(
        f"/api/rss/feeds/{feed['id']}", json={"enabled": False}, headers=csrf
    ).json()
    assert updated["enabled"] is False
    assert (updated["media_type"], updated["user_agent"], updated["newznab_category"]) == (
        "tv",
        "UA-Fictif",
        5000,
    )


def test_an_explicit_null_clears_a_nullable_field(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    feed = _create(client, csrf, user_agent="UA-Fictif", client_category="tv-rss")
    updated = client.put(
        f"/api/rss/feeds/{feed['id']}",
        json={"user_agent": None, "client_category": None},
        headers=csrf,
    ).json()
    assert (updated["user_agent"], updated["client_category"]) == (None, None)


def test_updating_an_unknown_feed_is_a_404(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    response = client.put("/api/rss/feeds/999", json={"name": "x"}, headers=csrf)
    assert (response.status_code, response.json()["error"]["code"]) == (404, "feed_not_found")


def test_delete_removes_the_feed_and_its_items(
    api: tuple[TestClient, dict[str, str]], data_dir: Path
) -> None:
    client, csrf = api
    feed = _create(client, csrf)
    _insert_item(data_dir, int(str(feed["id"])), "indexed")
    assert client.delete(f"/api/rss/feeds/{feed['id']}", headers=csrf).status_code == 204
    assert client.get("/api/rss/feeds").json() == []
    assert raw_query(data_dir, "SELECT 1 FROM rss_items") == []


def test_deleting_an_unknown_feed_is_a_404(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    assert client.delete("/api/rss/feeds/999", headers=csrf).status_code == 404


@pytest.mark.parametrize("status", ["searching", "sending"])
def test_deleting_a_feed_with_an_item_in_progress_is_a_409(
    api: tuple[TestClient, dict[str, str]], data_dir: Path, status: str
) -> None:
    client, csrf = api
    feed = _create(client, csrf)
    _insert_item(data_dir, int(str(feed["id"])), status)
    response = client.delete(f"/api/rss/feeds/{feed['id']}", headers=csrf)
    assert (response.status_code, response.json()["error"]["code"]) == (409, "feed_busy")
    assert len(client.get("/api/rss/feeds").json()) == 1


def test_a_queued_item_does_not_block_the_deletion(
    api: tuple[TestClient, dict[str, str]], data_dir: Path
) -> None:
    client, csrf = api
    feed = _create(client, csrf)
    _insert_item(data_dir, int(str(feed["id"])), "queued")
    assert client.delete(f"/api/rss/feeds/{feed['id']}", headers=csrf).status_code == 204


def test_delete_removes_the_log_lines_of_its_items(
    api: tuple[TestClient, dict[str, str]], data_dir: Path
) -> None:
    client, csrf = api
    feed = _create(client, csrf)
    _insert_item(data_dir, int(str(feed["id"])), "error")
    raw_execute(
        data_dir,
        "INSERT INTO queue_logs (item_id, seq, attempt, at, level, message)"
        " SELECT id, 1, 1, 'x', 'info', 'line' FROM rss_items",
    )
    assert client.delete(f"/api/rss/feeds/{feed['id']}", headers=csrf).status_code == 204
    assert raw_query(data_dir, "SELECT 1 FROM queue_logs") == []


def test_delete_keeps_the_items_of_the_other_feeds(
    api: tuple[TestClient, dict[str, str]], data_dir: Path
) -> None:
    client, csrf = api
    gone, kept = _create(client, csrf, name="A"), _create(client, csrf, name="B")
    _insert_item(data_dir, int(str(gone["id"])), "indexed")
    _insert_item(data_dir, int(str(kept["id"])), "indexed")
    assert client.delete(f"/api/rss/feeds/{gone['id']}", headers=csrf).status_code == 204
    remaining = [r["feed_id"] for r in raw_query(data_dir, "SELECT feed_id FROM rss_items")]
    assert remaining == [kept["id"]]


# --- item stats ------------------------------------------------------------------------------------


def test_a_new_feed_has_no_items(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    feed = _create(client, csrf)
    assert feed["item_stats"] == {"total": 0, "indexed": 0, "active": 0, "sent": 0, "failed": 0}


def test_item_stats_count_the_items_of_the_feed_by_stage(
    api: tuple[TestClient, dict[str, str]], data_dir: Path
) -> None:
    client, csrf = api
    feed_id = int(str(_create(client, csrf)["id"]))
    statuses = ["indexed", "indexed", "queued", "searching", "sending", "sent_to_client",
                "error", "cancelled"]  # fmt: skip
    for status in statuses:
        _insert_item(data_dir, feed_id, status)
    (listed,) = client.get("/api/rss/feeds").json()
    assert listed["item_stats"] == {"total": 8, "indexed": 2, "active": 3, "sent": 1, "failed": 2}


def test_item_stats_count_the_entries_removed_from_the_queue_view(
    api: tuple[TestClient, dict[str, str]], data_dir: Path
) -> None:
    client, csrf = api
    feed_id = int(str(_create(client, csrf)["id"]))
    _insert_item(data_dir, feed_id, "sent_to_client")
    raw_execute(data_dir, "UPDATE rss_items SET hidden_at = 'x'")
    (listed,) = client.get("/api/rss/feeds").json()
    assert (listed["item_stats"]["total"], listed["item_stats"]["sent"]) == (1, 1)


def test_item_stats_are_per_feed_and_ignore_manual_entries(
    api: tuple[TestClient, dict[str, str]], data_dir: Path
) -> None:
    client, csrf = api
    first = int(str(_create(client, csrf, name="A")["id"]))
    second = int(str(_create(client, csrf, name="B")["id"]))
    _insert_item(data_dir, first, "indexed")
    _insert_item(data_dir, first, "indexed")
    _insert_item(data_dir, second, "queued")
    raw_execute(
        data_dir,
        "INSERT INTO rss_items (source, dedup_key, title, release_name, status, created_at,"
        " updated_at, last_seen_at) VALUES ('manual', 'm', 'T', 'R', 'queued', 'x', 'x', 'x')",
    )
    totals = {f["name"]: f["item_stats"]["total"] for f in client.get("/api/rss/feeds").json()}
    assert totals == {"A": 2, "B": 1}


def _insert_item(data_dir: Path, feed_id: int, status: str) -> None:
    (row,) = raw_query(data_dir, "SELECT COUNT(*) AS n FROM rss_items")
    raw_execute(
        data_dir,
        "INSERT INTO rss_items (feed_id, dedup_key, title, release_name, status, created_at,"
        " updated_at, last_seen_at) VALUES (?, ?, 'T', 'R', ?, 'x', 'x', 'x')",
        (feed_id, f"k{row['n']}", status),
    )


# --- test endpoint ---------------------------------------------------------------------------------


def test_the_test_endpoint_reports_the_items_without_saving(
    api: tuple[TestClient, dict[str, str]], data_dir: Path
) -> None:
    client, csrf = api
    response = client.post("/api/rss/feeds/test", json={"url": URL}, headers=csrf)
    body = response.json()
    assert response.status_code == 200
    assert (body["ok"], body["http_status"], body["item_count"], body["byparr_used"]) == (
        True,
        200,
        2,
        False,
    )
    assert body["items"][0] == {
        "release_name": "La.Fable.Lunaire.2026.FICTIF.1080p",
        "filename": "FICTIFSUBJ01",
        "groups": ["alt.binaries.fictif"],
        "password_set": True,
        "pub_date": "2026-01-10T11:30:00Z",
        "category_label": "Films HD",
        "fields": {
            "subject": "FICTIFSUBJ01",
            "release": "La.Fable.Lunaire.2026.FICTIF.1080p",
            "groups": ["alt.binaries.fictif"],
            "password": True,
            "pub_date": "2026-01-10T11:30:00Z",
            "title": "La Fable Lunaire (2026)",
            "guid": "https://forum.example.invalid/?page=newsgroups&post_id=100001",
            "link": "https://forum.example.invalid/?page=newsgroups&post_id=100001",
            "category": "Films HD",
            "language": "Francais",
            "subtitles": "Aucun",
            "size": None,
            "poster": None,
        },
        "matched": {
            "subject": "filename",
            "release": "release",
            "groups": "group",
            "password": "password",
            "pub_date": "pubDate",
            "title": "title",
            "guid": "guid",
            "link": "link",
            "category": "category",
            "language": "language",
            "subtitles": "subtitles",
            "size": None,
            "poster": None,
        },
        "missing": [],
    }
    assert client.get("/api/rss/feeds").json() == []
    assert raw_query(data_dir, "SELECT 1 FROM rss_feeds") == []


def test_the_test_endpoint_never_returns_a_password(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    response = client.post("/api/rss/feeds/test", json={"url": URL}, headers=csrf)
    assert FICTIONAL_PASSWORD not in response.text


def test_the_test_endpoint_returns_at_most_five_items(
    api: tuple[TestClient, dict[str, str]], upstream: Upstream
) -> None:
    from tests.rss_support import feed_with, item

    client, csrf = api
    upstream.body = feed_with(*(item(guid=f"g{n}", title=f"T{n}") for n in range(8)))
    body = client.post("/api/rss/feeds/test", json={"url": URL}, headers=csrf).json()
    assert (body["item_count"], len(body["items"])) == (8, 5)


def test_the_test_endpoint_sends_the_user_agent_and_headers(
    api: tuple[TestClient, dict[str, str]], upstream: Upstream
) -> None:
    client, csrf = api
    client.post(
        "/api/rss/feeds/test",
        json={"url": URL, "user_agent": "UA-Fictif/2", "headers": {"X-Api-Token": SECRET}},
        headers=csrf,
    )
    sent = upstream.requests[0].headers
    assert (sent["user-agent"], sent["x-api-token"]) == ("UA-Fictif/2", SECRET)


def test_the_test_endpoint_defaults_to_the_monkarr_user_agent(
    api: tuple[TestClient, dict[str, str]], upstream: Upstream
) -> None:
    client, csrf = api
    client.post("/api/rss/feeds/test", json={"url": URL}, headers=csrf)
    assert upstream.requests[0].headers["user-agent"].startswith("Monkarr/")


def test_the_test_endpoint_uses_byparr_cookies(
    api: tuple[TestClient, dict[str, str]], upstream: Upstream
) -> None:
    client, csrf = api
    client.put("/api/settings", json={"byparr": {"url": BYPARR}}, headers=csrf)
    body = client.post(
        "/api/rss/feeds/test", json={"url": URL, "use_byparr": True}, headers=csrf
    ).json()
    assert body["byparr_used"] is True
    direct = upstream.requests[-1]
    assert direct.headers["cookie"] == "cf=cookie-fictif"
    assert direct.headers["user-agent"] == "Navigateur-Fictif/1"


def test_the_test_endpoint_reuses_the_stored_secrets_of_a_feed(
    api: tuple[TestClient, dict[str, str]], upstream: Upstream
) -> None:
    client, csrf = api
    feed = _create(client, csrf, headers={"X-Api-Token": SECRET})
    client.post(
        "/api/rss/feeds/test",
        json={"feed_id": feed["id"], "url": "https://autre.example.invalid/rss",
              "headers": {"X-Api-Token": None}},
        headers=csrf,
    )  # fmt: skip
    assert upstream.requests[-1].headers["x-api-token"] == SECRET


def test_the_test_endpoint_does_not_touch_the_stored_feed(
    api: tuple[TestClient, dict[str, str]],
) -> None:
    client, csrf = api
    feed = _create(client, csrf)
    client.post("/api/rss/feeds/test", json={"feed_id": feed["id"]}, headers=csrf)
    stored = client.get("/api/rss/feeds").json()[0]
    assert (stored["last_checked_at"], stored["last_status"]) == (None, None)


def test_an_unknown_feed_id_in_the_test_is_a_422(api: tuple[TestClient, dict[str, str]]) -> None:
    client, csrf = api
    response = client.post("/api/rss/feeds/test", json={"url": URL, "feed_id": 99}, headers=csrf)
    assert response.status_code == 422


def test_a_server_error_is_reported_with_a_code_and_no_secret(
    api: tuple[TestClient, dict[str, str]], upstream: Upstream
) -> None:
    client, csrf = api
    upstream.status = 503
    response = client.post(
        "/api/rss/feeds/test", json={"url": URL, "headers": {"X-Api-Token": SECRET}}, headers=csrf
    )
    body = response.json()
    assert (body["ok"], body["error_code"], body["http_status"]) == (False, "http_status", 503)
    assert body["items"] == []
    assert SECRET not in response.text


@pytest.mark.parametrize(
    ("document", "code"),
    [(b"<html>Just a moment</html>", "not_rss"), (b"pas du xml", "invalid_xml"),
     (b"<!DOCTYPE x><rss/>", "forbidden_xml")],
)  # fmt: skip
def test_a_document_that_is_not_a_feed_has_an_explicit_code(
    api: tuple[TestClient, dict[str, str]], upstream: Upstream, document: bytes, code: str
) -> None:
    client, csrf = api
    upstream.body = document
    body = client.post("/api/rss/feeds/test", json={"url": URL}, headers=csrf).json()
    assert (body["ok"], body["error_code"]) == (False, code)


# --- raw rows are sane ---------------------------------------------------------------------------


def test_the_database_is_reachable_by_a_new_connection(
    api: tuple[TestClient, dict[str, str]], data_dir: Path
) -> None:
    client, csrf = api
    _create(client, csrf, name="Visible")
    conn = sqlite3.connect(data_dir / DB_FILENAME)
    try:
        assert conn.execute("SELECT name FROM rss_feeds").fetchone()[0] == "Visible"
    finally:
        conn.close()


@pytest.mark.parametrize(
    ("media_type", "category"),
    [("console", 1000), ("audio", 3000), ("pc", 4000), ("xxx", 6000), ("books", 7000)],
)
def test_standard_media_types_set_their_category_and_no_target(
    api: tuple[TestClient, dict[str, str]], media_type: str, category: int
) -> None:
    client, csrf = api
    feed = _create(client, csrf, media_type=media_type)
    assert (feed["newznab_category"], feed["category_target"]) == (category, "none")


# --- Byparr URL in the Settings (R14.8) ------------------------------------------------------------


def _set_byparr(client: TestClient, csrf: dict[str, str], url: str | None) -> None:
    response = client.put("/api/settings", json={"byparr": {"url": url}}, headers=csrf)
    assert response.status_code == 200, response.text


def test_the_byparr_url_is_not_set_by_default(api: tuple[TestClient, dict[str, str]]) -> None:
    client, _ = api
    assert client.get("/api/settings").json()["byparr"]["url"] is None


def test_the_byparr_url_is_saved_and_can_be_cleared(
    api: tuple[TestClient, dict[str, str]],
) -> None:
    client, csrf = api
    _set_byparr(client, csrf, BYPARR)
    assert client.get("/api/settings").json()["byparr"]["url"] == BYPARR
    _set_byparr(client, csrf, None)
    assert client.get("/api/settings").json()["byparr"]["url"] is None


@pytest.mark.parametrize(
    "url", ["ftp://byparr.example.invalid", "byparr:8191", "http://u:p@byparr.example.invalid", ""]
)
def test_an_invalid_byparr_url_is_refused(api: tuple[TestClient, dict[str, str]], url: str) -> None:
    client, csrf = api
    response = client.put("/api/settings", json={"byparr": {"url": url}}, headers=csrf)
    assert response.status_code == 422
    assert client.get("/api/settings").json()["byparr"]["url"] is None


def test_a_feed_can_use_byparr_once_its_url_is_set(
    api: tuple[TestClient, dict[str, str]],
) -> None:
    client, csrf = api
    _set_byparr(client, csrf, BYPARR)
    assert _create(client, csrf, use_byparr=True)["use_byparr"] is True


def test_turning_byparr_on_without_its_url_is_refused(
    api: tuple[TestClient, dict[str, str]],
) -> None:
    client, csrf = api
    feed = _create(client, csrf)
    response = client.put(f"/api/rss/feeds/{feed['id']}", json={"use_byparr": True}, headers=csrf)
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["loc"] == ["body", "use_byparr"]


def test_a_feed_keeps_byparr_when_its_url_is_cleared(
    api: tuple[TestClient, dict[str, str]],
) -> None:
    client, csrf = api
    _set_byparr(client, csrf, BYPARR)
    feed = _create(client, csrf, use_byparr=True)
    _set_byparr(client, csrf, None)
    response = client.put(
        f"/api/rss/feeds/{feed['id']}", json={"name": "Renomme", "use_byparr": True}, headers=csrf
    )
    assert (response.status_code, response.json()["use_byparr"]) == (200, True)


def test_a_feed_no_longer_takes_its_own_byparr_url(
    api: tuple[TestClient, dict[str, str]],
) -> None:
    client, csrf = api
    response = client.post(
        "/api/rss/feeds", json={"name": "F", "url": URL, "byparr_url": BYPARR}, headers=csrf
    )
    assert response.status_code == 422


def test_the_test_endpoint_reports_byparr_not_configured(
    api: tuple[TestClient, dict[str, str]], upstream: Upstream
) -> None:
    client, csrf = api
    body = client.post(
        "/api/rss/feeds/test", json={"url": URL, "use_byparr": True}, headers=csrf
    ).json()
    assert (body["ok"], body["error_code"]) == (False, "byparr_not_configured")
    assert upstream.requests == []
