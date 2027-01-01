"""A scripted SABnzbd API transport for the SABnzbd tests (no network). Everything is fictional."""

import json
from dataclasses import dataclass, field
from typing import Any

from app.api_models import ConnectionDiagnostic
from app.client_http import RpcReply
from app.sabnzbd_http import SabRequest
from app.settings_models import SabnzbdSettings

NZO_ID = "SABnzbd_nzo_fictif01"
API_KEY = "sab-api-key-fictive-0123456789"


def queue_slot(nzo_id: str = NZO_ID, **fields: Any) -> dict[str, Any]:
    """A `queue` slot: 1024 MB total, half left, downloading."""
    slot: dict[str, Any] = {
        "nzo_id": nzo_id,
        "filename": "T-FICTIF",
        "status": "Downloading",
        "mb": "1024.00",
        "mbleft": "512.00",
        "mbmissing": "0.0",
        "percentage": "50",
        "timeleft": "0:08:32",
        "labels": [],
        "cat": "tv",
    }
    slot.update(fields)
    return slot


def history_slot(nzo_id: str = NZO_ID, status: str = "Completed", **fields: Any) -> dict[str, Any]:
    """A `history` slot."""
    slot: dict[str, Any] = {
        "nzo_id": nzo_id,
        "name": "T-FICTIF",
        "status": status,
        "bytes": 2**30,
        "downloaded": 2**30,
        "fail_message": "",
        "stage_log": [],
        "action_line": "",
        "completed": 1768251600,
    }
    slot.update(fields)
    return slot


@dataclass
class FakeSabnzbd:
    """Answers `queue`, `history`, `addfile`, `cancel_pp`, `version` and `get_cats` like SABnzbd;
    records every call."""

    queue: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    kbpersec: str = "1000.00"
    queue_paused: bool = False
    add_reply: dict[str, Any] = field(default_factory=lambda: {"status": True, "nzo_ids": [NZO_ID]})
    edit_reply: dict[str, Any] | None = None
    """What a delete or a `cancel_pp` answers (default: success with the id)."""
    version: str = "5.2.1"
    failures: dict[str, ConnectionDiagnostic] = field(default_factory=dict)
    """Mode -> diagnostic returned instead of a reply (a network failure)."""
    replies: dict[str, dict[str, Any]] = field(default_factory=dict)
    """Mode -> JSON answered instead of the scripted one."""
    calls: list[SabRequest] = field(default_factory=list)
    settings_seen: list[SabnzbdSettings] = field(default_factory=list)

    async def __call__(
        self, settings: SabnzbdSettings, request: SabRequest, timeout: float, *, max_bytes: int
    ) -> RpcReply:
        self.calls.append(request)
        self.settings_seen.append(settings)
        mode = request.mode
        if mode in self.failures:
            return RpcReply(self.failures[mode])
        if mode in self.replies:
            return _reply(self.replies[mode])
        params = dict(request.params)
        if mode == "queue" and params.get("name") == "delete":
            return _reply(self.edit_reply or {"status": True, "nzo_ids": [params["value"]]})
        if mode == "cancel_pp":
            return _reply(self.edit_reply or {"status": True, "nzo_ids": [params["value"]]})
        answers: dict[str, dict[str, Any]] = {
            "queue": {
                "queue": {
                    "kbpersec": self.kbpersec,
                    "paused": self.queue_paused,
                    "slots": self.queue,
                }
            },
            "history": {"history": {"slots": self.history}},
            "addfile": self.add_reply,
            "version": {"version": self.version},
            "get_cats": {"categories": ["*", "movies", "tv"]},
        }
        return _reply(answers[mode])

    @property
    def modes(self) -> list[str]:
        return [request.mode for request in self.calls]

    def params_of(self, mode: str) -> list[dict[str, str]]:
        """The parameters of every call of `mode`, in order."""
        return [dict(request.params) for request in self.calls if request.mode == mode]


def _reply(data: dict[str, Any]) -> RpcReply:
    return RpcReply("ok", json.dumps(data).encode(), 200)
