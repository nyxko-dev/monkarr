# 0006. Web layer: own NNTP client, httpx2, streamed uploads, CSP, no OpenAPI

## Context

The HTTP API, the connection tests and the static serving must respect the privacy rules of the project: nothing user-provided written to disk, no user content in logs, no server text echoed. Several defaults of the framework or of the standard library do not.

## Decision

- **NNTP test**: a small client over `asyncio` streams (TCP, TLS with verification, greeting, `AUTHINFO`, `QUIT`). `nntplib` is gone from Python 3.13 and only a handshake is needed. Only the 3-digit reply code is read; the text of a server reply is discarded, so a banner can never reach the response.
- **HTTP client**: `httpx2` (the successor of `httpx`, which Starlette's `TestClient` prefers) for NZBGet and the RSS feeds, without environment proxy settings, with response caps; the NZBGet calls follow no redirect and their answers are never returned as is.
- **Image upload**: Starlette's multipart parser writes parts above 1 MB to a temporary file, which breaks the "never on disk" rule (R9.2). The upload is read with `python-multipart`'s streaming parser into memory with a hard cap, after a global body limit in the middleware.
- **Middleware**: pure ASGI rather than `BaseHTTPMiddleware`, so responses are not buffered and disconnects propagate. It also owns the access log (route template only) and the generic 500, because an exception handler registered for `Exception` runs outside user middleware and would lose the security headers.
- **CSP**: one constant in `security.py`. `script-src` allows `'unsafe-inline'` because a Next.js static export embeds inline bootstrap scripts and nonces are impossible on static files; `style-src` is `'self'` only (ADR 0007).
- **OpenAPI and the interactive docs are disabled**: they would be unauthenticated and the API is only consumed by the bundled UI (and the Newznab routes by Prowlarr, Sonarr and Radarr).
- **uvicorn** without the `standard` extra (pure Python), started with `--no-access-log` (its access log prints raw paths and query strings) and `--timeout-graceful-shutdown`.
- **Connection tests use the saved settings** only: testing unsaved form values would need a second code path for the secrets.

## Consequence

The UI saves the settings before testing them. The `404.html` of the export is served with status 404 for any unknown non-API path. A CSP change is a one-line change but must be checked against the built export. `httpx2` and `python-multipart` are runtime dependencies.
