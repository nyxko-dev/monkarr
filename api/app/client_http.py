"""HTTP pieces shared by the download client transports (NZBGet JSON-RPC, SABnzbd API).

A transport only ever returns a fixed diagnostic code and, on success, the raw reply bytes;
error bodies are dropped (they could echo credentials or file names).
"""

import ssl
from dataclasses import dataclass

from app.api_models import ConnectionDiagnostic

MAX_RESPONSE_BYTES = 64 * 1024


@dataclass(frozen=True)
class RpcReply:
    """Outcome of one HTTP call; `body` is only set when `diagnostic` is "ok"."""

    diagnostic: ConnectionDiagnostic
    body: bytes | None = None
    http_status: int | None = None


def host_in_url(host: str) -> str:
    """An IPv6 literal goes between brackets in a URL."""
    return f"[{host}]" if ":" in host else host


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
