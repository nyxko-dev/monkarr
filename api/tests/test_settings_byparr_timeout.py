"""Byparr timeout setting (R14.8): default, bounds, partial update, used by the feed fetch."""

import pytest
from pydantic import ValidationError

from app.rss_models import FeedSpec
from app.settings_models import (
    AppSettings,
    ByparrSettings,
    ByparrUpdate,
    SettingsUpdate,
    apply_update,
    to_public,
)


def test_the_default_byparr_timeout_is_60_seconds() -> None:
    assert ByparrSettings().timeout_seconds == 60


@pytest.mark.parametrize("seconds", [10, 60, 300])
def test_a_timeout_from_10_to_300_seconds_is_accepted(seconds: int) -> None:
    assert ByparrSettings(timeout_seconds=seconds).timeout_seconds == seconds


@pytest.mark.parametrize("seconds", [0, 9, 301, -5])
def test_a_timeout_out_of_bounds_is_refused(seconds: int) -> None:
    with pytest.raises(ValidationError):
        ByparrUpdate(timeout_seconds=seconds)


def test_a_timeout_that_is_not_an_integer_is_refused() -> None:
    with pytest.raises(ValidationError):
        ByparrUpdate.model_validate({"timeout_seconds": "60"})


def test_changing_the_timeout_keeps_the_url() -> None:
    current = apply_update(
        AppSettings(), SettingsUpdate(byparr=ByparrUpdate(url="http://byparr:8191"))
    )
    updated = apply_update(current, SettingsUpdate(byparr=ByparrUpdate(timeout_seconds=120)))
    assert (updated.byparr.url, updated.byparr.timeout_seconds) == ("http://byparr:8191", 120)


def test_changing_the_url_keeps_the_timeout() -> None:
    current = apply_update(AppSettings(), SettingsUpdate(byparr=ByparrUpdate(timeout_seconds=120)))
    updated = apply_update(current, SettingsUpdate(byparr=ByparrUpdate(url="http://byparr:8191")))
    assert updated.byparr.timeout_seconds == 120


def test_the_public_view_shows_the_timeout() -> None:
    settings = AppSettings(byparr=ByparrSettings(timeout_seconds=45))
    assert to_public(settings).byparr.timeout_seconds == 45


def test_a_feed_is_fetched_with_the_timeout_of_the_settings() -> None:
    spec = FeedSpec(
        name="Forum fictif",
        url="https://forum.example.invalid/rss",
        media_type="tv",
        newznab_category=5000,
        category_target="sonarr",
        client_category=None,
        user_agent=None,
        headers={},
        use_byparr=True,
        enabled=True,
    )
    source = spec.source(ByparrSettings(url="http://byparr:8191", timeout_seconds=200))
    assert (source.byparr_url, source.byparr_timeout_seconds) == ("http://byparr:8191", 200)
