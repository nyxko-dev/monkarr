"""Static export serving: resolution order, 404 page, traversal, API never shadowed."""

import os
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.static_files import resolve_static

Factory = Callable[..., TestClient]


@pytest.fixture
def site(static_dir: Path) -> Path:
    (static_dir / "_next" / "static").mkdir(parents=True)
    (static_dir / "settings").mkdir()
    (static_dir / "index.html").write_text("<h1>INDEX-FICTIF</h1>")
    (static_dir / "404.html").write_text("<h1>NOTFOUND-FICTIF</h1>")
    (static_dir / "login.html").write_text("<h1>LOGIN-FICTIF</h1>")
    (static_dir / "settings" / "index.html").write_text("<h1>SETTINGS-FICTIF</h1>")
    (static_dir / "_next" / "static" / "app.js").write_text("console.log('fictif')")
    (static_dir / "favicon.ico").write_bytes(b"\x00\x00\x01\x00")
    (static_dir.parent / "secret.txt").write_text("OUTSIDE-SECRET-FICTIF")
    return static_dir


def test_root_serves_index_html(client: TestClient, site: Path) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "INDEX-FICTIF" in response.text
    assert response.headers["content-type"].startswith("text/html")


def test_existing_file_is_served_with_its_media_type(client: TestClient, site: Path) -> None:
    response = client.get("/_next/static/app.js")
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    assert "fictif" in response.text


def test_path_falls_back_to_dot_html(client: TestClient, site: Path) -> None:
    assert "LOGIN-FICTIF" in client.get("/login").text


def test_path_falls_back_to_directory_index(client: TestClient, site: Path) -> None:
    assert "SETTINGS-FICTIF" in client.get("/settings").text
    assert "SETTINGS-FICTIF" in client.get("/settings/").text


def test_unknown_path_serves_404_html_with_status_404(client: TestClient, site: Path) -> None:
    response = client.get("/no/such/page")
    assert response.status_code == 404
    assert "NOTFOUND-FICTIF" in response.text


def test_unknown_path_without_404_page_is_a_plain_404(client: TestClient, static_dir: Path) -> None:
    static_dir.mkdir()
    response = client.get("/nothing")
    assert response.status_code == 404


def test_missing_static_directory_does_not_break_the_api(client: TestClient) -> None:
    assert client.get("/healthz").status_code == 200
    assert client.get("/").status_code == 404
    assert client.get("/api/auth/session").status_code == 200


def test_html_is_revalidated_and_hashed_assets_are_immutable(
    client: TestClient, site: Path
) -> None:
    assert client.get("/").headers["cache-control"] == "no-cache"
    assert "immutable" in client.get("/_next/static/app.js").headers["cache-control"]


def test_head_request_is_supported(client: TestClient, site: Path) -> None:
    response = client.head("/")
    assert response.status_code == 200
    assert response.content == b""


TRAVERSAL_PATHS = [
    "/../secret.txt",
    "/..%2fsecret.txt",
    "/%2e%2e/secret.txt",
    "/%2e%2e%2fsecret.txt",
    "/settings/../../secret.txt",
    "/settings/%2e%2e/%2e%2e/secret.txt",
    "/..\\secret.txt",
    "/%5c..%5csecret.txt",
    "/%00",
    "/index.html%00.png",
    "//etc/passwd",
]


@pytest.mark.parametrize("path", TRAVERSAL_PATHS)
def test_path_traversal_never_reaches_a_file_outside_the_static_dir(
    client: TestClient, site: Path, path: str
) -> None:
    response = client.get(path)
    assert "OUTSIDE-SECRET-FICTIF" not in response.text
    assert "root:" not in response.text
    assert response.status_code in (200, 400, 404)
    if response.status_code == 200:  # normalized by the client to an in-tree path
        assert "OUTSIDE" not in response.text


@pytest.mark.parametrize(
    "url_path", ["../secret.txt", "a/../../secret.txt", "..", "x/..\\y", "bad\x00name", ".hidden"]
)
def test_resolver_refuses_suspicious_paths(site: Path, url_path: str) -> None:
    assert resolve_static(site, url_path) is None


def test_dotfiles_are_not_served(client: TestClient, site: Path) -> None:
    (site / ".env").write_text("DOTFILE-SECRET-FICTIF")
    assert "DOTFILE-SECRET-FICTIF" not in client.get("/.env").text


def test_symlink_escaping_the_static_dir_is_refused(client: TestClient, site: Path) -> None:
    os.symlink(site.parent / "secret.txt", site / "link.txt")
    response = client.get("/link.txt")
    assert "OUTSIDE-SECRET-FICTIF" not in response.text
    assert response.status_code == 404


def test_symlink_inside_the_static_dir_is_served(client: TestClient, site: Path) -> None:
    os.symlink(site / "index.html", site / "alias.html")
    assert "INDEX-FICTIF" in client.get("/alias").text


def test_unknown_api_path_never_returns_the_ui_fallback(client: TestClient, site: Path) -> None:
    response = client.get("/api/unknown")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    assert "NOTFOUND-FICTIF" not in response.text
    assert client.get("/api").status_code == 404
    assert client.get("/api/").headers["content-type"].startswith("application/json")


def test_api_routes_win_over_a_static_file_of_the_same_name(client: TestClient, site: Path) -> None:
    (site / "healthz").write_text("STATIC-HEALTHZ")
    assert client.get("/healthz").json() == {"status": "ok"}


def test_static_pages_do_not_need_authentication(client: TestClient, site: Path) -> None:
    assert client.get("/settings").status_code == 200


async def _raw_get(client: TestClient, raw_path: str) -> tuple[int, bytes]:
    """Send a request whose decoded path is exactly `raw_path` (HTTP clients would normalize it)."""
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": raw_path,
        "raw_path": raw_path.encode(),
        "query_string": b"",
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
    }
    sent: list[dict[str, object]] = []

    messages: list[dict[str, object]] = [{"type": "http.request", "body": b"", "more_body": False}]

    async def receive() -> dict[str, object]:
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def send(message: dict[str, object]) -> None:
        sent.append(message)

    await client.app(scope, receive, send)  # type: ignore[arg-type]
    status = next(int(m["status"]) for m in sent if m["type"] == "http.response.start")  # type: ignore[call-overload]
    body = b"".join(bytes(m.get("body", b"")) for m in sent if m["type"] == "http.response.body")  # type: ignore[call-overload]
    return status, body


@pytest.mark.parametrize(
    "raw_path",
    [
        "/../secret.txt",
        "/settings/../../secret.txt",
        "/..",
        "/a/../../secret.txt",
        "/..\\secret.txt",
        "/%00",
        "/index.html\x00.png",
    ],
)
async def test_decoded_traversal_paths_reaching_the_app_are_refused(
    client: TestClient, site: Path, raw_path: str
) -> None:
    status, body = await _raw_get(client, raw_path)
    assert status == 404
    assert b"OUTSIDE-SECRET-FICTIF" not in body
