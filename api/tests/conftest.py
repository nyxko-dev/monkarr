"""Shared fixtures: a fake nzb-monkey-go executable and synthetic settings.

The fake binary never touches the network. It records how it was called
(argv, env, cwd, config file mode and content) next to itself and replays a
scripted behavior, so runner tests can assert on both sides.
"""

import json
import stat
import sys
import textwrap
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.runner import NzbMonkeyRunner, RunnerConfig
from app.schemas import RunRequest
from app.settings_models import AppSettings, NzbgetSettings, UsenetSettings

REFERENCE_PASSWORD = "MDP-FICTIF"
USENET_PASSWORD = "usenet-pass-fictif"
NZBGET_PASSWORD = "nzbget-pass-fictif"

FAKE_BINARY_SOURCE = textwrap.dedent(
    """\
    #!{python}
    import json, os, re, signal, sys, time
    from pathlib import Path

    here = Path(__file__).resolve().parent
    behavior = json.loads((here / "behavior.json").read_text())
    argv = sys.argv[1:]
    config_path = Path(argv[argv.index("--config") + 1])
    config_stat = config_path.stat()
    record = {{
        "argv": argv,
        "env": dict(os.environ),
        "cwd": os.getcwd(),
        "config_path": str(config_path),
        "config_mode": config_stat.st_mode & 0o777,
        "config_dir_mode": config_path.parent.stat().st_mode & 0o777,
        "config_text": config_path.read_text(),
        "stdin_is_tty": sys.stdin.isatty(),
        "save_dir_exists": Path(
            [l.split(" = ", 1)[1] for l in config_path.read_text().splitlines()
             if l.startswith("nzbsavepath")][0].strip('"')
        ).is_dir(),
    }}
    (here / "record.json").write_text(json.dumps(record))
    # Like the real binary: --date is DD.MM.YYYY or a 10-digit Unix timestamp.
    date_value = argv[argv.index("--date") + 1] if "--date" in argv else ""
    if not (re.fullmatch(r"[0-3]\\d\\.[0-1]\\d\\.(?:19|20)\\d\\d", date_value)
            or re.fullmatch(r"[1-9]\\d{{9}}", date_value)):
        sys.stderr.write("invalid --date\\n")
        sys.exit(2)
    if behavior.get("ignore_sigterm"):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)

    def out(text):
        sys.stdout.write(text)
        sys.stdout.flush()

    password = argv[argv.index("--password") + 1] if "--password" in argv else ""
    title = argv[argv.index("--title") + 1]
    kv_config = dict(
        l.split(" = ", 1) for l in record["config_text"].splitlines() if " = " in l
    )
    save_dir = Path(kv_config["nzbsavepath"].strip('"'))
    names = behavior.get("nzb_names")
    if names is None:
        names = [] if behavior.get("no_nzb") else [title + ".nzb"]
    nzb_text = behavior.get("nzb_content", "").replace("@@PASSWORD@@", password)
    for name in names:
        (save_dir / name).write_text(nzb_text)
    if behavior.get("nzb_symlink"):
        os.symlink("/etc/hostname", save_dir / "link.nzb")
    if behavior.get("nzb_fifo"):
        os.mkfifo(save_dir / "fifo.nzb")
    if behavior.get("nzb_oversize"):
        with open(save_dir / "big.nzb", "wb") as big:
            big.truncate(64 * 1024 * 1024 + 1)
    out("NZB Monkey Go v0.3.3\\n\\nArguments provided:\\n")
    out("Title:    " + argv[argv.index("--title") + 1] + "\\n")
    out("Header:   " + argv[argv.index("--subject") + 1] + "\\n")
    if password:
        out("Password: " + password + "\\n")
    start = argv.index("--group") + 1
    groups = []
    while start < len(argv) and not argv[start].startswith("--"):
        groups.append(argv[start])
        start += 1
    out("Groups:   " + ", ".join(groups) + "\\n")
    out("\\nSearching on NZB direct search ...\\n")
    for line in behavior.get("extra_lines", []):
        out(line.replace("{{REFERENCE}}", password) + "\\n")
    if behavior.get("echo_config_secrets"):
        kv = dict(
            l.split(" = ", 1) for l in record["config_text"].splitlines() if " = " in l
        )
        out('WARNING:  auth failed for user ' + kv["username"].strip('"') + "\\n")
        out("WARNING:  bad pass " + kv["password"].strip('"') + " end\\n")
    out("ERROR:    No results found for header 'X'\\n")
    if behavior.get("hang"):
        time.sleep(600)
    time.sleep(behavior.get("sleep", 0))
    out("\\x1b[G\\x1b[K   Ending program in 1 seconds \\x1b[G\\x1b[K   Ending program in 0 seconds .")
    sys.exit(behavior.get("exit_code", 0))
    """
)


