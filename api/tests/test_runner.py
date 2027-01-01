"""Runner tests against a fake nzb-monkey-go (never the real binary, never the network)."""

import asyncio
import stat
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import pytest
from pydantic import SecretStr

from app.categories import CategoryRule
from app.nzbmonkey_config import ConfigGenerationError
from app.redaction import MASK, EventLevel
from app.run_spec import RunSpec, prepare_run
from app.runner import (
    NzbMonkeyRunner,
    RunnerBusyError,
    RunnerConfig,
    RunOutcome,
    build_argv,
    collect_secrets,
)
from app.schemas import RunRequest
from app.settings_models import AppSettings, SabnzbdSettings, SearchWindowSettings
from tests.conftest import (
    NZBGET_PASSWORD,
    REFERENCE_PASSWORD,
    USENET_PASSWORD,
    FakeBinary,
)

NOW = datetime(2026, 1, 12, 21, 0, tzinfo=UTC)
ALL_SECRETS = [
    REFERENCE_PASSWORD,
    USENET_PASSWORD,
    NZBGET_PASSWORD,
    "usenet-user-fictif",
    "nzbget-user-fictif",
]

Lines = list[tuple[EventLevel, str]]


@pytest.fixture
def spec(run_request: RunRequest, settings: AppSettings) -> RunSpec:
    return prepare_run(run_request, settings, NOW)


async def _run(runner: NzbMonkeyRunner, spec: RunSpec) -> tuple[RunOutcome, Lines]:
    lines: Lines = []
    outcome = await runner.run(spec, lambda level, message: lines.append((level, message)))
    return outcome, lines


def _leftovers(tmp_dir: Path) -> list[str]:
    return sorted(p.name for p in tmp_dir.iterdir()) if tmp_dir.exists() else []


async def _wait_for_record(binary: FakeBinary) -> None:
    for _ in range(200):
        if binary.has_record:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("fake binary did not start")


# --- argv ----------------------------------------------------------------------------------


async def test_argv_is_a_list_with_expected_shape(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary
) -> None:
    await _run(runner, spec)
    argv = fake_binary.record["argv"]
    assert argv[0] == "--config"
    assert argv[1].endswith("/config.txt")
    assert argv[2:] == [
        "--subject", "SUJET-FICTIF",
        "--title", "T-FICTIF",
        "--password", REFERENCE_PASSWORD,
        "--group", "alt.binaries.example", "alt.binaries.example.series",
        "--date", "10.01.2026",
        "--category", "tv",
    ]  # fmt: skip


def test_build_argv_always_passes_date(spec: RunSpec) -> None:
    argv = build_argv("/bin/x", Path("/c/config.txt"), spec)
    assert argv[argv.index("--date") + 1] == "10.01.2026"


async def test_no_category_option_when_none_is_resolved(
    runner: NzbMonkeyRunner, settings: AppSettings, fake_binary: FakeBinary
) -> None:
    request = RunRequest(
        subject="S",
        groups=["a.b.example"],
        reference_password=SecretStr("pw-fictif"),
        post_date="10.01.2026",
    )
    await _run(runner, prepare_run(request, settings, NOW))
    assert "--category" not in fake_binary.record["argv"]


async def test_poster_is_never_passed(
    runner: NzbMonkeyRunner, settings: AppSettings, fake_binary: FakeBinary
) -> None:
    request = RunRequest(
        subject="S",
        groups=["a.b.example"],
        reference_password=SecretStr("pw-fictif"),
        post_date="10.01.2026",
        poster="poster@example.invalid",
    )
    await _run(runner, prepare_run(request, settings, NOW))
    argv = fake_binary.record["argv"]
    assert "--poster" not in argv
    assert "poster@example.invalid" not in argv


