"""What the queue worker needs from the search engine (R6, R24).

The engine is the native Usenet search (`usenet.engine.NativeSearchRunner`, ADR 0002). The
worker only knows this contract: one run at a time, redacted lines through the sink, an
outcome whose NZB is held in memory, cancellation through `CancelledError`.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol

from app.nzb_file import RetrievedNzb
from app.redaction import EventLevel
from app.run_spec import RunSpec
from app.settings_models import AppSettings

ENV_TIMEOUT = "MONKARR_RUN_TIMEOUT_SECONDS"
DEFAULT_TIMEOUT_SECONDS = 900.0

LineSink = Callable[[EventLevel, str], None]
RunStatus = Literal["succeeded", "failed", "cancelled", "timeout"]
"""How a run ended (a cancelled run raises `CancelledError` instead of returning an outcome)."""


class RunnerBusyError(Exception):
    """Another run is in progress (one at a time: Usenet connection quota)."""


class UsenetNotConfiguredError(Exception):
    """The Usenet provider is incomplete. Messages never contain values."""


@dataclass(frozen=True)
class RunOutcome:
    """`nzb` is only set for a `succeeded` run."""

    status: RunStatus
    nzb: RetrievedNzb | None = field(default=None, repr=False)


def check_usenet_configured(settings: AppSettings) -> None:
    """Raise UsenetNotConfiguredError when host, user name or password is missing (R6.2)."""
    usenet = settings.usenet
    missing: list[str] = []
    if not usenet.host:
        missing.append("usenet.host")
    if not usenet.username:
        missing.append("usenet.username")
    if usenet.password is None:
        missing.append("usenet.password")
    if missing:
        raise UsenetNotConfiguredError("missing settings: " + ", ".join(missing))


class SearchRunner(Protocol):
    @property
    def busy(self) -> bool: ...

    async def run(
        self,
        spec: RunSpec,
        on_line: LineSink,
        on_started: Callable[[], None] | None = None,
    ) -> RunOutcome: ...
