"""Settings models: validation, public view and write-only update semantics."""

import json

import pytest
from pydantic import SecretStr, ValidationError

from app.categories import DEFAULT_RULES
from app.settings_models import (
    AppSettings,
    CategoriesUpdate,
    NzbgetSettings,
    NzbgetUpdate,
    SearchWindowSettings,
    SearchWindowUpdate,
    SettingsUpdate,
    UsenetSettings,
    UsenetUpdate,
    apply_update,
    dump_for_storage,
    to_public,
)
from app.validation import check_host


def test_defaults() -> None:
    settings = AppSettings()
    assert settings.usenet.port == 563
    assert settings.usenet.ssl is True
    assert settings.usenet.connections == 4
    assert settings.usenet.host is None
    assert settings.nzbget.host == "nzbget"
    assert settings.nzbget.port == 6789
    assert settings.nzbget.ssl is False
    assert settings.categories.rules == list(DEFAULT_RULES)


@pytest.mark.parametrize(
    "host", ["news.example.invalid", "nzbget", "10.0.0.5", "2001:db8::1", "a-b.example.invalid"]
)
def test_valid_hosts_are_accepted(host: str) -> None:
    assert check_host(host) == host


@pytest.mark.parametrize(
    "host",
    [
        "",
        "https://news.example.invalid",
        "news.example.invalid:563",
        "news example.invalid",
        "news.example.invalid/path",
        "user@news.example.invalid",
        "-bad.example.invalid",
        "bad-.example.invalid",
        "a..b",
        "1.2.3",
        "fe80::1%eth0",
        "x" * 254,
        "new\nline",
    ],
)
def test_invalid_hosts_are_rejected(host: str) -> None:
    with pytest.raises(ValueError, match="host"):
        check_host(host)


def test_host_error_never_echoes_the_value() -> None:
    with pytest.raises(ValidationError) as excinfo:
        UsenetSettings(host="https://secret-looking.example.invalid")
    assert "secret-looking" not in str(excinfo.value)


@pytest.mark.parametrize("port", [0, -1, 65536, "563", True])
def test_invalid_port_is_rejected(port: object) -> None:
    with pytest.raises(ValidationError):
        UsenetSettings.model_validate({"port": port})


def test_port_bounds_are_accepted() -> None:
    assert UsenetSettings(port=1).port == 1
    assert UsenetSettings(port=65535).port == 65535


@pytest.mark.parametrize("connections", [0, 101, -3])
def test_connections_out_of_range_are_rejected(connections: int) -> None:
    with pytest.raises(ValidationError):
        UsenetSettings(connections=connections)


def test_empty_secret_and_control_characters_are_rejected() -> None:
    with pytest.raises(ValidationError):
        UsenetSettings(password=SecretStr(""))
    with pytest.raises(ValidationError):
        UsenetSettings(password=SecretStr("a\nb"))
    with pytest.raises(ValidationError):
        UsenetSettings(username="a\x00b")


def test_unknown_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        UsenetSettings.model_validate({"hostname": "x"})


def test_category_names_must_be_trimmed() -> None:
    with pytest.raises(ValidationError):
        AppSettings.model_validate({"categories": {"sonarr_category": " tv"}})


def test_secrets_are_masked_in_repr_and_default_dump() -> None:
    settings = AppSettings(usenet=UsenetSettings(password=SecretStr("s3cret-fictif")))
    assert "s3cret-fictif" not in repr(settings)
    assert "s3cret-fictif" not in json.dumps(settings.model_dump(mode="json"))
    assert "s3cret-fictif" not in settings.model_dump_json()


def test_storage_dump_contains_the_secret_in_clear() -> None:
    settings = AppSettings(usenet=UsenetSettings(password=SecretStr("s3cret-fictif")))
    assert dump_for_storage(settings)["usenet"]["password"] == "s3cret-fictif"


def test_public_view_replaces_secrets_by_configured_flag() -> None:
    settings = AppSettings(
        usenet=UsenetSettings(username="u-fictif", password=SecretStr("s3cret-fictif")),
        nzbget=NzbgetSettings(password=None),
    )
    public = to_public(settings)
    assert public.usenet.password.configured is True
    assert public.nzbget.password.configured is False
    assert public.usenet.username == "u-fictif"


def test_public_view_never_contains_a_secret_value() -> None:
    settings = AppSettings(
        usenet=UsenetSettings(password=SecretStr("s3cret-fictif")),
        nzbget=NzbgetSettings(password=SecretStr("autre-secret-fictif")),
    )
    public = to_public(settings)
    dumped = public.model_dump_json() + repr(public)
    assert "s3cret-fictif" not in dumped
    assert "autre-secret-fictif" not in dumped


def _with_secret() -> AppSettings:
    return AppSettings(
        usenet=UsenetSettings(host="news.example.invalid", password=SecretStr("old"))
    )


