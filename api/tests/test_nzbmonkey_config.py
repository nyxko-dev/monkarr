"""nzb-monkey-go configuration generation."""

import configparser
from datetime import date
from pathlib import Path

import pytest
from pydantic import SecretStr

from app.nzbmonkey_config import ConfigGenerationError, build_config
from app.search_window import SearchWindow
from app.settings_models import AppSettings, SearchWindowSettings, UsenetSettings
from tests.conftest import NZBGET_PASSWORD, REFERENCE_PASSWORD

WINDOW = SearchWindow(day=date(2026, 1, 12), hours_back=6, hours_forward=6)
SAVE_PATH = Path("/run/monkarr-run-x/nzb")


def _parse(text: str) -> dict[str, dict[str, str]]:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read_string(text)
    return {name: dict(parser[name]) for name in parser.sections()}


def test_generated_sections_and_keys_are_exactly_the_verified_ones(settings: AppSettings) -> None:
    config = _parse(build_config(settings, WINDOW, SAVE_PATH))
    assert {name: sorted(keys) for name, keys in config.items()} == {
        "GENERAL": sorted(
            ["target", "categorize", "success_wait_time", "error_wait_time", "debug"]
        ),
        "EXECUTE": sorted(
            [
                "passtofile",
                "passtoclipboard",
                "nzbsavepath",
                "category_folder",
                "dontexecute",
                "save_as_zip",
                "clean_up_enable",
                "clean_up_max_age",
            ]
        ),
        "NZBCheck": sorted(
            ["skip_failed", "max_missing_segments_percent", "max_missing_files", "best_nzb"]
        ),
        "SEARCHENGINES": sorted(["nzbindex", "nzbking", "binsearch", "easynews", "directsearch"]),
        "DIRECTSEARCH": sorted(
            [
                "host",
                "port",
                "ssl",
                "username",
                "password",
                "connections",
                "hours",
                "forward_hours",
                "step",
                "overview_timeout",
                "overview_retries",
                "skip",
                "first_group_only",
                "use_ansi_codes",
                "show_counter",
                "one_instance_only",
            ]
        ),
    }


def test_only_directsearch_is_enabled(settings: AppSettings) -> None:
    engines = _parse(build_config(settings, WINDOW, SAVE_PATH))["SEARCHENGINES"]
    assert engines == {
        "nzbindex": "0",
        "nzbking": "0",
        "binsearch": "0",
        "easynews": "0",
        "directsearch": "1",
    }


def test_wait_times_are_one_second_because_zero_is_ignored(settings: AppSettings) -> None:
    general = _parse(build_config(settings, WINDOW, SAVE_PATH))["GENERAL"]
    assert general["success_wait_time"] == "1"
    assert general["error_wait_time"] == "1"
    assert general["target"] == '"EXECUTE"'
    assert general["categorize"] == '"off"'


def test_values_come_from_settings_and_window(settings: AppSettings) -> None:
    config = _parse(build_config(settings, WINDOW, SAVE_PATH))
    direct = config["DIRECTSEARCH"]
    assert direct["host"] == '"news.example.invalid"'
    assert direct["port"] == "563"
    assert direct["ssl"] == "true"
    assert direct["connections"] == "4"
    assert direct["hours"] == "6"
    assert direct["forward_hours"] == "6"
    assert direct["one_instance_only"] == "true"
    assert direct["use_ansi_codes"] == "false"


def test_window_margins_are_written(settings: AppSettings) -> None:
    window = SearchWindow(day=WINDOW.day, hours_back=6, hours_forward=6)
    direct = _parse(build_config(settings, window, SAVE_PATH))["DIRECTSEARCH"]
    assert (direct["hours"], direct["forward_hours"]) == ("6", "6")


def test_the_binary_only_retrieves_the_nzb(settings: AppSettings) -> None:
    assert _parse(build_config(settings, WINDOW, SAVE_PATH))["GENERAL"]["target"] == '"EXECUTE"'


def test_execute_section_saves_into_the_given_directory_without_side_effects(
    settings: AppSettings,
) -> None:
    execute = _parse(build_config(settings, WINDOW, SAVE_PATH))["EXECUTE"]
    assert execute == {
        "passtofile": "false",
        "passtoclipboard": "false",
        "nzbsavepath": f'"{SAVE_PATH}"',
        "category_folder": "false",
        "dontexecute": "true",
        "save_as_zip": "false",
        "clean_up_enable": "false",
        "clean_up_max_age": "2",
    }


def test_the_password_never_goes_to_the_file_name(settings: AppSettings) -> None:
    assert _parse(build_config(settings, WINDOW, SAVE_PATH))["EXECUTE"]["passtofile"] == "false"


def test_nzbget_credentials_are_not_in_the_binary_configuration(settings: AppSettings) -> None:
    text = build_config(settings, WINDOW, SAVE_PATH)
    assert "[NZBGET]" not in text
    for secret in (NZBGET_PASSWORD, "nzbget-user-fictif"):
        assert secret not in text


