# 0004. Storage: one SQLite database, secrets encrypted one by one, configuration values refused rather than escaped

## Context

Monkarr stores settings with secrets (Usenet and NZBGet passwords), the admin account, RSS feeds with secret headers, and a persistent queue whose entries hold a reference password. The binary reads a `config.txt` with quoted values whose escape handling is not verified. The application runs as a single process.

## Decision

1. **One database**, `MONKARR_DATA_DIR/monkarr.db` (stdlib `sqlite3`, WAL, foreign keys on). File `0600` in a `0700` directory. One serialized connection; every write is a `BEGIN IMMEDIATE` transaction run off the event loop, so a failure rolls back and a reader never sees half an update. The schema is versioned with `PRAGMA user_version`: each migration runs in one transaction with its version bump; a database newer than the application is refused.
2. **Settings: one row per field**, `app_settings(section, key, value, is_secret, updated_at)`, `value` as JSON. Each secret can be encrypted on its own, every non-secret value stays readable with any SQLite tool, and a missing row reads as the model default, so adding a field needs no migration. `ConfigStore` (`load`, `save`, `update`, `public_view`, admin hash) hides the layout; the API sees `AppSettings`, `PublicSettings`, `SettingsUpdate`.
3. **Secrets**: the fields of `SECRET_FIELDS` (`usenet.password`, `nzbget.password`), feed header values and entry passwords are stored as the Fernet token of their value, with the mandatory key `MONKARR_SECRET_KEY` (never generated implicitly). A cleared secret has no row. Secrets are write-only: the API only says `configured`. The indexer API key is stored as its SHA-256 hash.
4. **Admin account**: table `admin_account` (single row): `username` (informational, the login name is `MONKARR_ADMIN_USERNAME`), Argon2id hash, `password_changed_at`, `created_at`. The hash is stored as is: a reversible encryption would only weaken it.
5. **Key check**: a canary (`app_meta.key_check`, the Fernet token of a fixed text) is created at the first start and verified at every start, so a wrong key fails clearly (`cannot decrypt the stored secrets: wrong MONKARR_SECRET_KEY or damaged data`) even when no secret is stored yet.
6. **`config.txt` values**: a value containing a double quote, a backslash or a control character is refused (no escaping), so no key can be injected.
7. **OCR** passes the image to Tesseract through standard input (no pytesseract, which writes temporary files).

## Consequence

One file to back up, `data/monkarr.db` (with its `-wal`/`-shm` files while running: stop the container for a file copy), plus `MONKARR_SECRET_KEY` kept separately; without the key the secrets are unreadable and must be entered again. Non-secret settings (hosts, ports, user names, categories) are readable in a copy of the file. A Usenet or NZBGet password containing `"` or `\` cannot be used as long as the binary's escape format is not verified. A forgotten admin password is reset by deleting the `admin_account` row (`docs/operations.md`).