def test_update_without_password_keeps_the_existing_secret() -> None:
    updated = apply_update(_with_secret(), SettingsUpdate(usenet=UsenetUpdate(connections=8)))
    assert updated.usenet.password is not None
    assert updated.usenet.password.get_secret_value() == "old"
    assert updated.usenet.connections == 8


def test_update_with_explicit_none_password_keeps_the_existing_secret() -> None:
    update = SettingsUpdate.model_validate({"usenet": {"password": None, "connections": 5}})
    updated = apply_update(_with_secret(), update)
    assert updated.usenet.password is not None
    assert updated.usenet.password.get_secret_value() == "old"


def test_update_with_a_value_replaces_the_secret() -> None:
    update = SettingsUpdate(usenet=UsenetUpdate(password=SecretStr("new")))
    updated = apply_update(_with_secret(), update)
    assert updated.usenet.password is not None
    assert updated.usenet.password.get_secret_value() == "new"


def test_update_with_clear_removes_the_secret() -> None:
    update = SettingsUpdate(usenet=UsenetUpdate(clear_password=True))
    assert apply_update(_with_secret(), update).usenet.password is None


def test_password_and_clear_together_are_refused() -> None:
    with pytest.raises(ValidationError):
        UsenetUpdate(password=SecretStr("x"), clear_password=True)


def test_update_changes_only_explicitly_set_fields() -> None:
    current = AppSettings(usenet=UsenetSettings(host="news.example.invalid", connections=9))
    updated = apply_update(current, SettingsUpdate(usenet=UsenetUpdate(port=119)))
    assert updated.usenet.port == 119
    assert updated.usenet.host == "news.example.invalid"
    assert updated.usenet.connections == 9


def test_update_with_explicit_none_clears_an_optional_field() -> None:
    current = AppSettings(usenet=UsenetSettings(host="news.example.invalid", username="u"))
    update = SettingsUpdate.model_validate({"usenet": {"username": None}})
    assert apply_update(current, update).usenet.username is None


def test_update_of_one_section_leaves_the_others_untouched() -> None:
    current = _with_secret()
    updated = apply_update(current, SettingsUpdate(nzbget=NzbgetUpdate(host="other.invalid")))
    assert updated.usenet == current.usenet
    assert updated.nzbget.host == "other.invalid"


def test_update_can_replace_category_rules() -> None:
    update = SettingsUpdate.model_validate(
        {"categories": {"rules": [{"pattern": "Docs*", "target": "none"}]}}
    )
    updated = apply_update(AppSettings(), update)
    assert [r.pattern for r in updated.categories.rules] == ["Docs*"]
    assert updated.categories.sonarr_category == "tv"


def test_update_of_category_names_keeps_the_rules() -> None:
    update = SettingsUpdate(categories=CategoriesUpdate(sonarr_category="series"))
    updated = apply_update(AppSettings(), update)
    assert updated.categories.sonarr_category == "series"
    assert updated.categories.rules == list(DEFAULT_RULES)


def test_invalid_update_value_is_rejected_without_echo() -> None:
    with pytest.raises(ValidationError) as excinfo:
        UsenetUpdate(host="https://leaky.example.invalid")
    assert "leaky" not in str(excinfo.value)


# --- Search window settings (R4.9, R4.10) ---------------------------------------------------


def test_search_window_defaults() -> None:
    window = AppSettings().search_window
    assert (window.timestamp_hours_back, window.timestamp_hours_forward) == (1, 1)
    assert (window.day_hours_back, window.day_hours_forward) == (6, 6)


def test_settings_stored_without_a_search_window_load_with_the_defaults() -> None:
    legacy = {"usenet": {"port": 563}, "nzbget": {"host": "nzbget"}, "categories": {}}
    assert AppSettings.model_validate(legacy).search_window == SearchWindowSettings()


@pytest.mark.parametrize("field", ["timestamp_hours_forward", "day_hours_forward"])
def test_zero_hours_forward_is_refused(field: str) -> None:
    with pytest.raises(ValidationError):
        SearchWindowSettings.model_validate({field: 0})


@pytest.mark.parametrize("field", ["timestamp_hours_back", "day_hours_back"])
def test_zero_hours_back_is_refused(field: str) -> None:
    with pytest.raises(ValidationError):
        SearchWindowSettings.model_validate({field: 0})


@pytest.mark.parametrize(
    "field",
    ["timestamp_hours_back", "timestamp_hours_forward", "day_hours_back", "day_hours_forward"],
)
def test_more_than_168_hours_is_refused(field: str) -> None:
    with pytest.raises(ValidationError):
        SearchWindowSettings.model_validate({field: 169})


@pytest.mark.parametrize("field", ["timestamp_hours_back", "day_hours_back"])
def test_hours_back_bounds_are_accepted(field: str) -> None:
    for value in (1, 168):
        assert getattr(SearchWindowSettings.model_validate({field: value}), field) == value


@pytest.mark.parametrize("field", ["timestamp_hours_forward", "day_hours_forward"])
def test_hours_forward_bounds_are_accepted(field: str) -> None:
    for value in (1, 168):
        assert getattr(SearchWindowSettings.model_validate({field: value}), field) == value


