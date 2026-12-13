"""HTTP application configuration read from the environment.

The encrypted-store key (`MONKARR_SECRET_KEY`) and the run settings are handled
by `config_store` and `runner`; this module covers the web layer: admin account,
cookie policy, allowed origins and the static directory. Errors are clear and
never echo secret values.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import SecretStr

from app.security import normalize_origin
from app.validation import check_field
from app.version import (
    DEFAULT_PYPROJECT,
    DEFAULT_VERSION,
    ENV_NZBMONKEY_VERSION,
    ENV_PYPROJECT,
    UNKNOWN_VERSION,
    parse_version,
    read_project_info,
)

ENV_ADMIN_USERNAME = "MONKARR_ADMIN_USERNAME"
ENV_ADMIN_PASSWORD = "MONKARR_ADMIN_PASSWORD"  # noqa: S105 - env var name
ENV_COOKIE_SECURE = "MONKARR_COOKIE_SECURE"
ENV_ALLOWED_ORIGINS = "MONKARR_ALLOWED_ORIGINS"
ENV_STATIC_DIR = "MONKARR_STATIC_DIR"
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_STATIC_DIR = "/app/static"

CookieSecureMode = Literal["auto", "true", "false"]
_COOKIE_MODES: tuple[CookieSecureMode, ...] = ("auto", "true", "false")


class ConfigError(Exception):
    """Invalid or missing web configuration. Messages never contain secret values."""


@dataclass(frozen=True)
class AppConfig:
    """Web-layer settings. `admin_password` is only used for the very first start."""

    admin_username: str = DEFAULT_ADMIN_USERNAME
    admin_password: SecretStr | None = field(default=None, repr=False)
    cookie_secure: CookieSecureMode = "auto"
    allowed_origins: frozenset[str] = frozenset()
    static_dir: Path = Path(DEFAULT_STATIC_DIR)
    app_version: str = DEFAULT_VERSION
    app_author: str | None = None
    nzbmonkey_version: str = UNKNOWN_VERSION

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> AppConfig:
        env = os.environ if environ is None else environ
        username = env.get(ENV_ADMIN_USERNAME, DEFAULT_ADMIN_USERNAME)
        try:
            check_field(username, ENV_ADMIN_USERNAME)
        except ValueError as error:
            raise ConfigError(str(error)) from None
        if not username.strip() or username != username.strip():
            raise ConfigError(f"{ENV_ADMIN_USERNAME} must not be empty or padded with spaces")

        mode = env.get(ENV_COOKIE_SECURE, "auto").strip().lower()
        if mode not in _COOKIE_MODES:
            raise ConfigError(f"{ENV_COOKIE_SECURE} must be one of: auto, true, false")

        origins: set[str] = set()
        for raw in env.get(ENV_ALLOWED_ORIGINS, "").split(","):
            if not raw.strip():
                continue
            origin = normalize_origin(raw.strip())
            if origin is None:
                raise ConfigError(
                    f"{ENV_ALLOWED_ORIGINS} must be a comma-separated list of "
                    "scheme://host[:port] origins"
                )
            origins.add(origin)

        try:
            project = read_project_info(Path(env.get(ENV_PYPROJECT) or DEFAULT_PYPROJECT))
            nzbmonkey_version = parse_version(
                env.get(ENV_NZBMONKEY_VERSION), UNKNOWN_VERSION, ENV_NZBMONKEY_VERSION
            )
        except ValueError as exc:
            raise ConfigError(str(exc)) from None

        password = env.get(ENV_ADMIN_PASSWORD)
        return cls(
            admin_username=username,
            admin_password=SecretStr(password) if password else None,
            cookie_secure=mode,
            allowed_origins=frozenset(origins),
            static_dir=Path(env.get(ENV_STATIC_DIR, DEFAULT_STATIC_DIR)),
            app_version=project.version,
            app_author=project.author,
            nzbmonkey_version=nzbmonkey_version,
        )
