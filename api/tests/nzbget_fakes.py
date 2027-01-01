"""A scripted NZBGet JSON-RPC transport for the download progress tests (no network)."""

import json
from dataclasses import dataclass, field
from typing import Any

from app.api_models import ConnectionDiagnostic
from app.nzbget_rpc import RpcReply
from app.settings_models import NzbgetSettings

GIB = 2**30


def queue_item(nzbget_id: int = 12, **fields: Any) -> dict[str, Any]:
    """A `listgroups` entry: 1 GiB total, half remaining, downloading."""
    item: dict[str, Any] = {
        "NZBID": nzbget_id,
        "NZBName": "T-FICTIF",
        "Status": "DOWNLOADING",
        "FileSizeLo": GIB,
        "FileSizeHi": 0,
        "RemainingSizeLo": GIB // 2,
        "RemainingSizeHi": 0,
        "DownloadedSizeLo": GIB // 2,
        "DownloadedSizeHi": 0,
        "Health": 1000,
        "CriticalHealth": 900,
        "PostInfoText": "",
        "PostStageProgress": 0,
        "MessageCount": 0,
    }
    item.update(fields)
    return item


def history_item(nzbget_id: int = 12, status: str = "SUCCESS/ALL", **fields: Any) -> dict[str, Any]:
    """A `history` entry."""
    item: dict[str, Any] = {
        "NZBID": nzbget_id,
        "Name": "T-FICTIF",
        "Status": status,
        "FileSizeLo": GIB,
        "FileSizeHi": 0,
        "DownloadedSizeLo": GIB,
        "DownloadedSizeHi": 0,
        "Health": 1000,
        "MessageCount": 0,
    }
    item.update(fields)
    return item


@dataclass
class FakeNzbget:
    """Answers `version`, `listgroups`, `history`, `status`, `loadlog` and `editqueue` like
    NZBGet; records calls."""

    queue: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    status: dict[str, Any] = field(default_factory=lambda: {"DownloadRateLo": 1_000_000})
    log: list[dict[str, Any]] = field(default_factory=list)
    edit_result: bool = True
    """What `editqueue` answers (NZBGet answers false when it cannot apply the command)."""
    failures: dict[str, ConnectionDiagnostic] = field(default_factory=dict)
    """Method name -> diagnostic returned instead of a reply (a network failure)."""
    raw_bodies: dict[str, bytes] = field(default_factory=dict)
    calls: list[tuple[str, list[Any]]] = field(default_factory=list)
    settings_seen: list[NzbgetSettings] = field(default_factory=list)
    max_bytes_seen: dict[str, int] = field(default_factory=dict)
    version: str = "26.3"

    async def __call__(
        self, settings: NzbgetSettings, payload: bytes, timeout: float, *, max_bytes: int
    ) -> RpcReply:
        request = json.loads(payload)
        method, params = request["method"], request["params"]
        assert request["version"] == "1.1"
        self.calls.append((method, params))
        self.settings_seen.append(settings)
        self.max_bytes_seen[method] = max_bytes
        if method in self.failures:
            return RpcReply(self.failures[method])
        if method in self.raw_bodies:
            return RpcReply("ok", self.raw_bodies[method], 200)
        results: dict[str, Any] = {
            "listgroups": self.queue,
            "history": self.history,
            "status": self.status,
            "loadlog": self.log,
            "editqueue": self.edit_result,
            "version": self.version,
        }
        body = json.dumps({"version": "1.1", "id": 0, "result": results[method]}).encode()
        return RpcReply("ok", body, 200)

    @property
    def methods(self) -> list[str]:
        return [method for method, _ in self.calls]

    @property
    def edits(self) -> list[list[Any]]:
        """The params of every `editqueue` call, in order."""
        return [params for method, params in self.calls if method == "editqueue"]
