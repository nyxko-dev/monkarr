"""Runs nzb-monkey-go for one search, safely and one at a time.

Security properties (see docs/architecture.md and ADRs 0001, 0002):
- argv is a list, `shell=False`, stdin closed, fixed binary path;
- minimal environment, `HOME` and cwd are a per-run private directory (0700);
- `config.txt` (0600, holds the Usenet secrets) lives in that directory, and so does
  the `nzb/` sub-directory where the binary (target EXECUTE) saves the NZB it finds;
  the directory is removed in `finally` whatever happens (success, error, timeout, cancel);
- the NZB is read in memory and deleted at once (see nzb_file.py); it is never pushed
  by the binary: the queue worker sends it to NZBGet;
- the program output is redacted line by line before anything is emitted;
- a global one-run-at-a-time guard protects the Usenet connection quota.
"""

import asyncio
import codecs
import contextlib
import os
import shutil
import signal
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Literal

from app.nzb_file import NzbFileError, RetrievedNzb, read_single_nzb
from app.nzbmonkey_config import build_config, check_config
from app.redaction import EventLevel, LineAssembler, Redactor
from app.run_spec import RunSpec

ENV_BINARY = "MONKARR_NZBMONKEY_BIN"
ENV_TMP_DIR = "MONKARR_TMP_DIR"
ENV_TIMEOUT = "MONKARR_RUN_TIMEOUT_SECONDS"
DEFAULT_BINARY = "/usr/local/bin/nzb-monkey-go"
DEFAULT_TIMEOUT_SECONDS = 900.0
DEFAULT_KILL_GRACE_SECONDS = 5.0
CONFIG_FILENAME = "config.txt"
NZB_DIRNAME = "nzb"
CHILD_PATH: Final = "/usr/local/bin:/usr/bin:/bin"
READ_CHUNK = 4096

LineSink = Callable[[EventLevel, str], None]
RunStatus = Literal["succeeded", "failed", "cancelled", "timeout"]
"""How a run ended (a cancelled run raises `CancelledError` instead of returning an outcome)."""


class RunnerBusyError(Exception):
    """Another run is in progress (one at a time: Usenet connection quota)."""


@dataclass(frozen=True)
class RunnerConfig:
    binary_path: str = DEFAULT_BINARY
    tmp_dir: Path = Path(tempfile.gettempdir())
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    kill_grace_seconds: float = DEFAULT_KILL_GRACE_SECONDS

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> RunnerConfig:
        env = os.environ if environ is None else environ
        return cls(
            binary_path=env.get(ENV_BINARY, DEFAULT_BINARY),
            tmp_dir=Path(env.get(ENV_TMP_DIR, tempfile.gettempdir())),
            timeout_seconds=float(env.get(ENV_TIMEOUT, DEFAULT_TIMEOUT_SECONDS)),
        )


@dataclass(frozen=True)
class RunOutcome:
    """`nzb` is only set for a `succeeded` run: the binary exited 0 and left one valid file."""

    status: RunStatus
    exit_code: int | None
    nzb: RetrievedNzb | None = field(default=None, repr=False)


def build_argv(binary_path: str, config_path: Path, spec: RunSpec) -> list[str]:
    """argv of the binary: always `--date` (without it the direct search is skipped).

    There is no poster option in nzb-monkey-go; `--category` only if resolved;
    `--password` only if the release has one (the option is optional in the binary:
    it only uses `args.Password` when non-empty, R1.1).
    `--group` takes one argv element per group (`--group g1 g2`): the binary
    reads a list, and a single "g1 g2" element would be searched as ONE group
    named "g1 g2" (verified on v0.5.0, R6.10). Groups never start with "-"
    (R2.2), so the list cannot swallow the next option.
    """
    argv = [
        binary_path,
        "--config",
        str(config_path),
        "--subject",
        spec.subject,
        "--title",
        spec.title,
        *(
            ["--password", spec.reference_password.get_secret_value()]
            if spec.reference_password is not None
            else []
        ),
        "--group",
        *spec.groups,
        "--date",
        spec.window.date_argument,
    ]
    if spec.client_category:
        argv += ["--category", spec.client_category]
    return argv


def collect_secrets(spec: RunSpec) -> list[str]:
    """Every value that must never appear in the program output we forward."""
    settings = spec.settings
    secrets: list[str] = []
    if spec.reference_password is not None:
        secrets.append(spec.reference_password.get_secret_value())
    if settings.usenet.password:
        secrets.append(settings.usenet.password.get_secret_value())
    if settings.nzbget.password:
        secrets.append(settings.nzbget.password.get_secret_value())
    if settings.sabnzbd.api_key:
        secrets.append(settings.sabnzbd.api_key.get_secret_value())
    secrets += [settings.usenet.username or "", settings.nzbget.username or ""]
    # The download client credentials never reach the binary; they stay masked as a precaution.
    return [s for s in secrets if s]


