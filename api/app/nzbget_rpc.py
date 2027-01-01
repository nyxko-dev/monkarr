"""Minimal NZBGet JSON-RPC transport shared by the connection test and the NZB push.

It owns everything that touches the network: URL, basic auth, TLS verification,
no redirect, no environment proxy, capped response. It only ever returns a fixed
diagnostic code and, on success, the raw reply bytes; error bodies are dropped
(they could echo credentials or file names).
"""

import ssl
from dataclasses import dataclass

import httpx2

from app.api_models import ConnectionDiagnostic
from app.settings_models import NzbgetSettings

MAX_RESPONSE_BYTES = 64 * 1024


@dataclass(frozen=True)
class RpcReply:
    """Outcome of one JSON-RPC HTTP call; `body` is only set when `diagnostic` is "ok"."""

    diagnostic: ConnectionDiagnostic
    body: bytes | None = None
    http_status: int | None = None


def jsonrpc_url(settings: NzbgetSettings) -> str:
    scheme = "https" if settings.ssl else "http"
    host = f"[{settings.host}]" if ":" in settings.host else settings.host
    return f"{scheme}://{host}:{settings.port}/jsonrpc"


def basic_auth(settings: NzbgetSettings) -> tuple[str, str] | None:
    if not settings.username:
        return None
    return (settings.username, settings.password.get_secret_value() if settings.password else "")


def _cause_chain(error: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    current: BaseException | None = error
    while current is not None and current not in chain:
        chain.append(current)
        current = current.__cause__ or current.__context__
    return chain


def classify_connect_error(error: BaseException) -> ConnectionDiagnostic:
    chain = _cause_chain(error)
    if any(isinstance(e, ssl.SSLCertVerificationError) for e in chain):
        return "tls_certificate"
    if any(isinstance(e, ssl.SSLError) for e in chain):
        return "tls_error"
    if any(isinstance(e, ConnectionRefusedError) for e in chain):
        return "connection_refused"
    return "host_unreachable"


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
