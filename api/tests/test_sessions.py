"""Session store: expiry, rotation, invalidation (injected clock)."""

import pytest

from app.sessions import (
    DEFAULT_ABSOLUTE_SECONDS,
    DEFAULT_IDLE_SECONDS,
    MAX_SESSIONS,
    SessionStore,
)
from tests.api_support import FakeClock

IDLE = 100.0
ABSOLUTE = 1000.0


@pytest.fixture
def store(clock: FakeClock) -> SessionStore:
    return SessionStore(idle_seconds=IDLE, absolute_seconds=ABSOLUTE, clock=clock)


def test_session_tokens_and_csrf_tokens_are_random_and_distinct(store: SessionStore) -> None:
    first, second = store.create("u"), store.create("u")
    assert len({first.token, second.token, first.csrf_token, second.csrf_token}) == 4
    assert len(first.token) >= 43  # token_urlsafe(32)


def test_valid_session_is_found(store: SessionStore) -> None:
    session = store.create("u")
    assert store.get(session.token) is session


def test_unknown_or_empty_token_is_not_found(store: SessionStore) -> None:
    assert store.get("nope") is None
    assert store.get("") is None
    assert store.get(None) is None


def test_session_expires_after_the_idle_timeout(store: SessionStore, clock: FakeClock) -> None:
    session = store.create("u")
    clock.advance(IDLE + 1)
    assert store.get(session.token) is None


def test_activity_refreshes_the_idle_timer(store: SessionStore, clock: FakeClock) -> None:
    session = store.create("u")
    for _ in range(3):
        clock.advance(IDLE - 1)
        assert store.get(session.token) is session


def test_session_expires_after_the_absolute_lifetime_despite_activity(
    store: SessionStore, clock: FakeClock
) -> None:
    session = store.create("u")
    for _ in range(int(ABSOLUTE // (IDLE - 1))):
        clock.advance(IDLE - 1)
        store.get(session.token)
    clock.advance(IDLE - 1)
    assert store.get(session.token) is None


def test_rotation_changes_tokens_but_keeps_the_creation_time(
    store: SessionStore, clock: FakeClock
) -> None:
    session = store.create("u")
    clock.advance(10)
    rotated = store.rotate(session)
    assert rotated.token != session.token
    assert rotated.csrf_token != session.csrf_token
    assert rotated.created_at == session.created_at
    assert store.get(session.token) is None
    assert store.get(rotated.token) is rotated


def test_destroy_invalidates_the_session(store: SessionStore) -> None:
    session = store.create("u")
    store.destroy(session.token)
    assert store.get(session.token) is None


def test_destroy_others_keeps_only_the_given_session(store: SessionStore) -> None:
    keep, other1, other2 = store.create("u"), store.create("u"), store.create("u")
    assert store.destroy_others(keep) == 2
    assert store.get(keep.token) is keep
    assert store.get(other1.token) is None
    assert store.get(other2.token) is None


def test_number_of_sessions_is_bounded(store: SessionStore, clock: FakeClock) -> None:
    first = store.create("u")
    for _ in range(MAX_SESSIONS):
        clock.advance(0.001)
        store.create("u")
    assert len(store) <= MAX_SESSIONS
    assert store.get(first.token) is None  # the least recently used one was evicted


def test_tokens_are_not_kept_in_clear_as_keys(store: SessionStore) -> None:
    session = store.create("u")
    assert session.token not in store._sessions


def test_a_session_lasts_24_hours_by_default() -> None:
    assert (DEFAULT_IDLE_SECONDS, DEFAULT_ABSOLUTE_SECONDS) == (24 * 3600.0, 24 * 3600.0)


def test_a_new_session_has_its_whole_lifetime_left(store: SessionStore) -> None:
    assert store.remaining_seconds(store.create("u")) == int(ABSOLUTE)


def test_the_time_left_counts_from_the_creation(store: SessionStore, clock: FakeClock) -> None:
    session = store.create("u")
    clock.advance(250.5)
    assert store.remaining_seconds(session) == int(ABSOLUTE - 250.5)


def test_a_rotated_session_keeps_the_same_end(store: SessionStore, clock: FakeClock) -> None:
    session = store.create("u")
    clock.advance(300)
    assert store.remaining_seconds(store.rotate(session)) == int(ABSOLUTE - 300)


def test_the_time_left_is_never_negative(store: SessionStore, clock: FakeClock) -> None:
    session = store.create("u")
    clock.advance(ABSOLUTE + 50)
    assert store.remaining_seconds(session) == 0