@pytest.mark.parametrize("value", [-1, 1.5, "3", True])
def test_hours_must_be_whole_non_negative_numbers(value: object) -> None:
    with pytest.raises(ValidationError):
        SearchWindowSettings.model_validate({"day_hours_forward": value})


def test_partial_search_window_update_keeps_the_other_values() -> None:
    current = AppSettings(search_window=SearchWindowSettings(day_hours_back=24))
    update = SettingsUpdate(
        search_window=SearchWindowUpdate.model_validate({"day_hours_forward": 2})
    )
    window = apply_update(current, update).search_window
    assert (window.day_hours_back, window.day_hours_forward) == (24, 2)
    assert (window.timestamp_hours_back, window.timestamp_hours_forward) == (1, 1)


def test_search_window_update_leaves_the_other_sections_untouched() -> None:
    current = AppSettings(usenet=UsenetSettings(host="news.example.invalid"))
    update = SettingsUpdate(search_window=SearchWindowUpdate.model_validate({"day_hours_back": 2}))
    assert apply_update(current, update).usenet == current.usenet


def test_invalid_search_window_update_is_refused_by_the_merge() -> None:
    with pytest.raises(ValidationError):
        SearchWindowUpdate.model_validate({"timestamp_hours_back": 0})


def test_public_view_shows_the_search_window_values() -> None:
    settings = AppSettings(search_window=SearchWindowSettings(timestamp_hours_forward=3))
    assert to_public(settings).search_window.timestamp_hours_forward == 3


def test_search_window_survives_a_storage_round_trip() -> None:
    settings = AppSettings(search_window=SearchWindowSettings(day_hours_back=12))
    assert AppSettings.model_validate(dump_for_storage(settings)) == settings


# --- Overview timeout and retries (R4.11, R4.12) -------------------------------------------------


def test_overview_defaults_are_15_seconds_and_3_retries() -> None:
    window = AppSettings().search_window
    assert (window.overview_timeout, window.overview_retries) == (15, 3)


def test_settings_stored_without_overview_values_load_with_the_defaults() -> None:
    legacy = {"search_window": {"day_hours_back": 12}}
    window = AppSettings.model_validate(legacy).search_window
    assert (window.day_hours_back, window.overview_timeout, window.overview_retries) == (12, 15, 3)


@pytest.mark.parametrize("field", ["overview_timeout", "overview_retries"])
def test_zero_overview_value_is_refused(field: str) -> None:
    with pytest.raises(ValidationError):
        SearchWindowSettings.model_validate({field: 0})


@pytest.mark.parametrize(("field", "above"), [("overview_timeout", 301), ("overview_retries", 11)])
def test_overview_value_above_the_maximum_is_refused(field: str, above: int) -> None:
    with pytest.raises(ValidationError):
        SearchWindowSettings.model_validate({field: above})


@pytest.mark.parametrize(
    ("field", "low", "high"), [("overview_timeout", 1, 300), ("overview_retries", 1, 10)]
)
def test_overview_bounds_are_accepted(field: str, low: int, high: int) -> None:
    for value in (low, high):
        assert getattr(SearchWindowSettings.model_validate({field: value}), field) == value


@pytest.mark.parametrize("value", [1.5, "20", True, -1])
def test_overview_timeout_must_be_a_whole_positive_number(value: object) -> None:
    with pytest.raises(ValidationError):
        SearchWindowSettings.model_validate({"overview_timeout": value})


def test_partial_overview_update_keeps_the_window_margins() -> None:
    current = AppSettings(search_window=SearchWindowSettings(day_hours_back=24))
    update = SettingsUpdate(
        search_window=SearchWindowUpdate.model_validate({"overview_timeout": 60})
    )
    window = apply_update(current, update).search_window
    assert (window.overview_timeout, window.day_hours_back, window.overview_retries) == (60, 24, 3)


def test_public_view_shows_the_overview_values() -> None:
    settings = AppSettings(search_window=SearchWindowSettings(overview_retries=5))
    assert to_public(settings).search_window.overview_retries == 5


# --- Post times in UTC by default (R4.9) ---------------------------------------------------------


def test_post_time_utc_is_off_by_default() -> None:
    assert AppSettings().search_window.post_time_utc is False


def test_settings_stored_without_post_time_utc_read_it_as_false() -> None:
    legacy = {"search_window": {"day_hours_back": 12}}
    assert AppSettings.model_validate(legacy).search_window.post_time_utc is False


@pytest.mark.parametrize("value", ["true", 1, 0, None])
def test_non_boolean_post_time_utc_is_refused(value: object) -> None:
    with pytest.raises(ValidationError):
        SearchWindowSettings.model_validate({"post_time_utc": value})


def test_post_time_utc_survives_storage() -> None:
    settings = AppSettings.model_validate({"search_window": {"post_time_utc": True}})
    assert AppSettings.model_validate(dump_for_storage(settings)).search_window.post_time_utc
