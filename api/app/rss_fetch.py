"""Fetching a feed over HTTP(S) with httpx2, optionally through Byparr (ADR 0012, section 7).

Limits: http/https only, timeout, at most `MAX_REDIRECTS` redirects (followed by hand so the
custom headers and cookies never follow a redirect to another origin), body streamed and
capped. Local-network destinations are allowed on purpose (Byparr, trackers behind a VPN).

Byparr is used in cookie mode only: `POST {byparr_url}/v1` with `returnOnlyCookies`, then the
feed is fetched directly with the returned cookies and user agent plus the custom headers.

Never raises for network problems and never returns or logs a header value, a cookie, a URL
or a server message: the result carries a stable error code and a fixed message.
"""

import ssl
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx2

from app.rss_parser import MAX_FEED_BYTES
from app.settings_models import DEFAULT_BYPARR_TIMEOUT_SECONDS
from app.validation import is_http_url

DEFAULT_TIMEOUT = 20.0
BYPARR_ANSWER_MARGIN_SECONDS = 10
"""Added to Byparr's own limit: the time its answer takes to come back."""
MAX_REDIRECTS = 5
MAX_BYPARR_BYTES = 1024 * 1024
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})

MESSAGES: dict[str, str] = {
    "invalid_url": "The URL must be an http or https URL.",
    "timeout": "The server did not answer in time.",
    "dns": "The host name could not be resolved.",
    "connect": "The server could not be reached.",
    "tls": "The TLS connection failed (certificate or protocol).",
    "network": "A network error interrupted the request.",
    "http_status": "The server answered with an error status.",
    "too_large": "The feed is larger than the allowed size.",
    "too_many_redirects": "The server redirected too many times.",
    "bad_redirect": "The server sent an unusable redirect.",
    "byparr_not_configured": "Byparr is not configured: set its URL in Settings > Byparr.",
    "byparr_unreachable": "Byparr could not be reached.",
    "byparr_failed": "Byparr could not solve the request.",
    "invalid_xml": "The document is not valid XML.",
    "forbidden_xml": "The document declares a DOCTYPE or an entity.",
    "not_rss": "The document is not an RSS 2.0 feed.",
}


def message_for(code: str) -> str:
    return MESSAGES.get(code, "The feed could not be read.")


@dataclass(frozen=True)
class FeedSource:
    """Everything needed to fetch one feed (header values are secrets: hidden from repr)."""

    url: str
    user_agent: str | None = None
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)
    use_byparr: bool = False
    byparr_url: str | None = None
    """The Byparr URL of the Settings (one for every feed), None when it is not set."""
    byparr_timeout_seconds: int = DEFAULT_BYPARR_TIMEOUT_SECONDS
    """How long Byparr may take to open the feed (Settings > Byparr), sent as `maxTimeout`."""


@dataclass(frozen=True)
class FetchResult:
    ok: bool
    body: bytes | None = None
    http_status: int | None = None
    error_code: str | None = None
    message: str | None = None
    byparr_used: bool = False


Fetch = Callable[[FeedSource], Awaitable[FetchResult]]


def _failure(code: str, http_status: int | None = None, byparr_used: bool = False) -> FetchResult:
    return FetchResult(False, None, http_status, code, message_for(code), byparr_used)


def _origin(url: str) -> tuple[str, str | None, int | None]:
    parts = urlsplit(url)
    return parts.scheme, parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)


