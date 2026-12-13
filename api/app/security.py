"""Security headers and the origin policy (pure functions, no framework state).

Everything that decides what the browser may do with a response lives here, in
one place, so the frontend step can adjust the Content-Security-Policy easily.
"""

from urllib.parse import urlsplit

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "frame-ancestors 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "object-src 'none'",
        # A Next.js static export embeds inline bootstrap scripts (`self.__next_f.push(...)`
        # flight data and the webpack runtime): without 'unsafe-inline' the exported pages
        # do not hydrate. Nonces are impossible on static files; per-build hashes would be
        # the only stricter option (ADR 0007).
        "script-src 'self' 'unsafe-inline'",
        # The export has no <style> element nor style attribute (React sets styles through
        # the CSSOM), so inline styles are refused (verified in Chromium, ADR 0007).
        "style-src 'self'",
        # `data:` / `blob:` for the pasted-screenshot preview (object URL) and small icons.
        "img-src 'self' data: blob:",
    ]
)
"""CSP sent on every response. Single source of truth (see docs/architecture.md)."""

PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
"""Features the app never uses. The clipboard is deliberately not restricted (paste)."""

SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"content-security-policy", CONTENT_SECURITY_POLICY.encode("ascii")),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
    (b"permissions-policy", PERMISSIONS_POLICY.encode("ascii")),
)

_DEFAULT_PORTS = {"http": 80, "https": 443}


def normalize_origin(value: str) -> str | None:
    """Return `scheme://host[:port]` lowercased without default port, or None if invalid.

    Only http(s) origins without path, query, fragment or credentials are accepted
    (a trailing slash is tolerated).
    """
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in _DEFAULT_PORTS or not parts.hostname:
        return None
    if parts.path not in ("", "/") or parts.query or parts.fragment or parts.username:
        return None
    host = parts.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    suffix = "" if port is None or port == _DEFAULT_PORTS[parts.scheme] else f":{port}"
    return f"{parts.scheme}://{host}{suffix}"


def request_origin(scheme: str, host_header: str | None) -> str | None:
    """The origin this server is addressed as (scheme from the connection, Host header)."""
    if not host_header:
        return None
    return normalize_origin(f"{scheme}://{host_header}")


def origin_allowed(
    *,
    origin: str | None,
    referer: str | None,
    own_origin: str | None,
    extra_origins: frozenset[str],
) -> bool:
    """Origin policy for an unsafe request (POST/PUT/PATCH/DELETE).

    - `Origin` present: it must be this server's origin or one of `extra_origins`
      (`null` and anything unparsable are refused).
    - `Origin` absent: the `Referer` origin is checked the same way.
    - Both absent: refused. Browsers always send `Origin` on non-GET requests, so a
      request without either is not a browser form/fetch of this application.
    """
    accepted = set(extra_origins)
    if own_origin is not None:
        accepted.add(own_origin)
    if origin is not None:
        normalized = normalize_origin(origin)
        return normalized is not None and normalized in accepted
    if referer is not None:
        parts = urlsplit(referer)
        if not parts.scheme or not parts.netloc:
            return False
        normalized = normalize_origin(f"{parts.scheme}://{parts.netloc}")
        return normalized is not None and normalized in accepted
    return False
