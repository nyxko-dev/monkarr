"""Application version and author, read from `pyproject.toml` (ADR 0009).

For a tagged build the GitLab CI writes the git tag into `api/pyproject.toml` and
`web/package.json` (`scripts/set-version.sh`) before building the image, which
ships `pyproject.toml` next to the `app` package. The repository keeps the
placeholder `0.0.0-dev`, shown as "dev". The nzb-monkey-go version still comes
from MONKARR_NZBMONKEY_VERSION (set by the image).
"""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

ENV_NZBMONKEY_VERSION = "MONKARR_NZBMONKEY_VERSION"
ENV_PYPROJECT = "MONKARR_PYPROJECT"
DEFAULT_PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"
DEV_PLACEHOLDER = "0.0.0-dev"
DEFAULT_VERSION = "dev"
UNKNOWN_VERSION = "unknown"
MAX_AUTHOR_LENGTH = 100

# A git tag usable as a Docker tag: starts with an alphanumeric, then [A-Za-z0-9._+-].
_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$")


@dataclass(frozen=True)
class ProjectInfo:
    """What the "About" dialog shows about the application itself."""

    version: str
    author: str | None


def parse_version(raw: str | None, default: str, name: str) -> str:
    """Validate a version string; empty means `default`.

    Raises ValueError for a malformed value (it is displayed in the UI).
    """
    value = (raw or "").strip()
    if not value:
        return default
    if not _VERSION_RE.fullmatch(value):
        raise ValueError(f"{name} must look like a version tag (e.g. v1.2.3 or 1.2.3-rc1)")
    return value


def _author(project: dict[str, object]) -> str | None:
    """Names of `[project].authors`, comma-separated; None when absent or unusable."""
    authors = project.get("authors")
    if not isinstance(authors, list):
        return None
    names: list[str] = []
    for entry in authors:
        name = entry.get("name") if isinstance(entry, dict) else None
        if isinstance(name, str) and name.strip() and name.isprintable():
            names.append(name.strip())
    text = ", ".join(names)
    return text[:MAX_AUTHOR_LENGTH] if text else None


def read_project_info(path: Path) -> ProjectInfo:
    """Read version and author from a `pyproject.toml` (rules R21.1, R21.2).

    A missing file or version gives "dev" (a source checkout without the file);
    the placeholder `0.0.0-dev` gives "dev"; any other version must look like a
    tag, else ValueError (the application refuses to start, as for a bad tag).
    """
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ProjectInfo(DEFAULT_VERSION, None)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"{path.name} cannot be read: {type(exc).__name__}") from None
    project = data.get("project")
    if not isinstance(project, dict):
        return ProjectInfo(DEFAULT_VERSION, None)
    raw = project.get("version")
    if raw is not None and not isinstance(raw, str):
        raise ValueError("pyproject.toml version must be a string")
    version = (
        DEFAULT_VERSION
        if raw == DEV_PLACEHOLDER
        else parse_version(raw, DEFAULT_VERSION, "pyproject.toml version")
    )
    return ProjectInfo(version, _author(project))
