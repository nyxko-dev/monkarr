"""Single-admin authentication: Argon2id hashing, password policy, login throttling.

Security properties:
- the password is only ever stored as an Argon2id hash in the encrypted store;
- a login attempt always costs one hash verification (a dummy hash when the user
  name is wrong), so bad user and bad password are indistinguishable;
- failed attempts are throttled per client IP and globally (sliding window);
- messages and logs never contain a submitted user name or password.
"""

import asyncio
import hmac
import secrets
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config_store import ConfigStore
from app.validation import MAX_FIELD_LENGTH, has_control_chars

MIN_PASSWORD_LENGTH = 5  # R10.6 (ADR 0005)
MAX_PASSWORD_LENGTH = MAX_FIELD_LENGTH
FAILURE_WINDOW_SECONDS = 15 * 60.0
MAX_FAILURES_PER_IP = 5
MAX_FAILURES_GLOBAL = 30
MAX_TRACKED_IPS = 10_000
FAILURE_DELAY_SECONDS = 0.5
MAX_CONCURRENT_HASHES = 2

PasswordErrorCode = Literal[
    "password_mismatch",
    "password_too_short",
    "password_too_long",
    "password_invalid_characters",
    "password_unchanged",
    "current_password_incorrect",
]

_PASSWORD_MESSAGES: dict[PasswordErrorCode, str] = {
    "password_mismatch": "The new password and its confirmation do not match.",
    "password_too_short": f"The new password must be at least {MIN_PASSWORD_LENGTH} characters.",
    "password_too_long": f"The new password must be at most {MAX_PASSWORD_LENGTH} characters.",
    "password_invalid_characters": "The new password must not contain control characters.",
    "password_unchanged": "The new password must differ from the current one.",
    "current_password_incorrect": "The current password is incorrect.",
}


class PasswordPolicyError(Exception):
    """A password change refused for a stable reason (never echoes any password)."""

    def __init__(self, code: PasswordErrorCode) -> None:
        super().__init__(_PASSWORD_MESSAGES[code])
        self.code: PasswordErrorCode = code


class AdminPasswordMissingError(Exception):
    """First start without MONKARR_ADMIN_PASSWORD and no stored hash."""


def check_password_policy(password: str) -> None:
    """Length 5..300 and no control character. Raises PasswordPolicyError."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordPolicyError("password_too_short")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordPolicyError("password_too_long")
    if has_control_chars(password):
        raise PasswordPolicyError("password_invalid_characters")


class LoginThrottle:
    """Sliding-window counter of failed authentications, per IP and global."""

    def __init__(
        self,
        *,
        window_seconds: float = FAILURE_WINDOW_SECONDS,
        max_per_ip: int = MAX_FAILURES_PER_IP,
        max_global: int = MAX_FAILURES_GLOBAL,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._window = window_seconds
        self._max_per_ip = max_per_ip
        self._max_global = max_global
        self._clock = clock
        self._per_ip: dict[str, deque[float]] = {}
        self._global: deque[float] = deque()

    def _trim(self, failures: deque[float], now: float) -> None:
        while failures and now - failures[0] >= self._window:
            failures.popleft()

    def retry_after(self, ip: str) -> int | None:
        """Seconds to wait if this client may not try now, else None."""
        now = self._clock()
        waits: list[float] = []
        self._trim(self._global, now)
        if len(self._global) >= self._max_global:
            waits.append(self._global[0] + self._window - now)
        failures = self._per_ip.get(ip)
        if failures is not None:
            self._trim(failures, now)
            if not failures:
                del self._per_ip[ip]
            elif len(failures) >= self._max_per_ip:
                waits.append(failures[0] + self._window - now)
        if not waits:
            return None
        return max(1, int(max(waits)) + 1)

    def begin_attempt(self, ip: str) -> float:
        """Count an attempt *before* verifying it (parallel guesses cannot all slip through).

        Returns a stamp to give back to `forgive` / `clear` if the attempt turns out fine.
        """
        now = self._clock()
        if ip not in self._per_ip and len(self._per_ip) >= MAX_TRACKED_IPS:
            self._per_ip.pop(next(iter(self._per_ip)))  # bounded memory: drop the oldest entry
        self._per_ip.setdefault(ip, deque()).append(now)
        self._global.append(now)
        return now

    def forgive(self, ip: str, stamp: float) -> None:
        """Remove one counted attempt (it was not a failed authentication)."""
        failures = self._per_ip.get(ip)
        if failures is not None and stamp in failures:
            failures.remove(stamp)
            if not failures:
                del self._per_ip[ip]
        if stamp in self._global:
            self._global.remove(stamp)

    def clear(self, ip: str, stamp: float) -> None:
        """Successful authentication: forget this attempt and the IP's earlier failures."""
        self.forgive(ip, stamp)
        self._per_ip.pop(ip, None)


