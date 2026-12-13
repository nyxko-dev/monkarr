"""Indexer API key: generated once, shown once, stored as a SHA-256 hash only."""

import hashlib
import hmac
import secrets
from dataclasses import dataclass

from app.config_store import ConfigStore

MAX_KEY_LENGTH = 200


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def key_matches(candidate: str | None, stored_hash: str | None) -> bool:
    """Constant-time comparison of the hash of `candidate` with the stored hash."""
    usable = bool(candidate) and len(candidate or "") <= MAX_KEY_LENGTH and stored_hash is not None
    digest = hash_api_key(candidate or "") if usable else "0" * 64
    reference = stored_hash if usable and stored_hash else "1" * 64
    return hmac.compare_digest(digest.encode("ascii"), reference.encode("ascii")) and usable


@dataclass
class ApiKeyService:
    store: ConfigStore

    def rotate(self) -> str:
        """Create a new key (the previous one stops working) and return it, once."""
        key = secrets.token_urlsafe(32)
        digest = hash_api_key(key)
        self.store.modify(
            lambda s: s.model_copy(
                update={"indexer": s.indexer.model_copy(update={"api_key_hash": digest})}
            )
        )
        return key

    def verify_api_key(self, candidate: str | None) -> bool:
        """True when `candidate` is the current key (False when none is configured)."""
        return key_matches(candidate, self.store.load().indexer.api_key_hash)
