"""Run spec: what a search receives from a validated request and the saved settings (R6.4)."""

from datetime import UTC, datetime

import pytest

from app.categories import CategoryRule
from app.run_spec import RunSpec, prepare_run
from app.schemas import RunRequest
from app.settings_models import AppSettings, SearchWindowSettings
from tests.conftest import NZBGET_PASSWORD, REFERENCE_PASSWORD, USENET_PASSWORD

NOW = datetime(2026, 1, 12, 21, 0, tzinfo=UTC)
ALL_SECRETS = [
    REFERENCE_PASSWORD,
    USENET_PASSWORD,
    NZBGET_PASSWORD,
    "usenet-user-fictif",
    "nzbget-user-fictif",
]


@pytest.fixture
def spec(run_request: RunRequest, settings: AppSettings) -> RunSpec:
    return prepare_run(run_request, settings, NOW)


def test_the_spec_carries_the_request_fields(spec: RunSpec) -> None:
    assert (spec.subject, spec.title, spec.groups) == (
        "SUJET-FICTIF",
        "T-FICTIF",
        ("alt.binaries.example", "alt.binaries.example.series"),
    )
    assert spec.reference_password is not None
    assert spec.reference_password.get_secret_value() == REFERENCE_PASSWORD


def test_the_title_defaults_to_the_subject(settings: AppSettings) -> None:
    request = RunRequest(subject="SUJET-X", groups=["a.b.example"], post_date="10.01.2026")
    assert prepare_run(request, settings, NOW).title == "SUJET-X"


def test_a_request_without_password_has_no_reference_password(settings: AppSettings) -> None:
    request = RunRequest(subject="S", groups=["a.b.example"], post_date="10.01.2026")
    assert prepare_run(request, settings, NOW).reference_password is None


def test_the_poster_reaches_the_spec_as_a_tie_breaker(settings: AppSettings) -> None:
    request = RunRequest(
        subject="S", groups=["a.b.example"], post_date="10.01.2026", poster="who@example.invalid"
    )
    assert prepare_run(request, settings, NOW).poster == "who@example.invalid"


def test_a_spec_without_poster_has_none(spec: RunSpec) -> None:
    assert spec.poster is None


def test_spec_repr_hides_secrets(spec: RunSpec) -> None:
    text = repr(spec)
    for secret in ALL_SECRETS:
        assert secret not in text


def test_prepare_run_rejects_a_future_post_date(
    run_request: RunRequest, settings: AppSettings
) -> None:
    request = run_request.model_copy(update={"post_date": "01.01.2030"})
    with pytest.raises(ValueError, match="future"):
        prepare_run(request, settings, NOW)


def test_prepare_run_rejects_a_future_post_timestamp(
    run_request: RunRequest, settings: AppSettings
) -> None:
    future = int(NOW.timestamp()) + 2 * 3600
    request = run_request.model_copy(update={"post_date": "12.01.2026", "post_timestamp": future})
    with pytest.raises(ValueError, match="future"):
        prepare_run(request, settings, NOW)


def test_prepare_run_resolves_the_category_from_settings(
    run_request: RunRequest, settings: AppSettings
) -> None:
    assert prepare_run(run_request, settings, NOW).client_category == "tv"
    radarr = run_request.model_copy(update={"category_target": "radarr"})
    assert prepare_run(radarr, settings, NOW).client_category == "movies"
    none = run_request.model_copy(update={"category_target": "none"})
    assert prepare_run(none, settings, NOW).client_category is None


def _settings_with_anime_rule(settings: AppSettings) -> AppSettings:
    rules = [
        CategoryRule(pattern="Séries anim*", target="sonarr", client_category="anime"),
        *settings.categories.rules,
    ]
    return settings.model_copy(
        update={"categories": settings.categories.model_copy(update={"rules": rules})}
    )


def test_prepare_run_applies_the_matching_rule_category(
    run_request: RunRequest, settings: AppSettings
) -> None:
    request = run_request.model_copy(update={"category_label": "Séries animées fictives"})
    spec = prepare_run(request, _settings_with_anime_rule(settings), NOW)
    assert spec.client_category == "anime"


def test_prepare_run_ignores_rule_category_when_user_changed_target(
    run_request: RunRequest, settings: AppSettings
) -> None:
    request = run_request.model_copy(
        update={"category_label": "Séries animées fictives", "category_target": "radarr"}
    )
    assert (
        prepare_run(request, _settings_with_anime_rule(settings), NOW).client_category == "movies"
    )


def test_prepare_run_without_label_uses_configured_name(
    run_request: RunRequest, settings: AppSettings
) -> None:
    assert (
        prepare_run(run_request, _settings_with_anime_rule(settings), NOW).client_category == "tv"
    )


def test_prepare_run_reads_the_margins_from_the_settings_it_is_given(
    run_request: RunRequest, settings: AppSettings
) -> None:
    custom = settings.model_copy(
        update={"search_window": SearchWindowSettings(day_hours_back=7, day_hours_forward=8)}
    )
    window = prepare_run(run_request, custom, NOW).window
    assert (window.hours_back, window.hours_forward) == (7, 8)


def test_a_post_time_gives_the_timestamp_margins(
    run_request: RunRequest, settings: AppSettings
) -> None:
    request = run_request.model_copy(update={"post_timestamp": 1768046400})
    window = prepare_run(request, settings, NOW).window
    assert (window.timestamp, window.hours_back, window.hours_forward) == (1768046400, 1, 1)
