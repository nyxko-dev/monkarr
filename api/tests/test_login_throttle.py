"""Sliding-window throttle of failed authentications."""

import pytest

from app.auth import LoginThrottle
from tests.api_support import FakeClock

WINDOW = 900.0


@pytest.fixture
def throttle(clock: FakeClock) -> LoginThrottle:
    return LoginThrottle(window_seconds=WINDOW, max_per_ip=3, max_global=5, clock=clock)


def test_fresh_client_is_not_blocked(throttle: LoginThrottle) -> None:
    assert throttle.retry_after("1.1.1.1") is None


def test_ip_is_blocked_after_too_many_failures(throttle: LoginThrottle) -> None:
    for _ in range(3):
        throttle.begin_attempt("1.1.1.1")
    wait = throttle.retry_after("1.1.1.1")
    assert wait is not None
    assert 1 <= wait <= WINDOW + 1


def test_other_ip_is_not_blocked_by_a_single_ip_limit(throttle: LoginThrottle) -> None:
    for _ in range(3):
        throttle.begin_attempt("1.1.1.1")
    assert throttle.retry_after("2.2.2.2") is None


def test_global_limit_blocks_every_ip(throttle: LoginThrottle) -> None:
    for index in range(5):
        throttle.begin_attempt(f"10.0.0.{index}")
    assert throttle.retry_after("9.9.9.9") is not None


def test_block_ends_when_the_window_has_elapsed(throttle: LoginThrottle, clock: FakeClock) -> None:
    for _ in range(3):
        throttle.begin_attempt("1.1.1.1")
    clock.advance(WINDOW + 1)
    assert throttle.retry_after("1.1.1.1") is None


def test_retry_after_shrinks_as_time_passes(throttle: LoginThrottle, clock: FakeClock) -> None:
    for _ in range(3):
        throttle.begin_attempt("1.1.1.1")
    first = throttle.retry_after("1.1.1.1")
    clock.advance(300)
    second = throttle.retry_after("1.1.1.1")
    assert first is not None
    assert second is not None
    assert second < first


def test_success_clears_the_ip_failures(throttle: LoginThrottle) -> None:
    throttle.begin_attempt("1.1.1.1")
    throttle.begin_attempt("1.1.1.1")
    stamp = throttle.begin_attempt("1.1.1.1")
    throttle.clear("1.1.1.1", stamp)
    assert throttle.retry_after("1.1.1.1") is None


def test_forgiven_attempt_does_not_count(throttle: LoginThrottle, clock: FakeClock) -> None:
    for _ in range(3):
        clock.advance(1)
        stamp = throttle.begin_attempt("1.1.1.1")
        throttle.forgive("1.1.1.1", stamp)
    assert throttle.retry_after("1.1.1.1") is None
