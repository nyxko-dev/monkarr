"""Feed fetching: headers, user agent, limits, error codes, Byparr cookie mode (mock transport)."""

import json
import ssl

import httpx2
import pytest

from app.rss_fetch import FeedFetcher, FeedSource, classify_error
from tests.rss_support import sample_feed

URL = "https://forum.example.invalid/rss"
BYPARR = "http://byparr.example.invalid:8191"
SECRET_HEADER = "jeton-fictif-xyz"


class Recorder:
    def __init__(self, handler: object = None) -> None:
        self.requests: list[httpx2.Request] = []
        self._handler = handler

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self._handler is not None:
            return self._handler(request)  # type: ignore[operator, no-any-return]
        return httpx2.Response(200, content=sample_feed())


def _fetcher(recorder: Recorder, **kwargs: object) -> FeedFetcher:
    return FeedFetcher("1.2.3", transport=httpx2.MockTransport(recorder), **kwargs)  # type: ignore[arg-type]


async def test_a_plain_fetch_returns_the_body() -> None:
    result = await _fetcher(Recorder())(FeedSource(URL))
    assert result.ok
    assert result.body == sample_feed()
    assert result.http_status == 200
    assert not result.byparr_used


async def test_the_default_user_agent_names_the_version() -> None:
    recorder = Recorder()
    await _fetcher(recorder)(FeedSource(URL))
    assert recorder.requests[0].headers["user-agent"] == "Monkarr/1.2.3"


async def test_a_custom_user_agent_replaces_the_default() -> None:
    recorder = Recorder()
    await _fetcher(recorder)(FeedSource(URL, user_agent="Agent-Fictif/9"))
    assert recorder.requests[0].headers["user-agent"] == "Agent-Fictif/9"


async def test_custom_headers_are_sent() -> None:
    recorder = Recorder()
    await _fetcher(recorder)(FeedSource(URL, headers={"X-Api-Token": SECRET_HEADER}))
    assert recorder.requests[0].headers["x-api-token"] == SECRET_HEADER


async def test_a_non_http_scheme_is_refused_without_any_request() -> None:
    recorder = Recorder()
    result = await _fetcher(recorder)(FeedSource("file:///etc/passwd"))
    assert result.error_code == "invalid_url"
    assert recorder.requests == []


async def test_an_error_status_is_reported_with_its_code() -> None:
    result = await _fetcher(Recorder(lambda r: httpx2.Response(503)))(FeedSource(URL))
    assert (result.ok, result.error_code, result.http_status) == (False, "http_status", 503)


async def test_a_redirect_is_followed() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/rss":
            return httpx2.Response(302, headers={"location": "/moved"})
        return httpx2.Response(200, content=sample_feed())

    result = await _fetcher(Recorder(handler))(FeedSource(URL))
    assert result.ok


async def test_too_many_redirects_are_reported() -> None:
    result = await _fetcher(
        Recorder(lambda r: httpx2.Response(302, headers={"location": "/again"}))
    )(FeedSource(URL))
    assert result.error_code == "too_many_redirects"


async def test_a_redirect_to_another_scheme_is_refused() -> None:
    result = await _fetcher(
        Recorder(lambda r: httpx2.Response(302, headers={"location": "ftp://x.example.invalid/a"}))
    )(FeedSource(URL))
    assert result.error_code == "bad_redirect"


async def test_custom_headers_do_not_follow_a_redirect_to_another_origin() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "forum.example.invalid":
            return httpx2.Response(302, headers={"location": "https://cdn.example.invalid/f"})
        return httpx2.Response(200, content=sample_feed())

    recorder = Recorder(handler)
    await _fetcher(recorder)(FeedSource(URL, headers={"X-Api-Token": SECRET_HEADER}))
    assert "x-api-token" in recorder.requests[0].headers
    assert "x-api-token" not in recorder.requests[1].headers


async def test_a_body_over_the_limit_is_refused_while_streaming() -> None:
    result = await _fetcher(
        Recorder(lambda r: httpx2.Response(200, content=b"x" * 500)), max_bytes=100
    )(FeedSource(URL))
    assert result.error_code == "too_large"


async def test_a_declared_length_over_the_limit_is_refused() -> None:
    result = await _fetcher(
        Recorder(lambda r: httpx2.Response(200, headers={"content-length": "999999"}, content=b"")),
        max_bytes=100,
    )(FeedSource(URL))
    assert result.error_code == "too_large"


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (httpx2.ReadTimeout("x"), "timeout"),
        (httpx2.ConnectTimeout("x"), "timeout"),
        (httpx2.ConnectError("x"), "connect"),
        (httpx2.ReadError("x"), "network"),
    ],
)
async def test_transport_errors_have_stable_codes(error: Exception, code: str) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise error

    result = await _fetcher(Recorder(handler))(FeedSource(URL))
    assert (result.ok, result.error_code) == (False, code)


