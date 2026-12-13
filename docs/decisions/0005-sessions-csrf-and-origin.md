# 0005. Server-side sessions, CSRF token and strict Origin policy

## Context

Monkarr has a single administrator and runs as one process behind `127.0.0.1`, a VPN or a reverse proxy. The API changes state (settings, secrets, queue) and starts a process that consumes a Usenet quota, so a hijacked or forged request is serious. The application can be reached over plain HTTP (local network, VPN) or HTTPS (proxy), so cookie and origin handling must work in both.

## Decision

- **Sessions are server-side and in memory** (one worker). The cookie holds a random token (`secrets.token_urlsafe(32)`) and nothing else: no signed or encrypted payload, so a session can be revoked instantly. The store is keyed by the SHA-256 of the token. A restart logs everyone out, which is acceptable for a single admin and avoids persisting session material.
- **Cookie**: `HttpOnly`, `SameSite=Strict`, `Path=/`, session cookie (no `Max-Age`). `Secure` follows `MONKARR_COOKIE_SECURE`: `auto` (default) sets it when the request scheme is https, so plain HTTP behind a VPN works and an HTTPS proxy that forwards the scheme gets the flag; `true` / `false` force it.
- **Lifetimes**: 2 hours of inactivity and 12 hours absolute (constants of `sessions.py`).
- **Rotation**: a new token at login (the replaced session is destroyed, no session fixation) and at password change, which also destroys every other session.
- **CSRF**: a per-session random token, given by login and `GET /api/auth/session`, required in `X-CSRF-Token` on every POST/PUT/PATCH/DELETE except login, compared in constant time. `SameSite=Strict` is defence in depth, not the only protection.
- **Origin policy**: on every unsafe request (login included) the `Origin` header must equal the request's own origin or an entry of `MONKARR_ALLOWED_ORIGINS`; without `Origin` the `Referer` is used; **with neither the request is refused**. Browsers always send `Origin` on non-GET requests, so a request with neither does not come from the UI; a scripted client can add the header. The allowed-origins list exists for a TLS-terminating proxy that does not forward the scheme or the host. The Newznab routes (`/newznab/*`) are outside this policy: they are authenticated by an API key (ADR 0012).
- **Login throttling**: one hash verification per attempt in all cases, a generic error, a fixed 0.5 s pause on failure, and a sliding 15-minute window with 5 failures per client IP and 30 globally (429 + `Retry-After`). The attempt is counted before it is verified, so parallel guesses cannot slip through.
- **Passwords**: Argon2id (argon2-cffi defaults), **5 to 300 characters**, no control character, for the initial `MONKARR_ADMIN_PASSWORD` and for a change. The minimum is low on purpose for a single-user tool meant for local or VPN access; the protection rests on the throttle and on not exposing the application. The initial password is read from the environment at the first start only and stored as a hash (ADR 0004); the plaintext is dropped from memory afterwards.

## Consequence

The global failure limit lets an attacker who can reach the application lock the administrator out for up to 15 minutes; accepted, because the application is not meant to be exposed to the Internet and the alternative is no protection against distributed guessing. Behind a reverse proxy the client IP is the proxy's unless uvicorn's `--forwarded-allow-ips` is configured, so the per-IP and global limits then coincide. A 5-character password is weak on its own: a longer one stays possible and recommended. Sessions are lost at each restart. Only one worker may run. A DNS-rebinding page cannot use the session (cookies are host-bound and `SameSite=Strict`), but the application does not restrict the `Host` header.
