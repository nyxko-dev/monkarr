"""Local fake servers for the connection tests (never any real network).

Each server runs in its own thread (and event loop for NNTP), so the same
helpers serve async client tests and synchronous TestClient route tests.
"""

import asyncio
import datetime
import http.server
import ipaddress
import json
import socket
import ssl
import threading
from dataclasses import dataclass, field
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


@dataclass
class SelfSignedCert:
    cert_file: Path
    key_file: Path
    cert_pem: str


def make_self_signed_cert(directory: Path) -> SelfSignedCert:
    """Certificate for 127.0.0.1 (IP SAN), valid now, signed by itself."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "fake-nntp.invalid")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    directory.mkdir(parents=True, exist_ok=True)
    cert_file = directory / "cert.pem"
    key_file = directory / "key.pem"
    cert_file.write_bytes(cert_pem)
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return SelfSignedCert(cert_file, key_file, cert_pem.decode())


def free_port() -> int:
    """A port nothing listens on (bound then released)."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


@dataclass
class FakeNntpServer:
    """Scripted NNTP server. `commands` records the command verbs received."""

    greeting: str | None = "200 service ready"
    user_reply: str = "381 password required"
    pass_reply: str = "281 authentication accepted"
    tls: SelfSignedCert | None = None
    commands: list[str] = field(default_factory=list)
    port: int = 0
    _loop: asyncio.AbstractEventLoop | None = None
    _server: asyncio.Server | None = None
    _thread: threading.Thread | None = None

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            if self.greeting is None:  # accept and stay silent (timeout scenario)
                await asyncio.sleep(30)
                return
            writer.write(f"{self.greeting}\r\n".encode())
            await writer.drain()
            while line := await reader.readline():
                verb = line.decode(errors="replace").split(" ")[0].strip().upper()
                self.commands.append(verb)
                reply = {
                    "AUTHINFO": self._auth_reply(line),
                    "QUIT": "205 bye",
                }.get(verb, "500 what?")
                writer.write(f"{reply}\r\n".encode())
                await writer.drain()
                if verb == "QUIT":
                    break
        except ConnectionError, asyncio.CancelledError, ssl.SSLError:
            pass
        finally:
            writer.close()

    def _auth_reply(self, line: bytes) -> str:
        return self.user_reply if line.upper().startswith(b"AUTHINFO USER") else self.pass_reply

    def start(self) -> FakeNntpServer:
        ready = threading.Event()

        def run() -> None:
            loop = asyncio.new_event_loop()
            self._loop = loop
            asyncio.set_event_loop(loop)
            context = None
            if self.tls is not None:
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.load_cert_chain(self.tls.cert_file, self.tls.key_file)
            self._server = loop.run_until_complete(
                asyncio.start_server(self._handle, "127.0.0.1", 0, ssl=context)
            )
            self.port = self._server.sockets[0].getsockname()[1]
            ready.set()
            loop.run_forever()

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()
        assert ready.wait(5)
        return self

    def stop(self) -> None:
        loop, server = self._loop, self._server
        if loop is None or server is None:
            return

        async def shutdown() -> None:
            server.close()
            for task in asyncio.all_tasks():
                if task is not asyncio.current_task():
                    task.cancel()

        asyncio.run_coroutine_threadsafe(shutdown(), loop).result(5)
        loop.call_soon_threadsafe(loop.stop)
        if self._thread is not None:
            self._thread.join(5)


@dataclass
class FakeHttpServer:
    """Tiny HTTP server answering every GET and POST with a scripted status/body."""

    status: int = 200
    body: bytes = b""
    delay: float = 0.0
    tls: SelfSignedCert | None = None
    port: int = 0
    requests: list[dict[str, str]] = field(default_factory=list)
    _server: http.server.ThreadingHTTPServer | None = None

    def start(self) -> FakeHttpServer:
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", 0))
                payload = self.rfile.read(length)
                owner.requests.append(
                    {
                        "path": self.path,
                        "authorization": self.headers.get("Authorization", ""),
                        "body": payload.decode(),
                    }
                )
                self._answer()

            def do_GET(self) -> None:
                owner.requests.append(
                    {
                        "path": self.path,
                        "authorization": self.headers.get("Authorization", ""),
                        "body": "",
                    }
                )
                self._answer()

            def _answer(self) -> None:
                if owner.delay:
                    threading.Event().wait(owner.delay)
                self.send_response(owner.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(owner.body)))
                self.end_headers()
                self.wfile.write(owner.body)

            def log_message(self, format: str, *args: object) -> None:
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        if self.tls is not None:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(self.tls.cert_file, self.tls.key_file)
            self._server.socket = context.wrap_socket(self._server.socket, server_side=True)
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()


def nzbget_version_body(version: str = "21.1") -> bytes:
    return json.dumps({"version": "1.1", "result": version, "id": 1}).encode()
