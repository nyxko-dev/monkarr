"""Persistence of the settings and of the admin account in `monkarr.db` (ADR 0004).

Settings are stored one row per field in `app_settings(section, key, value, is_secret)`:
non-secret values are readable JSON, every secret (`SECRET_FIELDS`) is encrypted on its own
with Fernet using the key from `MONKARR_SECRET_KEY`. The admin password is only ever stored
as an Argon2id hash (`admin_account`), never in a reversible form. A canary row encrypted
with the key makes a wrong key fail clearly even when no secret is stored yet.

The key is mandatory and never generated implicitly (a new key at each start would make the
stored secrets unreadable). Nothing here logs or raises a message containing a secret.

Generate a key once with:
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""

import json
import os
import sqlite3
import threading
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.db import DB_FILENAME, Database, StorageError
from app.parse_settings import migrate_saved_fields
from app.secret_box import SecretBox, SecretBoxError
from app.settings_models import (
    SECRET_FIELDS,
    AppSettings,
    PublicSettings,
    SettingsUpdate,
    apply_update,
    dump_for_storage,
    to_public,
)
from app.timefmt import to_iso

ENV_SECRET_KEY = "MONKARR_SECRET_KEY"  # noqa: S105 - env var name
ENV_DATA_DIR = "MONKARR_DATA_DIR"
DEFAULT_DATA_DIR = "/data"
KEY_CHECK_NAME = "key_check"
KEY_CHECK_PLAIN = "monkarr"


class ConfigStoreError(Exception):
    """Base error of the store; messages never contain secrets."""


class SecretKeyMissingError(ConfigStoreError):
    """MONKARR_SECRET_KEY is not set (or empty)."""


class SecretKeyInvalidError(ConfigStoreError):
    """MONKARR_SECRET_KEY is not a valid Fernet key."""


class ConfigUnreadableError(ConfigStoreError):
    """The stored secrets cannot be decrypted: wrong key or tampered data."""


class ConfigCorruptError(ConfigStoreError):
    """The stored settings are malformed or no longer valid."""


def build_fernet(secret_key: str | None) -> Fernet:
    """Build the cipher from the configured key, failing clearly if unusable."""
    if secret_key is None or not secret_key.strip():
        raise SecretKeyMissingError(
            f"{ENV_SECRET_KEY} is not set: generate a key and set it in the environment"
        )
    try:
        return Fernet(secret_key.strip().encode("ascii"))
    except ValueError, UnicodeEncodeError:
        raise SecretKeyInvalidError(
            f"{ENV_SECRET_KEY} is not a valid Fernet key (32 url-safe base64-encoded bytes)"
        ) from None


def _now() -> str:
    return to_iso(datetime.now(UTC))


_WRONG_KEY = "cannot decrypt the stored secrets: wrong MONKARR_SECRET_KEY or damaged data"


class ConfigStore:
    """Reads and writes settings and the admin hash in the SQLite database.

    The database is opened lazily (so building a store never touches the disk) unless one is
    injected; `database` exposes it for the other services (feeds, items).
    """

    def __init__(
        self, data_dir: Path, secret_key: str | None, database: Database | None = None
    ) -> None:
        self._path = data_dir / DB_FILENAME
        self._fernet = build_fernet(secret_key)
        self._box = SecretBox(self._fernet)
        self._db = database
        self._owns_db = database is None
        self._ready = False
        self._lock = threading.RLock()

    @classmethod
    def from_env(
        cls, environ: Mapping[str, str] | None = None, database: Database | None = None
    ) -> ConfigStore:
        env = os.environ if environ is None else environ
        return cls(Path(env.get(ENV_DATA_DIR, DEFAULT_DATA_DIR)), env.get(ENV_SECRET_KEY), database)

    @property
    def path(self) -> Path:
        """The database file (`monkarr.db`)."""
        return self._path

    @property
    def box(self) -> SecretBox:
        """Cipher for the other secrets stored in the database (same key)."""
        return self._box

    @property
    def database(self) -> Database:
        """The database, opened, migrated and key-checked on first use."""
        with self._lock:
            if self._db is None:
                try:
                    self._db = Database(self._path)
                except StorageError as error:
                    raise ConfigStoreError(str(error)) from None
            if not self._ready:
                self._prepare(self._db)
                self._ready = True
            return self._db

    def close(self) -> None:
        with self._lock:
            if self._db is not None and self._owns_db:
                self._db.close()
                self._db = None
                self._ready = False

    # --- settings -------------------------------------------------------------------------

    def load(self) -> AppSettings:
        """Return the stored settings (defaults for what is missing)."""
        with self._lock:
            return self._guard(lambda conn: self._load(conn))

    def public_view(self) -> PublicSettings:
        """Settings as the API may expose them: secrets reduced to `configured`."""
        return to_public(self.load())

    def save(self, settings: AppSettings) -> None:
        with self._lock:
            self._guard(lambda conn: self._store(conn, settings))

    def update(self, update: SettingsUpdate) -> AppSettings:
        """Apply a partial update (write-only secret semantics) and persist it atomically."""

        def work(conn: sqlite3.Connection) -> AppSettings:
            updated = apply_update(self._load(conn), update)
            self._store(conn, updated)
            return updated

        with self._lock:
            return self._guard(work)

    def modify(self, change: Callable[[AppSettings], AppSettings]) -> AppSettings:
        """Read-modify-write in one transaction (for values the update model does not carry)."""

        def work(conn: sqlite3.Connection) -> AppSettings:
            changed = change(self._load(conn))
            self._store(conn, changed)
            return changed

        with self._lock:
            return self._guard(work)

    # --- admin account --------------------------------------------------------------------

    def load_admin_hash(self) -> str | None:
        """Return the stored Argon2id hash, or None before the first start."""
        with self._lock:

            def work(conn: sqlite3.Connection) -> str | None:
                row = conn.execute(
                    "SELECT argon2id_hash FROM admin_account WHERE id = 1"
                ).fetchone()
                if row is None:
                    return None
                value = row["argon2id_hash"]
                if not isinstance(value, str) or not value:
                    raise ConfigCorruptError("the stored admin credentials are malformed")
                return value

            return self._guard(work)

    def save_admin_hash(
        self, password_hash: str, username: str | None = None, *, password_changed: bool = True
    ) -> None:
        """Persist the admin password hash (never the password).

        `username` is informational (the login name is `MONKARR_ADMIN_USERNAME`) and only
        recorded when given; `password_changed=False` is for a silent re-hash with stronger
        parameters (the change date stays).
        """
        now = _now()

        def work(conn: sqlite3.Connection) -> None:
            conn.execute(
                "INSERT INTO admin_account (id, username, argon2id_hash, password_changed_at,"
                " created_at) VALUES (1, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET"
                " argon2id_hash = excluded.argon2id_hash,"
                " username = COALESCE(?, admin_account.username),"
                " password_changed_at = CASE WHEN ? THEN excluded.password_changed_at"
                " ELSE admin_account.password_changed_at END",
                (username, password_hash, now, now, username, int(password_changed)),
            )

        with self._lock:
            self._guard(work)

    # --- internals ------------------------------------------------------------------------

    def _guard[T](self, work: Callable[[sqlite3.Connection], T]) -> T:
        """Run `work` in a transaction, translating storage and decryption failures."""
        database = self.database
        try:
            with database.transaction() as conn:
                return work(conn)
        except StorageError as error:
            raise ConfigStoreError(str(error)) from None
        except SecretBoxError:
            raise ConfigUnreadableError(_WRONG_KEY) from None

    def _load(self, conn: sqlite3.Connection) -> AppSettings:
        data: dict[str, dict[str, Any]] = {}
        for row in conn.execute("SELECT section, key, value, is_secret FROM app_settings"):
            try:
                text = self._box.open(row["value"]) if row["is_secret"] else row["value"]
                value = json.loads(text)
            except ValueError:
                raise ConfigCorruptError("the stored settings are malformed") from None
            data.setdefault(row["section"], {})[row["key"]] = value
        fields = data.get("labels", {}).get("fields")
        if isinstance(fields, dict):
            data["labels"]["fields"] = migrate_saved_fields(fields)
        try:
            return AppSettings.model_validate(data)
        except ValidationError:
            raise ConfigCorruptError("the stored settings are malformed") from None

    def _store(self, conn: sqlite3.Connection, settings: AppSettings) -> None:
        now = _now()
        dumped = dump_for_storage(settings)
        for section, fields in dumped.items():
            for key, value in fields.items():
                if (section, key) in SECRET_FIELDS:
                    if value is None:
                        conn.execute(
                            "DELETE FROM app_settings WHERE section = ? AND key = ?", (section, key)
                        )
                        continue
                    stored, secret = self._box.seal(json.dumps(value)), 1
                else:
                    stored, secret = json.dumps(value), 0
                conn.execute(
                    "INSERT INTO app_settings (section, key, value, is_secret, updated_at)"
                    " VALUES (?, ?, ?, ?, ?) ON CONFLICT(section, key) DO UPDATE SET"
                    " value = excluded.value, is_secret = excluded.is_secret,"
                    " updated_at = excluded.updated_at",
                    (section, key, stored, secret, now),
                )

    def _prepare(self, database: Database) -> None:
        """Verify (or create, on the first start) the key canary."""
        try:
            with database.transaction() as conn:
                self._check_key(conn)
        except StorageError as error:
            raise ConfigStoreError(str(error)) from None
        except SecretBoxError:
            raise ConfigUnreadableError(_WRONG_KEY) from None

    def _check_key(self, conn: sqlite3.Connection) -> None:
        row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (KEY_CHECK_NAME,)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO app_meta (key, value) VALUES (?, ?)",
                (KEY_CHECK_NAME, self._box.seal(KEY_CHECK_PLAIN)),
            )
        elif self._box.open(row["value"]) != KEY_CHECK_PLAIN:
            raise SecretBoxError