def test_a_tls_failure_is_classified() -> None:
    error = httpx2.ConnectError("x")
    error.__cause__ = ssl.SSLCertVerificationError("bad")
    assert classify_error(error) == "tls"


def test_a_dns_failure_is_classified() -> None:
    import socket

    error = httpx2.ConnectError("x")
    error.__cause__ = socket.gaierror(-2, "Name or service not known")
    assert classify_error(error) == "dns"


async def test_error_messages_never_contain_the_url_or_secrets() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError(f"cannot reach {request.url} with {SECRET_HEADER}")

    result = await _fetcher(Recorder(handler))(
        FeedSource(URL, headers={"X-Api-Token": SECRET_HEADER})
    )
    assert result.message is not None
    assert SECRET_HEADER not in result.message
    assert "example.invalid" not in result.message


def test_header_values_are_not_in_the_source_repr() -> None:
    assert SECRET_HEADER not in repr(FeedSource(URL, headers={"X-Api-Token": SECRET_HEADER}))


# --- Byparr cookie mode ------------------------------------------------------------------------


def _byparr_handler(solution: object, byparr_status: int = 200) -> object:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if str(request.url).startswith(BYPARR):
            return httpx2.Response(byparr_status, json=solution)
        return httpx2.Response(200, content=sample_feed())

    return handler


GOOD_SOLUTION = {
    "status": "ok",
    "solution": {
        "cookies": [
            {"name": "cf_clearance", "value": "cookie-fictif"},
            {"name": "a", "value": "b"},
        ],
        "userAgent": "Navigateur-Fictif/1",
    },
}


async def test_byparr_is_asked_for_cookies_only() -> None:
    recorder = Recorder(_byparr_handler(GOOD_SOLUTION))
    await _fetcher(recorder)(FeedSource(URL, use_byparr=True, byparr_url=BYPARR))
    call = recorder.requests[0]
    assert (call.method, str(call.url)) == ("POST", BYPARR + "/v1")
    body = json.loads(call.content)
    assert body["cmd"] == "request.get"
    assert body["url"] == URL
    assert body["returnOnlyCookies"] is True
    assert body["maxTimeout"] == 60_000


async def test_byparr_gets_the_timeout_of_the_settings_and_monkarr_waits_longer() -> None:
    recorder = Recorder(_byparr_handler(GOOD_SOLUTION))
    source = FeedSource(URL, use_byparr=True, byparr_url=BYPARR, byparr_timeout_seconds=150)
    await _fetcher(recorder)(source)
    call = recorder.requests[0]
    assert json.loads(call.content)["maxTimeout"] == 150_000
    assert call.extensions["timeout"]["read"] > 150


async def test_byparr_cookies_and_user_agent_are_used_for_the_direct_fetch() -> None:
    recorder = Recorder(_byparr_handler(GOOD_SOLUTION))
    result = await _fetcher(recorder)(
        FeedSource(URL, headers={"X-Api-Token": SECRET_HEADER}, use_byparr=True, byparr_url=BYPARR)
    )
    direct = recorder.requests[1]
    assert str(direct.url) == URL
    assert direct.headers["cookie"] == "cf_clearance=cookie-fictif; a=b"
    assert direct.headers["user-agent"] == "Navigateur-Fictif/1"
    assert direct.headers["x-api-token"] == SECRET_HEADER
    assert result.byparr_used


@pytest.mark.parametrize(
    "reply",
    [{"status": "error", "message": "boom"}, {"status": "ok"}, {"status": "ok", "solution": 3}],
)
async def test_an_unusable_byparr_answer_is_a_byparr_failure(reply: object) -> None:
    recorder = Recorder(_byparr_handler(reply))
    result = await _fetcher(recorder)(FeedSource(URL, use_byparr=True, byparr_url=BYPARR))
    assert result.error_code == "byparr_failed"
    assert len(recorder.requests) == 1  # the feed itself is not fetched


async def test_a_byparr_http_error_is_a_byparr_failure() -> None:
    recorder = Recorder(_byparr_handler(GOOD_SOLUTION, byparr_status=500))
    result = await _fetcher(recorder)(FeedSource(URL, use_byparr=True, byparr_url=BYPARR))
    assert result.error_code == "byparr_failed"


async def test_an_unreachable_byparr_is_reported_as_such() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down")

    result = await _fetcher(Recorder(handler))(FeedSource(URL, use_byparr=True, byparr_url=BYPARR))
    assert result.error_code == "byparr_unreachable"


async def test_byparr_without_a_url_is_not_configured() -> None:
    result = await _fetcher(Recorder())(FeedSource(URL, use_byparr=True))
    assert result.error_code == "byparr_not_configured"
