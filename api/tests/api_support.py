"""Fixtures for the HTTP API tests: app factory, TestClient, login helpers.

Everything is synthetic: fictitious credentials, `.invalid` hosts, a fake
nzb-monkey-go binary (see tests/conftest.py), no real network.
"""

import contextlib
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.auth import AuthPolicy
from app.config_store import ConfigStore
from app.db import Database
from app.main import create_app
from app.services import ServiceOptions
from app.settings_models import AppSettings

ADMIN_USER = "admin-fictif"
ADMIN_PASSWORD = "admin-pass-fictif-123"
ORIGIN = "http://testserver"
CSRF_HEADER = "X-CSRF-Token"
SESSION_COOKIE = "monkarr_session"


class FakeClock:
    """Injectable monotonic clock."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def secret_key() -> str:
    return Fernet.generate_key().decode()


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def static_dir(tmp_path: Path) -> Path:
    return tmp_path / "static"


@pytest.fixture
def fast_hasher() -> PasswordHasher:
    """Argon2id with minimal cost: only the speed differs from production."""
    return PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def app_env(
    secret_key: str, data_dir: Path, static_dir: Path, fake_binary: object, run_tmp_dir: Path
) -> dict[str, str]:
    from tests.conftest import FakeBinary

    assert isinstance(fake_binary, FakeBinary)
    return {
        "MONKARR_SECRET_KEY": secret_key,
        "MONKARR_DATA_DIR": str(data_dir),
        "MONKARR_ADMIN_USERNAME": ADMIN_USER,
        "MONKARR_ADMIN_PASSWORD": ADMIN_PASSWORD,
        "MONKARR_NZBMONKEY_BIN": str(fake_binary.path),
        "MONKARR_TMP_DIR": str(run_tmp_dir),
        "MONKARR_STATIC_DIR": str(static_dir),
    }


@pytest.fixture
def service_options(fast_hasher: PasswordHasher, clock: FakeClock) -> ServiceOptions:
    return ServiceOptions(
        clock=clock,
        hasher=fast_hasher,
        auth_policy=AuthPolicy(failure_delay=0.0),
    )


@pytest.fixture
def client_factory(
    app_env: dict[str, str], service_options: ServiceOptions
) -> Iterator[Callable[..., TestClient]]:
    """Build started clients; env/options overrides per call. All are closed at teardown."""
    with contextlib.ExitStack() as stack:

        def make(
            env: dict[str, str] | None = None,
            options: ServiceOptions | None = None,
            base_url: str = ORIGIN,
            origin: str | None = ORIGIN,
        ) -> TestClient:
            app = create_app({**app_env, **(env or {})}, options or service_options)
            headers = {"Origin": origin} if origin else {}
            client = TestClient(app, base_url=base_url, headers=headers)
            return stack.enter_context(client)

        yield make


@pytest.fixture
def client(client_factory: Callable[..., TestClient]) -> TestClient:
    return client_factory()


def login(client: TestClient, password: str = ADMIN_PASSWORD, username: str = ADMIN_USER) -> str:
    """Log in and return the CSRF token."""
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    token = response.json()["csrf_token"]
    assert isinstance(token, str)
    return token


@pytest.fixture
def csrf(client: TestClient) -> dict[str, str]:
    """Log the default client in; returns the CSRF header to add to unsafe requests."""
    return {CSRF_HEADER: login(client)}


@pytest.fixture
def stored_settings(settings: AppSettings, data_dir: Path, secret_key: str) -> AppSettings:
    """Write complete settings (fictitious provider) into the encrypted store."""
    ConfigStore(data_dir, secret_key).save(settings)
    return settings


def use_cookie(client: TestClient, token: str) -> None:
    """Replace the whole cookie jar by a single session cookie (e.g. a stale or stolen copy)."""
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE, token)


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    """A fresh migrated `monkarr.db` in a temporary directory."""
    db = Database.open(tmp_path / "dbdata")
    yield db
    db.close()