def _cause_chain(error: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    current: BaseException | None = error
    while current is not None and current not in chain:
        chain.append(current)
        current = current.__cause__ or current.__context__
    return chain


def classify_error(error: BaseException) -> str:
    """Stable code of a transport failure (no message of the error is kept)."""
    if isinstance(error, httpx2.TimeoutException):
        return "timeout"
    chain = _cause_chain(error)
    if any(isinstance(e, ssl.SSLError) for e in chain):
        return "tls"
    if any(isinstance(e, OSError) and getattr(e, "errno", None) == -2 for e in chain) or any(
        type(e).__name__ == "gaierror" for e in chain
    ):
        return "dns"
    if isinstance(error, httpx2.ConnectError):
        return "connect"
    return "network"


class FeedFetcher:
    """Callable `Fetch` implementation (the transport is injectable for tests)."""

    def __init__(
        self,
        app_version: str,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_bytes: int = MAX_FEED_BYTES,
    ) -> None:
        self._default_user_agent = f"Monkarr/{app_version}"
        self._transport = transport
        self._timeout = timeout
        self._max_bytes = max_bytes

    async def __call__(self, source: FeedSource) -> FetchResult:
        if not is_http_url(source.url):
            return _failure("invalid_url")
        user_agent = source.user_agent or self._default_user_agent
        cookie_header: str | None = None
        byparr_used = False
        try:
            async with httpx2.AsyncClient(
                transport=self._transport, timeout=self._timeout, trust_env=False
            ) as client:
                if source.use_byparr:
                    solved = await self._byparr(client, source)
                    if isinstance(solved, FetchResult):
                        return solved
                    cookie_header, solved_agent = solved
                    user_agent = solved_agent or user_agent
                    byparr_used = True
                return await self._get(client, source, user_agent, cookie_header, byparr_used)
        except httpx2.HTTPError as error:
            return _failure(classify_error(error), byparr_used=byparr_used)

    async def _byparr(
        self, client: httpx2.AsyncClient, source: FeedSource
    ) -> FetchResult | tuple[str | None, str | None]:
        """Solve through Byparr: returns (Cookie header, user agent) or a failure result."""
        if not source.byparr_url:
            return _failure("byparr_not_configured")
        if not is_http_url(source.byparr_url):
            return _failure("byparr_failed")
        payload = {
            "cmd": "request.get",
            "url": source.url,
            "maxTimeout": source.byparr_timeout_seconds * 1000,
            "returnOnlyCookies": True,
        }
        try:
            response = await client.post(
                source.byparr_url.rstrip("/") + "/v1",
                json=payload,
                timeout=source.byparr_timeout_seconds + BYPARR_ANSWER_MARGIN_SECONDS,
            )
        except httpx2.HTTPError:
            return _failure("byparr_unreachable")
        if response.status_code != 200 or len(response.content) > MAX_BYPARR_BYTES:
            return _failure("byparr_failed")
        try:
            body: Any = response.json()
            solution = body["solution"]
            if body.get("status") != "ok":
                raise ValueError
            cookies = [
                f"{c['name']}={c['value']}"
                for c in solution.get("cookies", [])
                if isinstance(c, dict)
                and isinstance(c.get("name"), str)
                and isinstance(c.get("value"), str)
                and not any(ch in c["name"] + c["value"] for ch in ";\r\n")
            ]
            agent = solution.get("userAgent")
        except ValueError, KeyError, TypeError, AttributeError:
            return _failure("byparr_failed")
        user_agent = agent if isinstance(agent, str) and agent and len(agent) < 500 else None
        if user_agent is not None and any(ch in user_agent for ch in "\r\n"):
            user_agent = None
        return ("; ".join(cookies) or None, user_agent)

    async def _get(
        self,
        client: httpx2.AsyncClient,
        source: FeedSource,
        user_agent: str,
        cookie_header: str | None,
        byparr_used: bool,
    ) -> FetchResult:
        url = source.url
        headers: dict[str, str] = dict(source.headers)
        if cookie_header:
            existing = next((k for k in headers if k.lower() == "cookie"), None)
            joined = f"{headers.pop(existing)}; {cookie_header}" if existing else cookie_header
            headers["Cookie"] = joined
        headers["User-Agent"] = user_agent
        for _ in range(MAX_REDIRECTS + 1):
            async with client.stream(
                "GET", url, headers=headers, follow_redirects=False
            ) as response:
                status = response.status_code
                if status in REDIRECT_STATUSES:
                    location = response.headers.get("location")
                    target = urljoin(url, location) if location else ""
                    if not is_http_url(target):
                        return _failure("bad_redirect", status, byparr_used)
                    if _origin(target) != _origin(url):
                        # Secrets stay with the origin they were configured for.
                        headers = {"User-Agent": user_agent}
                    url = target
                    continue
                if not 200 <= status < 300:
                    return _failure("http_status", status, byparr_used)
                declared = response.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > self._max_bytes:
                    return _failure("too_large", status, byparr_used)
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > self._max_bytes:
                        return _failure("too_large", status, byparr_used)
                return FetchResult(True, bytes(body), status, byparr_used=byparr_used)
        return _failure("too_many_redirects", None, byparr_used)