class NzbMonkeyRunner:
    """Launches nzb-monkey-go; at most one run at a time."""

    def __init__(self, config: RunnerConfig) -> None:
        self._config = config
        self._busy = False

    @property
    def busy(self) -> bool:
        return self._busy

    async def run(
        self,
        spec: RunSpec,
        on_line: LineSink,
        on_started: Callable[[], None] | None = None,
    ) -> RunOutcome:
        """Execute one run and return its outcome.

        Raises RunnerBusyError if a run is in progress, ConfigGenerationError if
        the settings are incomplete or unsafe, and re-raises CancelledError after
        having stopped the process and removed the temporary directory.
        """
        if self._busy:
            raise RunnerBusyError("a run is already in progress")
        self._busy = True
        run_dir: Path | None = None
        try:
            check_config(spec.settings, spec.window)  # fail before creating anything
            run_dir = self._make_run_dir()
            # Created here, private: if missing, the binary would create it itself (0755).
            nzb_dir = run_dir / NZB_DIRNAME
            nzb_dir.mkdir(mode=0o700)
            config_text = build_config(spec.settings, spec.window, nzb_dir)
            config_path = run_dir / CONFIG_FILENAME
            self._write_private(config_path, config_text)
            del config_text
            argv = build_argv(self._config.binary_path, config_path, spec)
            redactor = Redactor(collect_secrets(spec))
            outcome = await self._execute(argv, run_dir, redactor, on_line, on_started)
            if outcome.status == "succeeded":
                outcome = self._collect_nzb(nzb_dir, outcome, on_line)
            return outcome
        finally:
            if run_dir is not None:
                shutil.rmtree(run_dir, ignore_errors=True)
            self._busy = False

    def _make_run_dir(self) -> Path:
        self._config.tmp_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Absolute: the binary needs an absolute `nzbsavepath` (relative ones are joined to HOME).
        tmp_dir = self._config.tmp_dir.resolve()
        run_dir = Path(tempfile.mkdtemp(prefix="monkarr-run-", dir=tmp_dir))
        run_dir.chmod(0o700)
        return run_dir

    @staticmethod
    def _collect_nzb(nzb_dir: Path, outcome: RunOutcome, on_line: LineSink) -> RunOutcome:
        """Read the NZB the binary saved; a missing or unsafe file turns the run into a failure."""
        try:
            return RunOutcome("succeeded", outcome.exit_code, read_single_nzb(nzb_dir))
        except NzbFileError as error:
            on_line("error", f"{error.message} ({error.code})")
            return RunOutcome("failed", outcome.exit_code)

    @staticmethod
    def _write_private(path: Path, content: str) -> None:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)

    async def _execute(
        self,
        argv: list[str],
        run_dir: Path,
        redactor: Redactor,
        on_line: LineSink,
        on_started: Callable[[], None] | None,
    ) -> RunOutcome:
        env = {"HOME": str(run_dir), "PATH": CHILD_PATH, "TZ": "UTC"}
        try:
            process = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                env=env,
                cwd=run_dir,
                start_new_session=True,
            )
        except OSError:
            on_line("error", "Unable to start nzb-monkey-go")
            return RunOutcome("failed", None)
        if on_started is not None:
            on_started()
        try:
            async with asyncio.timeout(self._config.timeout_seconds):
                await self._pump(process, redactor, on_line)
                code = await process.wait()
        except TimeoutError:
            await self._terminate(process)
            on_line("error", "The run exceeded the time limit and was stopped")
            return RunOutcome("timeout", None)
        except BaseException:  # includes CancelledError: stop the process, then propagate
            await self._terminate(process)
            raise
        return RunOutcome("succeeded" if code == 0 else "failed", code)

    @staticmethod
    async def _pump(
        process: asyncio.subprocess.Process, redactor: Redactor, on_line: LineSink
    ) -> None:
        """Read the merged output, redact it line by line, emit sanitized lines."""
        assert process.stdout is not None  # noqa: S101 - PIPE requested above
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        assembler = LineAssembler(guard=redactor.max_secret_length)

        def emit(raw_lines: list[str]) -> None:
            for raw in raw_lines:
                sanitized = redactor.sanitize(raw)
                if sanitized is not None:
                    on_line(*sanitized)

        while chunk := await process.stdout.read(READ_CHUNK):
            emit(assembler.feed(decoder.decode(chunk)))
        emit(assembler.feed(decoder.decode(b"", final=True)))
        emit(assembler.flush())

    async def _terminate(self, process: asyncio.subprocess.Process) -> None:
        """SIGTERM the process group, then SIGKILL after a grace period."""
        if process.returncode is None:
            self._signal_group(process, signal.SIGTERM)
            try:
                await asyncio.wait_for(process.wait(), self._config.kill_grace_seconds)
            except TimeoutError:
                self._signal_group(process, signal.SIGKILL)
                await process.wait()

    @staticmethod
    def _signal_group(process: asyncio.subprocess.Process, sig: signal.Signals) -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, sig)
