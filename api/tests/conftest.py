"""Shared fixtures: a fake search engine and synthetic settings.

The fake search never touches the network. It records the `RunSpec` of every run and replays a
scripted behavior, so queue tests can assert on both sides.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pytest
from pydantic import SecretStr

from app.nzb_file import RetrievedNzb
from app.redaction import Redactor
from app.run_spec import RunSpec
from app.schemas import RunRequest
from app.search_runner import LineSink, RunOutcome, RunStatus
from app.settings_models import AppSettings, NzbgetSettings, UsenetSettings

REFERENCE_PASSWORD = "MDP-FICTIF"
USENET_PASSWORD = "usenet-pass-fictif"
NZBGET_PASSWORD = "nzbget-pass-fictif"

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
    """A small NZB like the ones the search writes (fictitious posts, `.invalid` posters)."""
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


def _secrets(spec: RunSpec) -> list[str]:
    usenet = spec.settings.usenet
    values = [
        spec.reference_password.get_secret_value() if spec.reference_password else "",
        usenet.password.get_secret_value() if usenet.password else "",
        usenet.username or "",
    ]
    return [value for value in values if value]


def _fill(line: str, spec: RunSpec) -> str:
    usenet = spec.settings.usenet
    return (
        line.replace(
            "{REFERENCE}",
            spec.reference_password.get_secret_value() if spec.reference_password else "",
        )
        .replace("{USENET_USER}", usenet.username or "")
        .replace("{USENET_PASSWORD}", usenet.password.get_secret_value() if usenet.password else "")
    )


@dataclass
class FakeSearch:
    """A scripted `SearchRunner`: records every `RunSpec` it receives and replays a behavior.

    By default a run succeeds with a valid NZB (see `sample_nzb`, its password placeholder is
    replaced by the reference password of the run). It never touches the network.
    """

    specs: list[RunSpec] = field(default_factory=list)
    behavior: dict[str, Any] = field(default_factory=dict)
    _busy: bool = False

    def configure(self, **behavior: Any) -> None:
        """Script the next runs: `no_nzb`, `sleep` (seconds), `hang`, `status`, `lines`
        (`{REFERENCE}`, `{USENET_USER}` and `{USENET_PASSWORD}` are filled in), `nzb_content`."""
        self.behavior = behavior

    @property
    def busy(self) -> bool:
        return self._busy

    @property
    def spec(self) -> RunSpec:
        """The spec of the last run."""
        return self.specs[-1]

    @property
    def password(self) -> str | None:
        """The reference password of the last run."""
        secret = self.spec.reference_password
        return secret.get_secret_value() if secret else None

    @property
    def has_record(self) -> bool:
        """True once a run started."""
        return bool(self.specs)

    async def run(
        self,
        spec: RunSpec,
        on_line: LineSink,
        on_started: Callable[[], None] | None = None,
    ) -> RunOutcome:
        self.specs.append(spec)
        self._busy = True
        try:
            if on_started is not None:
                on_started()
            redactor = Redactor(_secrets(spec))
            on_line("info", "Searching the Usenet server")
            for line in self.behavior.get("lines", []):
                # Like the real engine: every line is masked before it reaches the sink.
                on_line("info", redactor.clean(_fill(line, spec)))
            if self.behavior.get("hang"):
                await asyncio.sleep(3600)
            await asyncio.sleep(self.behavior.get("sleep", 0))
            status: RunStatus = self.behavior.get("status", "succeeded")
            if status != "succeeded":
                return RunOutcome(status)
            if self.behavior.get("no_nzb"):
                on_line("error", "No results found in the search window")
                return RunOutcome("failed")
            password = spec.reference_password.get_secret_value() if spec.reference_password else ""
            content = self.behavior.get("nzb_content", sample_nzb()).replace(
                "@@PASSWORD@@", password
            )
            return RunOutcome(
                "succeeded", RetrievedNzb(file_name=f"{spec.title}.nzb", content=content.encode())
            )
        finally:
            self._busy = False


@pytest.fixture
def fake_search() -> FakeSearch:
    return FakeSearch()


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
