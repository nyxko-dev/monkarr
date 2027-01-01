"""Minimal NZBGet JSON-RPC transport shared by the connection test and the NZB push.

It owns everything that touches the network: URL, basic auth, TLS verification,
no redirect, no environment proxy, capped response. It only ever returns a fixed
diagnostic code and, on success, the raw reply bytes; error bodies are dropped
(they could echo credentials or file names).
"""

import httpx2

from app.client_http import (
    MAX_RESPONSE_BYTES,
    RpcReply,
    classify_connect_error,
    host_in_url,
)
from app.settings_models import NzbgetSettings

__all__ = [
    "MAX_RESPONSE_BYTES",
    "RpcReply",
    "basic_auth",
    "classify_connect_error",
    "jsonrpc_url",
    "post_jsonrpc",
]


def jsonrpc_url(settings: NzbgetSettings) -> str:
    scheme = "https" if settings.ssl else "http"
    return f"{scheme}://{host_in_url(settings.host)}:{settings.port}/jsonrpc"


def basic_auth(settings: NzbgetSettings) -> tuple[str, str] | None:
    if not settings.username:
        return None
    return (settings.username, settings.password.get_secret_value() if settings.password else "")


async def post_jsonrpc(
    settings: NzbgetSettings,
    payload: bytes,
    timeout: float,
    *,
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> RpcReply:
    """POST a JSON body to `/jsonrpc`. Never raises for network problems.

    `max_bytes` caps the response (64 KiB by default; `listgroups` and `history`
    return every queue/history entry, so the progress client raises it).
    """
    try:
        async with httpx2.AsyncClient(
            timeout=timeout, follow_redirects=False, trust_env=False
        ) as client:
            async with client.stream(
                "POST",
                jsonrpc_url(settings),
                content=payload,
                headers={"Content-Type": "application/json"},
                auth=basic_auth(settings),
            ) as response:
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