@dataclass(frozen=True)
class AuthPolicy:
    """Tunable authentication parameters (defaults are the production values)."""

    failure_delay: float = FAILURE_DELAY_SECONDS
    window_seconds: float = FAILURE_WINDOW_SECONDS
    max_failures_per_ip: int = MAX_FAILURES_PER_IP
    max_failures_global: int = MAX_FAILURES_GLOBAL


class AuthService:
    """The single admin account: verification, first-start bootstrap, password change."""

    def __init__(
        self,
        store: ConfigStore,
        username: str,
        password_hash: str,
        hasher: PasswordHasher,
    ) -> None:
        self._store = store
        self._username = username
        self._hash = password_hash
        self._hasher = hasher
        # Verified when the user name is wrong, to keep the cost of a failure constant.
        self._dummy_hash = hasher.hash(secrets.token_urlsafe(24))
        self._slots = asyncio.Semaphore(MAX_CONCURRENT_HASHES)
        self._change_lock = asyncio.Lock()

    @classmethod
    def bootstrap(
        cls,
        store: ConfigStore,
        username: str,
        initial_password: str | None,
        hasher: PasswordHasher,
    ) -> AuthService:
        """Load the stored hash, or create it from the initial password (first start only).

        Once a hash is stored the environment password is ignored: changing it later
        has no effect (use the password change route).
        """
        stored = store.load_admin_hash()
        if stored is None:
            if not initial_password:
                raise AdminPasswordMissingError(
                    "MONKARR_ADMIN_PASSWORD must be set for the first start "
                    "(no admin password is stored yet)"
                )
            try:
                check_password_policy(initial_password)
            except PasswordPolicyError:
                raise AdminPasswordMissingError(
                    "MONKARR_ADMIN_PASSWORD must be "
                    f"{MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters "
                    "without control characters"
                ) from None
            stored = hasher.hash(initial_password)
            store.save_admin_hash(stored, username)
        return cls(store, username, stored, hasher)

    @property
    def username(self) -> str:
        return self._username

    async def _verify(self, password_hash: str, password: str) -> bool:
        def work() -> bool:
            try:
                return self._hasher.verify(password_hash, password)
            except VerificationError, InvalidHashError:
                return False

        async with self._slots:
            return await asyncio.to_thread(work)

    async def verify_login(self, username: str, password: str) -> bool:
        """True only if both the user name and the password match.

        Exactly one hash verification happens in every case (dummy hash for an
        unknown user), whatever the outcome.
        """
        user_ok = hmac.compare_digest(username.encode("utf-8"), self._username.encode("utf-8"))
        verified_hash = self._hash if user_ok else self._dummy_hash
        password_ok = await self._verify(verified_hash, password)
        if user_ok and password_ok:
            await self._rehash_if_needed(password, verified_hash)
            return True
        return False

    async def verify_current_password(self, password: str) -> bool:
        return await self._verify(self._hash, password)

    async def change_password(self, current: str, new: str, confirmation: str) -> None:
        """Validate and apply a password change. Raises PasswordPolicyError.

        Order: confirmation and policy (cheap), then the current password, then
        "must differ" (only meaningful once the current password is proven).
        """
        if not secrets.compare_digest(new.encode("utf-8"), confirmation.encode("utf-8")):
            raise PasswordPolicyError("password_mismatch")
        check_password_policy(new)
        async with self._change_lock:
            if not await self._verify(self._hash, current):
                raise PasswordPolicyError("current_password_incorrect")
            if secrets.compare_digest(new.encode("utf-8"), current.encode("utf-8")):
                raise PasswordPolicyError("password_unchanged")
            new_hash = await asyncio.to_thread(self._hasher.hash, new)
            self._store.save_admin_hash(new_hash)
            self._hash = new_hash

    async def _rehash_if_needed(self, password: str, verified_hash: str) -> None:
        """Upgrade the stored hash when the Argon2 parameters were strengthened.

        Skipped if the password was changed meanwhile (the hash we verified is stale).
        """
        if not self._hasher.check_needs_rehash(verified_hash):
            return
        new_hash = await asyncio.to_thread(self._hasher.hash, password)
        async with self._change_lock:
            if self._hash == verified_hash:
                self._store.save_admin_hash(new_hash, password_changed=False)
                self._hash = new_hash