def test_the_reference_password_is_never_in_the_configuration(settings: AppSettings) -> None:
    assert REFERENCE_PASSWORD not in build_config(settings, WINDOW, SAVE_PATH)


def test_a_relative_save_path_is_refused(settings: AppSettings) -> None:
    with pytest.raises(ConfigGenerationError, match="absolute"):
        build_config(settings, WINDOW, Path("relative/nzb"))


def test_injection_attempt_in_the_save_path_is_refused(settings: AppSettings) -> None:
    with pytest.raises(ConfigGenerationError):
        build_config(settings, WINDOW, Path('/run/x"\n[SEARCHENGINES]\nnzbindex = 1'))


@pytest.mark.parametrize(
    "missing",
    [
        {"host": None},
        {"username": None},
        {"password": None},
    ],
)
def test_missing_required_usenet_setting_is_an_error(missing: dict[str, None]) -> None:
    values: dict[str, object] = {
        "host": "h.invalid",
        "username": "u",
        "password": SecretStr("p"),
    }
    values.update(missing)
    settings = AppSettings(usenet=UsenetSettings.model_validate(values))
    with pytest.raises(ConfigGenerationError, match="missing settings"):
        build_config(settings, WINDOW, SAVE_PATH)


def test_default_settings_are_not_enough_to_generate() -> None:
    with pytest.raises(ConfigGenerationError):
        build_config(AppSettings(), WINDOW, SAVE_PATH)


@pytest.mark.parametrize(
    "evil",
    [
        'pass"\nhost = "evil.invalid',
        "pass\nuse_ansi_codes = true",
        'quote"inside',
        "back\\slash",
        "carriage\rreturn",
        "nul\x00byte",
        "sep arator",
    ],
)
def test_injection_attempts_in_secrets_are_refused(evil: str) -> None:
    settings = AppSettings(
        usenet=UsenetSettings.model_construct(
            host="h.invalid", username="u", password=SecretStr(evil)
        )
    )
    with pytest.raises(ConfigGenerationError) as excinfo:
        build_config(settings, WINDOW, SAVE_PATH)
    assert evil not in str(excinfo.value)


def test_injection_attempt_in_host_is_refused() -> None:
    settings = AppSettings(
        usenet=UsenetSettings.model_construct(
            host='h.invalid"\nnzbindex = 1', username="u", password=SecretStr("p")
        )
    )
    with pytest.raises(ConfigGenerationError):
        build_config(settings, WINDOW, SAVE_PATH)


def test_a_safe_secret_with_symbols_round_trips_verbatim() -> None:
    settings = AppSettings(
        usenet=UsenetSettings(host="h.invalid", username="u", password=SecretStr("p#;=é !$%"))
    )
    assert (
        _parse(build_config(settings, WINDOW, SAVE_PATH))["DIRECTSEARCH"]["password"]
        == '"p#;=é !$%"'
    )


def test_invalid_window_is_refused(settings: AppSettings) -> None:
    with pytest.raises(ConfigGenerationError):
        build_config(settings, SearchWindow(WINDOW.day, 0, 0), SAVE_PATH)


def test_timestamp_window_writes_one_hour_margins(settings: AppSettings) -> None:
    window = SearchWindow(day=WINDOW.day, hours_back=1, hours_forward=1, timestamp=1768046400)
    direct = _parse(build_config(settings, window, SAVE_PATH))["DIRECTSEARCH"]
    assert (direct["hours"], direct["forward_hours"]) == ("1", "1")


def test_one_forward_hour_is_written_as_is(settings: AppSettings) -> None:
    window = SearchWindow(day=WINDOW.day, hours_back=2, hours_forward=1)
    direct = _parse(build_config(settings, window, SAVE_PATH))["DIRECTSEARCH"]
    assert (direct["hours"], direct["forward_hours"]) == ("2", "1")


def test_zero_forward_hours_is_refused(settings: AppSettings) -> None:
    # nzb-monkey-go v0.5.0 would silently scan 12 h instead (ADR 0002).
    with pytest.raises(ConfigGenerationError):
        build_config(settings, SearchWindow(WINDOW.day, 1, 0), SAVE_PATH)


def test_configured_margins_are_written_unchanged(settings: AppSettings) -> None:
    window = SearchWindow(day=WINDOW.day, hours_back=168, hours_forward=168)
    direct = _parse(build_config(settings, window, SAVE_PATH))["DIRECTSEARCH"]
    assert (direct["hours"], direct["forward_hours"]) == ("168", "168")


def test_default_overview_values_are_written(settings: AppSettings) -> None:
    direct = _parse(build_config(settings, WINDOW, SAVE_PATH))["DIRECTSEARCH"]
    assert (direct["overview_timeout"], direct["overview_retries"]) == ("15", "3")


def test_configured_overview_values_are_written(settings: AppSettings) -> None:
    custom = settings.model_copy(
        update={"search_window": SearchWindowSettings(overview_timeout=90, overview_retries=7)}
    )
    direct = _parse(build_config(custom, WINDOW, SAVE_PATH))["DIRECTSEARCH"]
    assert (direct["overview_timeout"], direct["overview_retries"]) == ("90", "7")
