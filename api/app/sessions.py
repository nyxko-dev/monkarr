"""Server-side sessions, held in memory (single process, one worker).

A session is identified by a random token carried in an HttpOnly cookie; only
the SHA-256 of the token is used as a key, so a memory dump of the store does
not reveal usable cookies. Sessions expire after an idle timeout and an
absolute lifetime, and are rotated (new token, same logical session) when the
privilege context changes. Restarting the process logs everyone out.
"""

import hashlib
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass

DEFAULT_IDLE_SECONDS = 24 * 3600.0
DEFAULT_ABSOLUTE_SECONDS = 24 * 3600.0
MAX_SESSIONS = 50


@dataclass
class Session:
    """One authenticated browser session."""

    token: str
    username: str
    csrf_token: str
    created_at: float
    last_seen: float


def _key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class SessionStore:
    """Creates, looks up, rotates and invalidates sessions."""

    def __init__(
        self,
        *,
        idle_seconds: float = DEFAULT_IDLE_SECONDS,
        absolute_seconds: float = DEFAULT_ABSOLUTE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._idle = idle_seconds
        self._absolute = absolute_seconds
        self._clock = clock
        self._sessions: dict[str, Session] = {}

    def create(self, username: str) -> Session:
        """Start a brand-new session (fresh token and CSRF token)."""
        self.purge()
        while len(self._sessions) >= MAX_SESSIONS:  # single admin: evict the least recently used
            oldest = min(self._sessions.values(), key=lambda s: s.last_seen)
            self._sessions.pop(_key(oldest.token), None)
        now = self._clock()
        session = Session(
            token=secrets.token_urlsafe(32),
            username=username,
            csrf_token=secrets.token_urlsafe(32),
            created_at=now,
            last_seen=now,
        )
        self._sessions[_key(session.token)] = session
        return session

    def get(self, token: str | None) -> Session | None:
        """Return the live session for a cookie token and refresh its idle timer."""
        if not token:
            return None
        key = _key(token)
        session = self._sessions.get(key)
        if session is None:
            return None
        now = self._clock()
        if self._expired(session, now):
            self._sessions.pop(key, None)
            return None
        session.last_seen = now
        return session

    def rotate(self, session: Session) -> Session:
        """Give a session a new token and CSRF token; keep the absolute lifetime."""
        self._sessions.pop(_key(session.token), None)
        rotated = Session(
            token=secrets.token_urlsafe(32),
            username=session.username,
            csrf_token=secrets.token_urlsafe(32),
            created_at=session.created_at,
            last_seen=self._clock(),
        )
        self._sessions[_key(rotated.token)] = rotated
        return rotated

    def remaining_seconds(self, session: Session) -> int:
        """Whole seconds left before the absolute lifetime ends: the cookie's Max-Age.

        The browser then drops the cookie when the server would refuse it anyway; a rotated
        session keeps its creation time, so its cookie keeps the same end.
        """
        left = self._absolute - (self._clock() - session.created_at)
        return max(0, int(left))

    def destroy(self, token: str | None) -> None:
        if token:
            self._sessions.pop(_key(token), None)

    def destroy_others(self, keep: Session) -> int:
        """Invalidate every session except `keep`; return how many were removed."""
        keep_key = _key(keep.token)
        others = [key for key in self._sessions if key != keep_key]
        for key in others:
            del self._sessions[key]
        return len(others)

    def purge(self) -> None:
        now = self._clock()
        for key in [k for k, s in self._sessions.items() if self._expired(s, now)]:
            del self._sessions[key]

    def _expired(self, session: Session, now: float) -> bool:
        return now - session.last_seen > self._idle or now - session.created_at > self._absolute

    def __len__(self) -> int:
        return len(self._sessions)