async def test_title_defaults_to_subject_in_argv(
    runner: NzbMonkeyRunner, settings: AppSettings, fake_binary: FakeBinary
) -> None:
    request = RunRequest(
        subject="SUJET-X",
        groups=["a.b.example"],
        reference_password=SecretStr("pw-fictif"),
        post_date="10.01.2026",
    )
    await _run(runner, prepare_run(request, settings, NOW))
    argv = fake_binary.record["argv"]
    assert argv[argv.index("--title") + 1] == "SUJET-X"


async def test_post_day_is_passed_as_day_date_with_margins(
    runner: NzbMonkeyRunner, settings: AppSettings, fake_binary: FakeBinary
) -> None:
    request = RunRequest(
        subject="S",
        groups=["a.b.example"],
        reference_password=SecretStr("pw-fictif"),
        post_date="10.01.2026",
    )
    await _run(runner, prepare_run(request, settings, NOW))
    record = fake_binary.record
    assert record["argv"][record["argv"].index("--date") + 1] == "10.01.2026"
    assert "\nhours = 6\n" in record["config_text"]
    assert "forward_hours = 6" in record["config_text"]


# --- environment and files -----------------------------------------------------------------


async def test_process_runs_in_a_minimal_environment_with_private_home(
    runner: NzbMonkeyRunner,
    spec: RunSpec,
    fake_binary: FakeBinary,
    run_tmp_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MONKARR_SECRET_KEY", "must-not-leak")
    await _run(runner, spec)
    record = fake_binary.record
    run_dir = str(Path(record["config_path"]).parent)
    assert Path(run_dir).parent == run_tmp_dir
    assert record["env"]["HOME"] == run_dir
    assert record["cwd"] == run_dir
    assert record["env"]["TZ"] == "UTC"
    assert "MONKARR_SECRET_KEY" not in record["env"]
    assert set(record["env"]) <= {"HOME", "PATH", "TZ", "LC_CTYPE"}
    assert record["stdin_is_tty"] is False


async def test_config_file_and_directory_are_private_while_running(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary
) -> None:
    await _run(runner, spec)
    record = fake_binary.record
    assert record["config_mode"] == 0o600
    assert record["config_dir_mode"] == 0o700


async def test_config_content_is_directsearch_only(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary
) -> None:
    await _run(runner, spec)
    text = fake_binary.record["config_text"]
    assert "directsearch = 1" in text
    assert "nzbindex = 0" in text
    assert 'target = "EXECUTE"' in text


async def test_temp_dir_removed_after_success(
    runner: NzbMonkeyRunner, spec: RunSpec, run_tmp_dir: Path
) -> None:
    outcome, _ = await _run(runner, spec)
    assert (outcome.status, outcome.exit_code) == ("succeeded", 0)
    assert _leftovers(run_tmp_dir) == []


async def test_temp_dir_removed_after_failure(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary, run_tmp_dir: Path
) -> None:
    fake_binary.configure(exit_code=1)
    outcome, _ = await _run(runner, spec)
    assert outcome == RunOutcome("failed", 1)
    assert _leftovers(run_tmp_dir) == []


async def test_temp_dir_removed_after_timeout_and_process_is_stopped(
    runner_config_factory: Callable[..., RunnerConfig],
    spec: RunSpec,
    fake_binary: FakeBinary,
    run_tmp_dir: Path,
) -> None:
    fake_binary.configure(hang=True)
    runner = NzbMonkeyRunner(runner_config_factory(timeout_seconds=0.5))
    outcome, lines = await _run(runner, spec)
    assert outcome == RunOutcome("timeout", None)
    assert any(level == "error" and "time limit" in message for level, message in lines)
    assert _leftovers(run_tmp_dir) == []


async def test_sigterm_ignoring_process_is_killed_after_the_grace_period(
    runner_config_factory: Callable[..., RunnerConfig],
    spec: RunSpec,
    fake_binary: FakeBinary,
) -> None:
    fake_binary.configure(hang=True, ignore_sigterm=True)
    runner = NzbMonkeyRunner(runner_config_factory(timeout_seconds=0.5, kill_grace_seconds=0.3))
    outcome, _ = await asyncio.wait_for(_run(runner, spec), 10)
    assert outcome.status == "timeout"


async def test_temp_dir_removed_after_cancel(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary, run_tmp_dir: Path
) -> None:
    fake_binary.configure(hang=True)
    task = asyncio.create_task(_run(runner, spec))
    await _wait_for_record(fake_binary)
    assert len(_leftovers(run_tmp_dir)) == 1
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert _leftovers(run_tmp_dir) == []
    assert runner.busy is False


async def test_temp_dir_removed_when_the_binary_cannot_start(
    runner_config_factory: Callable[..., RunnerConfig], spec: RunSpec, run_tmp_dir: Path
) -> None:
    runner = NzbMonkeyRunner(runner_config_factory(binary_path="/nonexistent/nzb-monkey-go"))
    outcome, lines = await _run(runner, spec)
    assert outcome == RunOutcome("failed", None)
    assert lines == [("error", "Unable to start nzb-monkey-go")]
    assert _leftovers(run_tmp_dir) == []


async def test_tmp_dir_is_created_private_when_missing(
    runner: NzbMonkeyRunner, spec: RunSpec, run_tmp_dir: Path
) -> None:
    assert not run_tmp_dir.exists()
    await _run(runner, spec)
    assert stat.S_IMODE(run_tmp_dir.stat().st_mode) == 0o700


async def test_missing_settings_fail_without_starting_anything(
    runner: NzbMonkeyRunner, run_request: RunRequest, fake_binary: FakeBinary, run_tmp_dir: Path
) -> None:
    spec = prepare_run(run_request, AppSettings(), NOW)
    with pytest.raises(ConfigGenerationError):
        await _run(runner, spec)
    assert not fake_binary.has_record
    assert _leftovers(run_tmp_dir) == []
    assert runner.busy is False


# --- exit codes and concurrency ------------------------------------------------------------


async def test_exit_code_zero_is_success_and_one_is_failure(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary
) -> None:
    fake_binary.configure(exit_code=0)
    first = (await _run(runner, spec))[0]
    assert (first.status, first.exit_code) == ("succeeded", 0)
    fake_binary.configure(exit_code=1)
    assert (await _run(runner, spec))[0] == RunOutcome("failed", 1)
    fake_binary.configure(exit_code=3)
    assert (await _run(runner, spec))[0] == RunOutcome("failed", 3)


async def test_second_concurrent_run_gets_a_busy_error(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary
) -> None:
    fake_binary.configure(hang=True)
    first = asyncio.create_task(_run(runner, spec))
    await _wait_for_record(fake_binary)
    with pytest.raises(RunnerBusyError):
        await _run(runner, spec)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    fake_binary.configure()
    assert (await _run(runner, spec))[0].status == "succeeded"


# --- output redaction ----------------------------------------------------------------------


async def test_output_never_contains_any_secret(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary
) -> None:
    fake_binary.configure(
        echo_config_secrets=True,
        extra_lines=[
            "WARNING:  dial failed password={REFERENCE}",
            "got " + quote("nzbget-pass-fictif", safe=""),
            "split MDP-\x1b[1mFICTIF\x1b[0m done",
            "nzbget-user-fictif logged in",
        ],
    )
    _, lines = await _run(runner, spec)
    blob = "\n".join(message for _, message in lines)
    for secret in ALL_SECRETS:
        assert secret not in blob
    assert MASK in blob
    assert "\x1b" not in blob


async def test_password_line_is_masked_and_other_lines_are_kept(
    runner: NzbMonkeyRunner, spec: RunSpec
) -> None:
    _, lines = await _run(runner, spec)
    messages = [message for _, message in lines]
    assert f"Password: {MASK}" in messages
    assert "Title:    T-FICTIF" in messages
    assert "Header:   SUJET-FICTIF" in messages
    assert ("error", "No results found for header 'X'") in lines


async def test_countdown_lines_are_not_forwarded(runner: NzbMonkeyRunner, spec: RunSpec) -> None:
    _, lines = await _run(runner, spec)
    assert not any("Ending program" in message for _, message in lines)


async def test_ansi_codes_are_stripped_from_every_line(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary
) -> None:
    fake_binary.configure(extra_lines=["\x1b[31mred\x1b[0m text \x1b[G\x1b[Kmore"])
    _, lines = await _run(runner, spec)
    assert all("\x1b" not in message for _, message in lines)
    assert ("info", "red text") in lines
    assert ("info", "more") in lines


async def test_binary_output_is_never_logged_with_the_command_line(
    runner: NzbMonkeyRunner, spec: RunSpec, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    await _run(runner, spec)
    assert REFERENCE_PASSWORD not in caplog.text
    assert USENET_PASSWORD not in caplog.text


def test_spec_repr_hides_secrets(spec: RunSpec) -> None:
    text = repr(spec)
    for secret in ALL_SECRETS:
        assert secret not in text


async def test_run_dir_is_not_world_readable_during_run(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary
) -> None:
    await _run(runner, spec)
    assert fake_binary.record["config_dir_mode"] & 0o077 == 0


def test_runner_config_from_env() -> None:
    config = RunnerConfig.from_env(
        {
            "MONKARR_NZBMONKEY_BIN": "/opt/bin/x",
            "MONKARR_TMP_DIR": "/srv/runs",
            "MONKARR_RUN_TIMEOUT_SECONDS": "30",
        }
    )
    assert (config.binary_path, config.tmp_dir, config.timeout_seconds) == (
        "/opt/bin/x",
        Path("/srv/runs"),
        30.0,
    )


def test_runner_config_defaults() -> None:
    config = RunnerConfig.from_env({})
    assert config.binary_path == "/usr/local/bin/nzb-monkey-go"
    assert config.timeout_seconds == 900.0


def test_prepare_run_rejects_a_future_post_date(
    run_request: RunRequest, settings: AppSettings
) -> None:
    request = run_request.model_copy(update={"post_date": "01.01.2030"})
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


# --- NZB retrieval (target EXECUTE) --------------------------------------------------------


async def test_the_binary_gets_an_existing_private_save_directory_inside_the_run_directory(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary
) -> None:
    await _run(runner, spec)
    record = fake_binary.record
    save_path = Path(
        next(
            line.split(" = ", 1)[1].strip('"')
            for line in record["config_text"].splitlines()
            if line.startswith("nzbsavepath")
        )
    )
    run_dir = Path(record["config_path"]).parent
    assert save_path.is_absolute()
    assert save_path.parent == run_dir
    assert record["save_dir_exists"] is True


async def test_the_nzb_is_read_into_memory_and_the_file_is_deleted(
    runner: NzbMonkeyRunner, spec: RunSpec, run_tmp_dir: Path
) -> None:
    outcome, _ = await _run(runner, spec)
    assert outcome.nzb is not None
    assert outcome.nzb.file_name == "T-FICTIF.nzb"
    assert outcome.nzb.content.startswith(b"<?xml")
    assert _leftovers(run_tmp_dir) == []


async def test_the_nzb_is_deleted_from_disk_before_the_run_directory_is_removed(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[list[str]] = []
    original = NzbMonkeyRunner._collect_nzb

    def spy(nzb_dir: Path, outcome: RunOutcome, on_line: object) -> RunOutcome:
        result = original(nzb_dir, outcome, on_line)  # type: ignore[arg-type]
        seen.append(sorted(p.name for p in nzb_dir.iterdir()))
        return result

    monkeypatch.setattr(NzbMonkeyRunner, "_collect_nzb", staticmethod(spy))
    await _run(runner, spec)
    assert seen == [[]]


async def test_the_password_is_not_in_the_name_of_the_saved_file(
    runner: NzbMonkeyRunner, spec: RunSpec
) -> None:
    outcome, _ = await _run(runner, spec)
    assert outcome.nzb is not None
    assert REFERENCE_PASSWORD not in outcome.nzb.file_name


@pytest.mark.parametrize(
    ("behavior", "code"),
    [
        ({"no_nzb": True}, "nzb_missing"),
        ({"nzb_names": ["a.nzb", "b.nzb"]}, "nzb_multiple"),
        ({"no_nzb": True, "nzb_symlink": True}, "nzb_unsafe"),
        ({"no_nzb": True, "nzb_fifo": True}, "nzb_unsafe"),
        ({"no_nzb": True, "nzb_oversize": True}, "nzb_too_large"),
    ],
)
async def test_a_bad_nzb_directory_content_fails_the_run_and_cleans_up(
    runner: NzbMonkeyRunner,
    spec: RunSpec,
    fake_binary: FakeBinary,
    run_tmp_dir: Path,
    behavior: dict[str, object],
    code: str,
) -> None:
    fake_binary.configure(**behavior)
    outcome, lines = await _run(runner, spec)
    assert (outcome.status, outcome.nzb) == ("failed", None)
    assert any(level == "error" and code in message for level, message in lines)
    assert _leftovers(run_tmp_dir) == []


async def test_a_failed_binary_never_yields_an_nzb(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary
) -> None:
    fake_binary.configure(exit_code=1)  # the fake still wrote a file
    outcome, _ = await _run(runner, spec)
    assert (outcome.status, outcome.nzb) == ("failed", None)


async def test_the_nzbget_credentials_are_not_given_to_the_binary(
    runner: NzbMonkeyRunner, spec: RunSpec, fake_binary: FakeBinary
) -> None:
    await _run(runner, spec)
    config_text = fake_binary.record["config_text"]
    assert NZBGET_PASSWORD not in config_text
    assert "nzbget-user-fictif" not in config_text
    assert REFERENCE_PASSWORD not in config_text


def test_each_group_is_a_separate_argument(spec: RunSpec) -> None:
    """Regression: one "g1 g2" element made the binary search a single bogus group."""
    argv = build_argv("/bin/x", Path("/c/config.txt"), spec)
    start = argv.index("--group") + 1
    assert argv[start : start + len(spec.groups)] == list(spec.groups)


def test_no_argument_holds_several_groups(spec: RunSpec) -> None:
    argv = build_argv("/bin/x", Path("/c/config.txt"), spec)
    assert all(" " not in arg for arg in argv if arg.startswith("alt.binaries."))


def test_group_list_is_followed_by_an_option(spec: RunSpec) -> None:
    argv = build_argv("/bin/x", Path("/c/config.txt"), spec)
    after = argv.index("--group") + 1 + len(spec.groups)
    assert argv[after].startswith("--")


# --- optional reference password (R1.1) ----------------------------------------------------------


def _passwordless_spec(settings: AppSettings) -> RunSpec:
    request = RunRequest(
        subject="SUJET-FICTIF",
        title="T-FICTIF",
        groups=["a.b.example"],
        post_date="10.01.2026",
    )
    return prepare_run(request, settings, NOW)


def test_argv_has_no_password_option_without_a_password(settings: AppSettings) -> None:
    argv = build_argv("/bin/x", Path("/c/config.txt"), _passwordless_spec(settings))
    assert "--password" not in argv
    assert "-p" not in argv


def test_argv_keeps_the_other_options_without_a_password(settings: AppSettings) -> None:
    argv = build_argv("/bin/x", Path("/c/config.txt"), _passwordless_spec(settings))
    assert argv[1:] == [
        "--config", "/c/config.txt",
        "--subject", "SUJET-FICTIF",
        "--title", "T-FICTIF",
        "--group", "alt.binaries.example",
        "--date", "10.01.2026",
    ]  # fmt: skip


async def test_a_run_without_a_password_succeeds_and_passes_no_password(
    runner: NzbMonkeyRunner, settings: AppSettings, fake_binary: FakeBinary
) -> None:
    outcome, _ = await _run(runner, _passwordless_spec(settings))
    assert outcome.status == "succeeded"
    assert "--password" not in fake_binary.record["argv"]


async def test_a_run_without_a_password_still_masks_the_other_secrets(
    runner: NzbMonkeyRunner, settings: AppSettings, fake_binary: FakeBinary
) -> None:
    fake_binary.configure(echo_config_secrets=True)
    _, lines = await _run(runner, _passwordless_spec(settings))
    blob = "\n".join(message for _, message in lines)
    assert USENET_PASSWORD not in blob
    assert MASK in blob


def test_no_empty_secret_is_collected_without_a_password(settings: AppSettings) -> None:
    assert "" not in collect_secrets(_passwordless_spec(settings))


def test_build_argv_passes_the_timestamp_as_date(
    run_request: RunRequest, settings: AppSettings
) -> None:
    request = run_request.model_copy(update={"post_timestamp": 1768046400})
    argv = build_argv("/bin/x", Path("/c/config.txt"), prepare_run(request, settings, NOW))
    assert argv[argv.index("--date") + 1] == "1768046400"


async def test_timestamp_run_gets_one_hour_margins_in_the_config(
    runner: NzbMonkeyRunner,
    settings: AppSettings,
    run_request: RunRequest,
    fake_binary: FakeBinary,
) -> None:
    request = run_request.model_copy(update={"post_timestamp": 1768046400})
    await _run(runner, prepare_run(request, settings, NOW))
    record = fake_binary.record
    assert record["argv"][record["argv"].index("--date") + 1] == "1768046400"
    assert "\nhours = 1\n" in record["config_text"]
    assert "\nforward_hours = 1\n" in record["config_text"]


def test_prepare_run_rejects_a_future_post_timestamp(
    run_request: RunRequest, settings: AppSettings
) -> None:
    future = int(NOW.timestamp()) + 2 * 3600
    request = run_request.model_copy(update={"post_date": "12.01.2026", "post_timestamp": future})
    with pytest.raises(ValueError, match="future"):
        prepare_run(request, settings, NOW)


async def test_day_run_writes_the_configured_day_margins(
    runner: NzbMonkeyRunner,
    settings: AppSettings,
    run_request: RunRequest,
    fake_binary: FakeBinary,
) -> None:
    custom = settings.model_copy(
        update={"search_window": SearchWindowSettings(day_hours_back=12, day_hours_forward=2)}
    )
    await _run(runner, prepare_run(run_request, custom, NOW))
    config_text = fake_binary.record["config_text"]
    assert "\nhours = 12\n" in config_text
    assert "\nforward_hours = 2\n" in config_text


async def test_timestamp_run_writes_the_configured_timestamp_margins(
    runner: NzbMonkeyRunner,
    settings: AppSettings,
    run_request: RunRequest,
    fake_binary: FakeBinary,
) -> None:
    custom = settings.model_copy(
        update={
            "search_window": SearchWindowSettings(timestamp_hours_back=4, timestamp_hours_forward=2)
        }
    )
    request = run_request.model_copy(update={"post_timestamp": 1768046400})
    await _run(runner, prepare_run(request, custom, NOW))
    config_text = fake_binary.record["config_text"]
    assert "\nhours = 4\n" in config_text
    assert "\nforward_hours = 2\n" in config_text


def test_prepare_run_reads_the_margins_from_the_settings_it_is_given(
    run_request: RunRequest, settings: AppSettings
) -> None:
    custom = settings.model_copy(
        update={"search_window": SearchWindowSettings(day_hours_back=7, day_hours_forward=8)}
    )
    window = prepare_run(run_request, custom, NOW).window
    assert (window.hours_back, window.hours_forward) == (7, 8)


def test_the_sabnzbd_api_key_is_masked_in_the_output(settings: AppSettings) -> None:
    settings.sabnzbd = SabnzbdSettings(api_key=SecretStr("sab-key-fictive-runner"))
    assert "sab-key-fictive-runner" in collect_secrets(_passwordless_spec(settings))
