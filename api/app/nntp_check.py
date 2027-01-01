"""Usenet connection test: a tiny NNTP client over asyncio streams.

`nntplib` is gone in Python 3.13+, and only a handshake is needed: TCP, TLS with
certificate verification (when `ssl` is on), greeting, AUTHINFO USER/PASS, QUIT.

The result only carries a fixed diagnostic code and a fixed message. Server
banner text is never returned (it may contain addresses or account data) and the
credentials are never logged or echoed. Only the numeric reply code is used.
"""

import asyncio
import contextlib
import ssl

from app.api_models import ConnectionDiagnostic, ConnectionTestResult
from app.settings_models import UsenetSettings

DEFAULT_TIMEOUT_SECONDS = 15.0
MAX_LINE_BYTES = 2048

_MESSAGES: dict[ConnectionDiagnostic, str] = {
    "ok": "Connection and authentication succeeded.",
    "not_configured": (
        "The Usenet provider is incomplete: host, user name and password are required."
    ),
    "timeout": "The server did not answer in time.",
    "connection_refused": "The connection was refused: check the host and the port.",
    "host_unreachable": "The host cannot be reached: check the host name and the network.",
    "tls_certificate": "The TLS certificate of the server could not be verified.",
    "tls_error": "The TLS handshake failed: check the port and the SSL setting.",
    "connection_closed": "The server closed the connection unexpectedly.",
    "unexpected_greeting": "The server did not accept the connection.",
    "too_many_connections": (
        "The server answered 502: too many connections or access refused. "
        "Close other clients (or reduce the connection count) and try again."
    ),
    "auth_failed": "Authentication failed: check the user name and the password.",
    "protocol_error": "The server answered with an unexpected reply.",
}


def _result(code: ConnectionDiagnostic, suffix: str = "") -> ConnectionTestResult:
    return ConnectionTestResult(
        ok=code == "ok", diagnostic_code=code, message=_MESSAGES[code] + suffix
    )


class _NntpFailure(Exception):
    """Internal: a diagnostic to return."""

    def __init__(self, code: ConnectionDiagnostic, suffix: str = "") -> None:
        super().__init__(code)
        self.result = _result(code, suffix)


async def _read_code(reader: asyncio.StreamReader) -> int:
    """Read one reply line and return its 3-digit code (the text is discarded)."""
    try:
        line = await reader.readline()
    except ValueError, asyncio.LimitOverrunError:
        raise _NntpFailure("protocol_error") from None
    if not line:
        raise _NntpFailure("connection_closed")
    head = line[:3]
    if (
        len(head) < 3
        or not head.isdigit()
        or (len(line) > 3 and line[3:4] not in (b" ", b"\r", b"\n"))
    ):
        raise _NntpFailure("protocol_error")
    return int(head)


def _code_suffix(code: int) -> str:
    return f" (reply code {code})"


async def _handshake(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, user: str, password: str
) -> None:
    greeting = await _read_code(reader)
    if greeting == 502:
        raise _NntpFailure("too_many_connections")
    if greeting not in (200, 201):
        raise _NntpFailure("unexpected_greeting", _code_suffix(greeting))

    writer.write(f"AUTHINFO USER {user}\r\n".encode())
    await writer.drain()
    reply = await _read_code(reader)
    if reply == 381:
        writer.write(f"AUTHINFO PASS {password}\r\n".encode())
        await writer.drain()
        reply = await _read_code(reader)
    if reply == 281:
        return
    if reply in (481, 482):
        raise _NntpFailure("auth_failed")
    if reply == 502:
        raise _NntpFailure("too_many_connections")
    raise _NntpFailure("protocol_error", _code_suffix(reply))


def _classify(error: BaseException) -> ConnectionTestResult:
    if isinstance(error, ssl.SSLCertVerificationError):
        return _result("tls_certificate")
    if isinstance(error, ssl.SSLError):
        return _result("tls_error")
    if isinstance(error, ConnectionRefusedError):
        return _result("connection_refused")
    if isinstance(error, ConnectionError | EOFError):
        return _result("connection_closed")
    return _result("host_unreachable")


async def check_nntp(
    settings: UsenetSettings,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ssl_context: ssl.SSLContext | None = None,
) -> ConnectionTestResult:
    """Test the saved Usenet settings. Never raises; never returns server text.

    `ssl_context` is for tests only; the default verifies the certificate chain
    and the host name against the system trust store.
    """
    if not settings.host or not settings.username or settings.password is None:
        return _result("not_configured")
    context = (ssl_context or ssl.create_default_context()) if settings.ssl else None
    writer: asyncio.StreamWriter | None = None
    try:
        async with asyncio.timeout(timeout):
            reader, writer = await asyncio.open_connection(
                settings.host,
                settings.port,
                ssl=context,
                server_hostname=settings.host if context else None,
                limit=MAX_LINE_BYTES,
            )
            await _handshake(
                reader, writer, settings.username, settings.password.get_secret_value()
            )
            with contextlib.suppress(OSError):
                writer.write(b"QUIT\r\n")
                await writer.drain()
            return _result("ok")
    except _NntpFailure as failure:
        return failure.result
    except TimeoutError:
        return _result("timeout")
    except OSError as error:
        return _classify(error)
    finally:
        if writer is not None:
            writer.close()
            with contextlib.suppress(OSError, TimeoutError, asyncio.CancelledError):
                async with asyncio.timeout(2):
                    await writer.wait_closed()
