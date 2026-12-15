"""Login, session cookie, rate limiting, session lifecycle (HTTP level)."""

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from httpx2 import Response

from app.auth import AuthPolicy
from app.config_store import ConfigStore
from app.services import ServiceOptions
from tests.api_support import (
    ADMIN_PASSWORD,
    ADMIN_USER,
    CSRF_HEADER,
    ORIGIN,
    SESSION_COOKIE,
    FakeClock,
    login,
    use_cookie,
)
from tests.db_support import disk_bytes

IDLE = 24 * 3600
ABSOLUTE = 24 * 3600
Factory = Callable[..., TestClient]


def _bad_login(
    client: TestClient,
    username: str = ADMIN_USER,
    password: str = "wrong-pass-fictif",  # noqa: S107
) -> Response:
    return client.post("/api/auth/login", json={"username": username, "password": password})


def _set_cookie(response: Response) -> str:
    return str(response.headers["set-cookie"])


# --- login and cookie flags -------------------------------------------------------------


def test_login_returns_the_session_state_and_a_csrf_token(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    body = response.json()
    assert response.status_code == 200
    assert body["authenticated"] is True
    assert body["username"] == ADMIN_USER
    assert len(body["csrf_token"]) >= 43


def test_session_cookie_is_httponly_samesite_strict_with_root_path(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    cookie = _set_cookie(response)
    lowered = cookie.lower()
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    assert "httponly" in lowered
    assert "samesite=strict" in lowered
    assert "path=/" in lowered


def test_the_session_cookie_lasts_24_hours_after_login(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    assert "max-age=86400" in _set_cookie(response).lower()


def test_the_rotated_cookie_keeps_the_end_of_the_session(
    client: TestClient, clock: FakeClock
) -> None:
    csrf = login(client)
    clock.advance(3600)
    response = _change(client, csrf)
    assert "max-age=82800" in _set_cookie(response).lower()


def test_cookie_is_not_secure_over_plain_http_in_auto_mode(client: TestClient) -> None:
    response = client.post(
        "/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    assert "secure" not in _set_cookie(response).lower().replace("samesite", "")


def test_cookie_is_secure_over_https_in_auto_mode(client_factory: Factory) -> None:
    client = client_factory(base_url="https://testserver", origin="https://testserver")
    response = client.post(
        "/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    assert "; secure" in _set_cookie(response).lower()


def test_cookie_secure_true_forces_the_flag_over_http(client_factory: Factory) -> None:
    client = client_factory(env={"MONKARR_COOKIE_SECURE": "true"})
    response = client.post(
        "/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    assert "; secure" in _set_cookie(response).lower()


def test_cookie_secure_false_never_sets_the_flag_even_over_https(client_factory: Factory) -> None:
    client = client_factory(
        env={"MONKARR_COOKIE_SECURE": "false"},
        base_url="https://testserver",
        origin="https://testserver",
    )
    response = client.post(
        "/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    assert "; secure" not in _set_cookie(response).lower()


def test_login_rejects_unknown_fields_and_missing_fields(client: TestClient) -> None:
    assert client.post("/api/auth/login", json={"username": ADMIN_USER}).status_code == 422
    extra = {"username": ADMIN_USER, "password": ADMIN_PASSWORD, "role": "root"}
    assert client.post("/api/auth/login", json=extra).status_code == 422


# --- generic failure ----------------------------------------------------------------------


def test_bad_user_and_bad_password_give_identical_responses(client: TestClient) -> None:
    bad_user = _bad_login(client, username="someone-else", password=ADMIN_PASSWORD)
    bad_password = _bad_login(client)
    assert bad_user.status_code == bad_password.status_code == 401
    assert bad_user.json() == bad_password.json()
    assert dict(bad_user.headers).keys() == dict(bad_password.headers).keys()
    assert "set-cookie" not in bad_user.headers
    assert "set-cookie" not in bad_password.headers


def test_failure_message_does_not_reveal_which_part_was_wrong(client: TestClient) -> None:
    text = _bad_login(client).text.lower()
    assert "password" not in text.replace("user name or password", "")
    assert ADMIN_USER not in text


class _CountingHasher(PasswordHasher):
    def __init__(self) -> None:
        super().__init__(time_cost=1, memory_cost=8, parallelism=1)
        self.verifications = 0

    def verify(self, hash: str | bytes, password: str | bytes) -> Literal[True]:
        self.verifications += 1
        return super().verify(hash, password)


def test_every_login_attempt_costs_exactly_one_hash_verification(
    client_factory: Factory, service_options: ServiceOptions
) -> None:
    hasher = _CountingHasher()
    service_options.hasher = hasher
    client = client_factory(options=service_options)
    for username, password in [
        ("someone-else", ADMIN_PASSWORD),
        (ADMIN_USER, "wrong-pass-fictif"),
        (ADMIN_USER, ADMIN_PASSWORD),
    ]:
        before = hasher.verifications
        client.post("/api/auth/login", json={"username": username, "password": password})
        assert hasher.verifications == before + 1


def test_a_failed_login_is_delayed_by_a_fixed_pause(
    client_factory: Factory, service_options: ServiceOptions
) -> None:
    service_options.auth_policy = AuthPolicy(failure_delay=0.3)
    client = client_factory(options=service_options)
    started = time.perf_counter()
    _bad_login(client)
    assert time.perf_counter() - started >= 0.3


# --- rate limiting -----------------------------------------------------------------------


def test_sixth_failed_login_from_an_ip_gets_429_with_retry_after(client: TestClient) -> None:
    for _ in range(5):
        assert _bad_login(client).status_code == 401
    blocked = _bad_login(client)
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    assert blocked.json()["error"]["code"] == "too_many_attempts"


def test_correct_password_is_refused_while_the_ip_is_blocked(client: TestClient) -> None:
    for _ in range(5):
        _bad_login(client)
    response = client.post(
        "/api/auth/login", json={"username": ADMIN_USER, "password": ADMIN_PASSWORD}
    )
    assert response.status_code == 429


def test_login_works_again_once_the_window_has_passed(client: TestClient, clock: FakeClock) -> None:
    for _ in range(5):
        _bad_login(client)
    clock.advance(15 * 60 + 5)
    assert login(client)


def test_successful_login_resets_the_failure_count(client: TestClient) -> None:
    for _ in range(4):
        _bad_login(client)
    login(client)
    for _ in range(5):
        assert _bad_login(client).status_code == 401


def test_global_failure_limit_blocks_other_addresses(
    client_factory: Factory, service_options: ServiceOptions
) -> None:
    service_options.auth_policy = AuthPolicy(
        failure_delay=0.0, max_failures_per_ip=100, max_failures_global=4
    )
    client = client_factory(options=service_options)
    for index in range(4):
        other = TestClient(
            client.app, base_url=ORIGIN, headers={"Origin": ORIGIN}, client=(f"10.0.0.{index}", 1)
        )
        assert _bad_login(other).status_code == 401
    assert _bad_login(client).status_code == 429


# --- session lifecycle ---------------------------------------------------------------------


def test_session_endpoint_is_anonymous_without_cookie(client: TestClient) -> None:
    body = client.get("/api/auth/session").json()
    assert body == {"authenticated": False, "username": None, "csrf_token": None}


def test_session_endpoint_returns_the_csrf_token_of_the_session(client: TestClient) -> None:
    token = login(client)
    body = client.get("/api/auth/session").json()
    assert body == {"authenticated": True, "username": ADMIN_USER, "csrf_token": token}


def test_login_issues_a_new_session_id_each_time(client: TestClient) -> None:
    login(client)
    first = client.cookies[SESSION_COOKIE]
    login(client)
    assert client.cookies[SESSION_COOKIE] != first


def test_login_invalidates_the_session_it_replaces(client: TestClient) -> None:
    login(client)
    old = client.cookies[SESSION_COOKIE]
    login(client)
    use_cookie(client, old)
    assert client.get("/api/settings").status_code == 401


def test_logout_invalidates_the_session_and_clears_the_cookie(client: TestClient) -> None:
    csrf = login(client)
    token = client.cookies[SESSION_COOKIE]
    response = client.post("/api/auth/logout", headers={CSRF_HEADER: csrf})
    assert response.status_code == 204
    assert "max-age=0" in _set_cookie(response).lower()
    use_cookie(client, token)  # a stolen copy of the cookie is dead too
    assert client.get("/api/settings").status_code == 401


def test_session_expires_after_24_idle_hours(client: TestClient, clock: FakeClock) -> None:
    login(client)
    clock.advance(IDLE + 1)
    assert client.get("/api/settings").status_code == 401
    assert client.get("/api/auth/session").json()["authenticated"] is False


def test_the_session_stays_valid_until_its_24_hours_end(
    client: TestClient, clock: FakeClock
) -> None:
    login(client)
    clock.advance(IDLE - 60)
    assert client.get("/api/settings").status_code == 200


def test_session_expires_after_24_hours_even_if_active(
    client: TestClient, clock: FakeClock
) -> None:
    login(client)
    for _ in range(ABSOLUTE // 3600):
        clock.advance(3600)
        assert client.get("/api/settings").status_code == 200
    clock.advance(60)
    assert client.get("/api/settings").status_code == 401


# --- password change -----------------------------------------------------------------------

NEW_PASSWORD = "nouveau-mdp-fictif-456"


def _change(client: TestClient, csrf: str, **overrides: str) -> Response:
    body = {
        "current_password": ADMIN_PASSWORD,
        "new_password": NEW_PASSWORD,
        "confirm_password": NEW_PASSWORD,
    }
    body.update(overrides)
    return client.post("/api/auth/password", json=body, headers={CSRF_HEADER: csrf})


def test_password_change_switches_the_password(client: TestClient) -> None:
    csrf = login(client)
    assert _change(client, csrf).status_code == 200
    client.cookies.clear()
    assert _bad_login(client, password=ADMIN_PASSWORD).status_code == 401
    assert login(client, password=NEW_PASSWORD)


def test_password_change_rotates_the_current_session(client: TestClient) -> None:
    csrf = login(client)
    old_cookie = client.cookies[SESSION_COOKIE]
    response = _change(client, csrf)
    assert client.cookies[SESSION_COOKIE] != old_cookie
    assert response.json()["csrf_token"] != csrf
    assert client.get("/api/settings").status_code == 200  # the rotated session works
    use_cookie(client, old_cookie)
    assert client.get("/api/settings").status_code == 401  # the old token does not


def test_password_change_invalidates_every_other_session(client: TestClient) -> None:
    login(client)
    other_cookie = client.cookies[SESSION_COOKIE]
    client.cookies.clear()
    csrf = login(client)
    assert _change(client, csrf).status_code == 200
    use_cookie(client, other_cookie)
    assert client.get("/api/settings").status_code == 401


def test_wrong_current_password_is_refused(client: TestClient) -> None:
    csrf = login(client)
    response = _change(client, csrf, current_password="not-the-password-0")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "current_password_incorrect"


def test_new_password_and_confirmation_must_match(client: TestClient) -> None:
    csrf = login(client)
    response = _change(client, csrf, confirm_password="autre-chose-fictif-789")
    assert response.json()["error"]["code"] == "password_mismatch"


def test_new_password_shorter_than_five_characters_is_refused(client: TestClient) -> None:
    csrf = login(client)
    short = "a" * 4
    response = _change(client, csrf, new_password=short, confirm_password=short)
    assert response.json()["error"]["code"] == "password_too_short"


def test_new_password_of_exactly_five_characters_is_accepted(client: TestClient) -> None:
    csrf = login(client)
    exact = "b" * 5
    assert _change(client, csrf, new_password=exact, confirm_password=exact).status_code == 200


def test_new_password_longer_than_three_hundred_characters_is_refused(client: TestClient) -> None:
    csrf = login(client)
    long = "c" * 301
    response = _change(client, csrf, new_password=long, confirm_password=long)
    assert response.json()["error"]["code"] == "password_too_long"


def test_new_password_of_exactly_three_hundred_characters_is_accepted(client: TestClient) -> None:
    csrf = login(client)
    limit = "d" * 300
    assert _change(client, csrf, new_password=limit, confirm_password=limit).status_code == 200


def test_new_password_must_differ_from_the_current_one(client: TestClient) -> None:
    csrf = login(client)
    response = _change(client, csrf, new_password=ADMIN_PASSWORD, confirm_password=ADMIN_PASSWORD)
    assert response.json()["error"]["code"] == "password_unchanged"


def test_new_password_with_control_characters_is_refused(client: TestClient) -> None:
    csrf = login(client)
    bad = "valid-length-pass\x07"
    response = _change(client, csrf, new_password=bad, confirm_password=bad)
    assert response.json()["error"]["code"] == "password_invalid_characters"


def test_wrong_current_passwords_count_toward_the_rate_limit(client: TestClient) -> None:
    csrf = login(client)
    for _ in range(5):
        assert _change(client, csrf, current_password="not-the-password-0").status_code == 400
    assert _change(client, csrf, current_password="not-the-password-0").status_code == 429


def test_policy_refusals_do_not_count_toward_the_rate_limit(client: TestClient) -> None:
    csrf = login(client)
    for _ in range(8):
        assert _change(client, csrf, confirm_password="x" * 14).status_code == 400
    assert _change(client, csrf).status_code == 200


def test_password_errors_never_echo_a_password(client: TestClient) -> None:
    csrf = login(client)
    response = _change(client, csrf, confirm_password="autre-chose-fictif-789")
    for secret in (ADMIN_PASSWORD, NEW_PASSWORD, "autre-chose-fictif-789"):
        assert secret not in response.text


# --- persistence of the credentials --------------------------------------------------------


def test_environment_password_is_ignored_once_a_hash_is_stored(
    client_factory: Factory, client: TestClient
) -> None:
    del client  # first start: stores the hash of ADMIN_PASSWORD
    second = client_factory(env={"MONKARR_ADMIN_PASSWORD": "mot-de-passe-env-different"})
    assert _bad_login(second, password="mot-de-passe-env-different").status_code == 401
    assert login(second)


def test_changed_password_survives_a_restart(client_factory: Factory, client: TestClient) -> None:
    csrf = login(client)
    _change(client, csrf)
    restarted = client_factory()
    assert _bad_login(restarted, password=ADMIN_PASSWORD).status_code == 401
    assert login(restarted, password=NEW_PASSWORD)


def test_stored_hash_is_argon2id_and_the_password_is_never_on_disk(
    client: TestClient, data_dir: Path, secret_key: str
) -> None:
    csrf = login(client)
    _change(client, csrf)
    store = ConfigStore(data_dir, secret_key)
    stored = store.load_admin_hash()
    assert stored is not None
    assert stored.startswith("$argon2id$")
    content = disk_bytes(data_dir)
    assert ADMIN_PASSWORD.encode() not in content
    assert NEW_PASSWORD.encode() not in content
    assert (data_dir / "monkarr.db").stat().st_mode & 0o777 == 0o600


def test_production_hasher_is_argon2id() -> None:
    assert ServiceOptions().hasher.hash("fictive-password").startswith("$argon2id$")


def test_hash_is_upgraded_when_the_parameters_are_strengthened(
    client_factory: Factory,
    client: TestClient,
    service_options: ServiceOptions,
    data_dir: Path,
    secret_key: str,
) -> None:
    del client
    before = ConfigStore(data_dir, secret_key).load_admin_hash()
    stronger = PasswordHasher(time_cost=2, memory_cost=8, parallelism=1)
    service_options.hasher = stronger
    upgraded_client = client_factory(options=service_options)
    login(upgraded_client)
    after = ConfigStore(data_dir, secret_key).load_admin_hash()
    assert after is not None
    assert after != before
    assert not stronger.check_needs_rehash(after)


def test_login_logging_never_contains_credentials(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    _bad_login(client, username="user-typed-a-secret-here", password="pw-typed-secret-fictif")
    login(client)
    assert "user-typed-a-secret-here" not in caplog.text
    assert "pw-typed-secret-fictif" not in caplog.text
    assert ADMIN_PASSWORD not in caplog.text
