"""Origin policy and security header constants."""

import pytest

from app.security import (
    CONTENT_SECURITY_POLICY,
    normalize_origin,
    origin_allowed,
    request_origin,
)

OWN = "https://monkarr.example.invalid"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("http://Example.INVALID", "http://example.invalid"),
        ("https://example.invalid:443", "https://example.invalid"),
        ("http://example.invalid:80/", "http://example.invalid"),
        ("http://example.invalid:8787", "http://example.invalid:8787"),
        ("http://[::1]:8787", "http://[::1]:8787"),
    ],
)
def test_origin_is_normalized(raw: str, expected: str) -> None:
    assert normalize_origin(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "null",
        "",
        "ftp://example.invalid",
        "http://example.invalid/path",
        "http://user@example.invalid",
        "http://example.invalid?x=1",
        "http://example.invalid:notaport",
    ],
)
def test_invalid_origins_are_refused(raw: str) -> None:
    assert normalize_origin(raw) is None


def test_request_origin_combines_scheme_and_host_header() -> None:
    assert request_origin("https", "monkarr.example.invalid") == OWN
    assert request_origin("http", None) is None


def test_matching_origin_is_allowed() -> None:
    assert origin_allowed(origin=OWN, referer=None, own_origin=OWN, extra_origins=frozenset())


@pytest.mark.parametrize(
    "origin",
    [
        "https://evil.example.invalid",
        "http://monkarr.example.invalid",
        "https://monkarr.example.invalid:8443",
        "null",
        "https://monkarr.example.invalid.evil.invalid",
    ],
)
def test_other_origin_is_refused(origin: str) -> None:
    assert not origin_allowed(
        origin=origin, referer=None, own_origin=OWN, extra_origins=frozenset()
    )


def test_extra_origin_is_allowed() -> None:
    extra = frozenset({"https://proxy.example.invalid"})
    assert origin_allowed(
        origin="https://proxy.example.invalid", referer=None, own_origin=OWN, extra_origins=extra
    )


def test_referer_is_used_only_when_origin_is_absent() -> None:
    assert origin_allowed(
        origin=None, referer=f"{OWN}/login", own_origin=OWN, extra_origins=frozenset()
    )
    assert not origin_allowed(
        origin="https://evil.example.invalid",
        referer=f"{OWN}/login",
        own_origin=OWN,
        extra_origins=frozenset(),
    )


def test_foreign_referer_is_refused() -> None:
    assert not origin_allowed(
        origin=None,
        referer="https://evil.example.invalid/x",
        own_origin=OWN,
        extra_origins=frozenset(),
    )


def test_request_without_origin_nor_referer_is_refused() -> None:
    assert not origin_allowed(origin=None, referer=None, own_origin=OWN, extra_origins=frozenset())


def test_csp_has_the_mandatory_directives() -> None:
    directives = set(CONTENT_SECURITY_POLICY.split("; "))
    assert {
        "default-src 'self'",
        "frame-ancestors 'none'",
        "base-uri 'none'",
        "form-action 'self'",
    } <= directives


def test_csp_refuses_inline_styles() -> None:
    style = next(d for d in CONTENT_SECURITY_POLICY.split("; ") if d.startswith("style-src"))
    assert style == "style-src 'self'"