NZB_DOCTYPE = (
    '<!DOCTYPE nzb PUBLIC "-//newzBin//DTD NZB 1.1//EN" '
    '"http://www.newzbin.com/DTD/nzb/nzb-1.1.dtd">'
)


def sample_nzb(
    *,
    doctype: str | None = NZB_DOCTYPE,
    namespace: str | None = "http://www.newzbin.com/DTD/2003/nzb",
    meta: str = '<meta type="title">T-FICTIF</meta><meta type="password">@@PASSWORD@@</meta>',
    files: str | None = None,
) -> str:
    """A small NZB like the ones nzb-monkey-go writes (fictitious posts, `.invalid` posters)."""
    ns = f' xmlns="{namespace}"' if namespace else ""
    body = (
        files
        if files is not None
        else (
            '<file poster="poster-a@example.invalid" date="1768000000" '
            'subject="[1/2] - &quot;video.mkv&quot; yEnc (1/2)">'
            "<groups><group>alt.binaries.example</group><group>alt.binaries.example.series</group>"
            '</groups><segments><segment bytes="500000" number="1">a@x.invalid</segment>'
            '<segment bytes="250000" number="2">b@x.invalid</segment></segments></file>'
            '<file poster="poster-b@example.invalid" date="1767990000" '
            'subject="[2/2] - &quot;video.vol0+1.par2&quot; yEnc (1/1)">'
            "<groups><group>alt.binaries.example</group></groups>"
            '<segments><segment bytes="1000" number="1">c@x.invalid</segment></segments></file>'
        )
    )
    declaration = '<?xml version="1.0" encoding="UTF-8"?>\n'
    return f"{declaration}{doctype or ''}\n<nzb{ns}><head>{meta}</head>{body}</nzb>\n"


@dataclass
class FakeBinary:
    path: Path
    directory: Path

    def configure(self, **behavior: Any) -> None:
        """Script the fake; by default it saves a valid NZB (see `sample_nzb`) like the real one."""
        behavior.setdefault("nzb_content", sample_nzb())
        (self.directory / "behavior.json").write_text(json.dumps(behavior))

    @property
    def record(self) -> dict[str, Any]:
        data: dict[str, Any] = json.loads((self.directory / "record.json").read_text())
        return data

    @property
    def has_record(self) -> bool:
        return (self.directory / "record.json").exists()


@pytest.fixture
def fake_binary(tmp_path: Path) -> FakeBinary:
    directory = tmp_path / "fakebin"
    directory.mkdir()
    path = directory / "nzb-monkey-go"
    path.write_text(FAKE_BINARY_SOURCE.format(python=sys.executable))
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    binary = FakeBinary(path=path, directory=directory)
    binary.configure()
    return binary


@pytest.fixture
def run_tmp_dir(tmp_path: Path) -> Path:
    return tmp_path / "runs"


@pytest.fixture
def runner_config_factory(
    fake_binary: FakeBinary, run_tmp_dir: Path
) -> Callable[..., RunnerConfig]:
    def make(**overrides: Any) -> RunnerConfig:
        params: dict[str, Any] = {
            "binary_path": str(fake_binary.path),
            "tmp_dir": run_tmp_dir,
            "timeout_seconds": 20.0,
            "kill_grace_seconds": 0.5,
        }
        params.update(overrides)
        return RunnerConfig(**params)

    return make


@pytest.fixture
def runner(runner_config_factory: Callable[..., RunnerConfig]) -> NzbMonkeyRunner:
    return NzbMonkeyRunner(runner_config_factory())


@pytest.fixture
def settings() -> AppSettings:
    return AppSettings(
        usenet=UsenetSettings(
            host="news.example.invalid",
            username="usenet-user-fictif",
            password=SecretStr(USENET_PASSWORD),
        ),
        nzbget=NzbgetSettings(username="nzbget-user-fictif", password=SecretStr(NZBGET_PASSWORD)),
    )


@pytest.fixture
def run_request() -> RunRequest:
    return RunRequest(
        subject="SUJET-FICTIF",
        title="T-FICTIF",
        groups=["a.b.example", "alt.binaries.example.series"],
        reference_password=SecretStr(REFERENCE_PASSWORD),
        category_target="sonarr",
        post_date="10.01.2026",
    )
