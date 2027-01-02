"""Minimal SABnzbd API transport (ADR 0021): `GET|POST {base}/api?mode=...&output=json&apikey=...`.

It owns everything that touches the network: URL, API key, TLS verification, no redirect, no
environment proxy, capped response. It only ever returns a fixed diagnostic code and, on
success, the raw reply bytes; error bodies are dropped. The API key is added here, from the
settings, so a `SabRequest` never holds it; nothing here logs a URL (it carries the key).
"""

import json
from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Protocol

import httpx2

from app.client_http import RpcReply, classify_connect_error, host_in_url
from app.download_client import DownloadClientError
from app.settings_models import SabnzbdSettings

MAX_SMALL_RESPONSE_BYTES = 256 * 1024
MAX_LIST_RESPONSE_BYTES = 16 * 1024 * 1024
"""`queue` / `history` filtered by `nzo_ids` are small, but an older SABnzbd may ignore the
filter and return every job: the same cap as NZBGet's lists."""


@dataclass(frozen=True, repr=False)
class SabRequest:
    """One API call: its query parameters and, for `addfile`, the NZB to upload (may hold a
    password and the NZB: never log it)."""

    params: tuple[tuple[str, str], ...]
    file: tuple[str, bytes] | None = None
    """(file name, content) sent as the multipart field `name`."""

    @property
    def mode(self) -> str:
        return dict(self.params).get("mode", "")

    def __repr__(self) -> str:
        return f"SabRequest(mode={self.mode!r})"


class SabnzbdTransport(Protocol):
    """`call_api`'s signature (tests inject a fake)."""

    def __call__(
        self, settings: SabnzbdSettings, request: SabRequest, timeout: float, *, max_bytes: int
    ) -> Awaitable[RpcReply]: ...


def api_url(settings: SabnzbdSettings) -> str:
    scheme = "https" if settings.ssl else "http"
    return f"{scheme}://{host_in_url(settings.host)}:{settings.port}{settings.url_base}/api"


def _query(
    settings: SabnzbdSettings, request: SabRequest
) -> list[tuple[str, str | int | float | bool | None]]:
    query: list[tuple[str, str | int | float | bool | None]] = [*request.params, ("output", "json")]
    if settings.api_key is not None:
        query.append(("apikey", settings.api_key.get_secret_value()))
    return query


async def call_api(
    settings: SabnzbdSettings,
    request: SabRequest,
    timeout: float,
    *,
    max_bytes: int = MAX_SMALL_RESPONSE_BYTES,
) -> RpcReply:
    """Call the API (GET, or a multipart POST when the request carries a file). Never raises for
    network problems."""
    query = _query(settings, request)
    try:
        async with httpx2.AsyncClient(
            timeout=timeout, follow_redirects=False, trust_env=False
        ) as client:
            if request.file is None:
                stream = client.stream("GET", api_url(settings), params=query)
            else:
                name, content = request.file
                stream = client.stream(
                    "POST",
                    api_url(settings),
                    data=dict(query),
                    files={"name": (name, content, "application/x-nzb")},
                )
            async with stream as response:
                if response.status_code in (401, 403):
                    return RpcReply("auth_failed", http_status=response.status_code)
                if response.status_code != 200:
                    return RpcReply("http_error", http_status=response.status_code)
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > max_bytes:
                        return RpcReply("invalid_response", http_status=200)
            return RpcReply("ok", bytes(body), 200)
    except httpx2.TimeoutException:
        return RpcReply("timeout")
    except httpx2.ConnectError as error:
        return RpcReply(classify_connect_error(error))
    except httpx2.TransportError:
        return RpcReply("connection_closed")
    except httpx2.HTTPError:
        return RpcReply("invalid_response")


def decode_reply(reply: RpcReply) -> dict[str, object]:
    """The JSON object of a successful call, else DownloadClientError with a fixed code.

    SABnzbd 5 answers a missing or wrong API key with HTTP 403 (`auth_failed` from `call_api`);
    older versions with HTTP 200 and `{"error": "API Key ..."}`, also `auth_failed`. Any other
    `error` is left to the caller (it means "refused" for an edit).
    """
    if reply.diagnostic != "ok" or reply.body is None:
        raise DownloadClientError(reply.diagnostic)
    try:
        data = json.loads(reply.body)
    except ValueError:
        raise DownloadClientError("invalid_response") from None
    if not isinstance(data, dict):
        raise DownloadClientError("invalid_response")
    error = data.get("error")
    if isinstance(error, str) and "api key" in error.lower():
        raise DownloadClientError("auth_failed")
    return data
