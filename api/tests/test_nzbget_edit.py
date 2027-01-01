"""NZBGet `editqueue` calls that stop a download (ADR 0020): command, body, reply parsing."""

import json
from typing import Any

import pytest

from app.download_models import DownloadPhase
from app.nzbget_edit import EDIT_TIMEOUT_SECONDS, build_edit_body, stop_command, stop_download
from app.nzbget_rpc import RpcReply
from app.settings_models import NzbgetSettings


class _Transport:
    def __init__(self, reply: RpcReply) -> None:
        self.reply = reply
        self.calls: list[tuple[bytes, float, int]] = []

    async def __call__(
        self, settings: NzbgetSettings, payload: bytes, timeout: float, *, max_bytes: int
    ) -> RpcReply:
        self.calls.append((payload, timeout, max_bytes))
        return self.reply


def _ok(result: Any) -> RpcReply:
    return RpcReply("ok", json.dumps({"version": "1.1", "id": 0, "result": result}).encode(), 200)


@pytest.mark.parametrize("phase", [None, "queued", "downloading", "paused"])
def test_a_download_in_the_queue_is_stopped_with_group_delete(phase: DownloadPhase | None) -> None:
    assert stop_command(phase) == "GroupDelete"


def test_a_download_in_post_processing_is_stopped_with_post_delete() -> None:
    assert stop_command("post_processing") == "PostDelete"


def test_the_body_is_the_editqueue_call_with_an_empty_param_and_the_nzbid() -> None:
    assert json.loads(build_edit_body("GroupDelete", 41)) == {
        "version": "1.1",
        "id": 0,
        "method": "editqueue",
        "params": ["GroupDelete", "", [41]],
    }


async def test_a_true_reply_is_ok() -> None:
    transport = _Transport(_ok(True))
    result = await stop_download(transport, NzbgetSettings(), 41, "downloading")
    assert result.ok
    assert transport.calls[0][1] == EDIT_TIMEOUT_SECONDS


async def test_a_false_reply_is_refused() -> None:
    result = await stop_download(_Transport(_ok(False)), NzbgetSettings(), 41, None)
    assert (result.ok, result.outcome) == (False, "refused")


@pytest.mark.parametrize("result", [1, "true", None, [True]])
async def test_a_reply_that_is_not_a_boolean_is_an_invalid_response(result: object) -> None:
    outcome = await stop_download(_Transport(_ok(result)), NzbgetSettings(), 41, None)
    assert outcome.outcome == "invalid_response"


async def test_a_body_that_is_not_json_is_an_invalid_response() -> None:
    reply = RpcReply("ok", b"<html>", 200)
    outcome = await stop_download(_Transport(reply), NzbgetSettings(), 41, None)
    assert outcome.outcome == "invalid_response"


async def test_a_transport_failure_keeps_its_diagnostic() -> None:
    outcome = await stop_download(_Transport(RpcReply("auth_failed")), NzbgetSettings(), 41, None)
    assert outcome.outcome == "auth_failed"
