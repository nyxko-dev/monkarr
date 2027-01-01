"""nzb-monkey-go configuration generation (direct search only).

Only the keys verified on the real binary are emitted (v0.5.0, see
docs/decisions/0002-nzb-monkey-go-options.md). Text values are written as
double-quoted strings; a value that could break out of the quotes or the line
(quote, backslash, control character) is refused rather than escaped, since the
binary's escape handling is unverified.
Generation fails when a required setting is missing: there is never a fallback
to another search engine.

The binary only retrieves the NZB (target EXECUTE: it saves the file into a
directory Monkarr created); Monkarr sends it to NZBGet itself after the user's
review. The NZBGet credentials are therefore not written to the configuration.
"""

from pathlib import Path

from app.search_window import SearchWindow
from app.settings_models import AppSettings

ConfigValue = str | int | bool


class ConfigGenerationError(Exception):
    """The configuration cannot be generated. Messages never contain values."""


def _render(value: ConfigValue, key: str) -> str:
    if isinstance(value, bool):  # before int: bool is an int subclass
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if '"' in value or "\\" in value:
        raise ConfigGenerationError(f"unsupported character (quote or backslash) in '{key}'")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F or ch in "  \x85" for ch in value):
        raise ConfigGenerationError(f"unsupported control character in '{key}'")
    return f'"{value}"'


def _missing_settings(settings: AppSettings) -> list[str]:
    usenet = settings.usenet
    missing: list[str] = []
    if not usenet.host:
        missing.append("usenet.host")
    if not usenet.username:
        missing.append("usenet.username")
    if usenet.password is None:
        missing.append("usenet.password")
    return missing


def check_config(settings: AppSettings, window: SearchWindow) -> None:
    """Raise ConfigGenerationError if a run could not be configured (cheap, writes nothing)."""
    missing = _missing_settings(settings)
    if missing:
        raise ConfigGenerationError("missing settings: " + ", ".join(missing))
    if window.hours_back < 1 or window.hours_forward < 1:
        raise ConfigGenerationError("invalid search window")


def build_config(settings: AppSettings, window: SearchWindow, nzb_save_path: Path) -> str:
    """Return the config.txt content for one run.

    `nzb_save_path` must be an existing absolute directory (created by the caller,
    private): if it did not exist the binary would create it itself, readable by others.

    Raises ConfigGenerationError if the Usenet provider is not fully configured
    or a value cannot be written safely.
    """
    check_config(settings, window)
    if not nzb_save_path.is_absolute():
        raise ConfigGenerationError("the NZB save path must be absolute")
    usenet = settings.usenet
    assert usenet.password is not None  # noqa: S101 - guaranteed by check_config

    sections: list[tuple[str, list[tuple[str, ConfigValue]]]] = [
        (
            "GENERAL",
            [
                ("target", "EXECUTE"),
                ("categorize", "off"),
                # 0 is ignored by the binary (it waits 10 s): 1 is the shortest effective wait.
                ("success_wait_time", 1),
                ("error_wait_time", 1),
                ("debug", False),
            ],
        ),
        (
            "EXECUTE",
            [
                # The password would end up in the file name (`{{password}}`) otherwise.
                ("passtofile", False),
                ("passtoclipboard", False),
                ("nzbsavepath", str(nzb_save_path)),
                ("category_folder", False),
                ("dontexecute", True),
                ("save_as_zip", False),
                ("clean_up_enable", False),
                ("clean_up_max_age", 2),
            ],
        ),
        (
            "NZBCheck",
            [
                ("skip_failed", True),
                ("max_missing_segments_percent", 1),
                ("max_missing_files", 1),
                ("best_nzb", True),
            ],
        ),
        (
            "SEARCHENGINES",
            [
                ("nzbindex", 0),
                ("nzbking", 0),
                ("binsearch", 0),
                ("easynews", 0),
                ("directsearch", 1),
            ],
        ),
        (
            "DIRECTSEARCH",
            [
                ("host", usenet.host or ""),
                ("port", usenet.port),
                ("ssl", usenet.ssl),
                ("username", usenet.username or ""),
                ("password", usenet.password.get_secret_value()),
                ("connections", usenet.connections),
                ("hours", window.hours_back),
                ("forward_hours", window.hours_forward),
                ("step", 20000),
                ("overview_timeout", settings.search_window.overview_timeout),
                ("overview_retries", settings.search_window.overview_retries),
                ("skip", True),
                ("first_group_only", False),
                ("use_ansi_codes", False),
                ("show_counter", False),
                ("one_instance_only", True),
            ],
        ),
    ]
    lines: list[str] = []
    for name, entries in sections:
        lines.append(f"[{name}]")
        lines.extend(f"{key} = {_render(value, key)}" for key, value in entries)
        lines.append("")
    return "\n".join(lines)
