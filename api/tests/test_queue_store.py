"""Queue transitions at the storage level: conditional writes, races, schema v2."""

from datetime import UTC, datetime

from app.queue_store import ERROR_MESSAGES
from app.services import Services
from tests.queue_support import Indexer, call_in_app

NOW = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)


def _services(indexer: Indexer) -> Services:
    services: Services = indexer.client.app.state.services  # type: ignore[attr-defined]
    return services


def _queued_item(indexer: Indexer) -> int:
    indexer.add_feed()
    item_id = next(iter(indexer.item_ids(q="S01E02").values()))
    indexer.trigger(item_id)
    return int(item_id)


def test_claiming_moves_the_item_to_searching(idle_indexer: Indexer) -> None:
    item_id = _queued_item(idle_indexer)
    store = _services(idle_indexer).queue
    claimed = call_in_app(idle_indexer, lambda: store.claim_next(NOW))
    assert (claimed.id, claimed.status, claimed.started_at) == (
        item_id,
        "searching",
        "2026-06-01T10:00:00Z",
    )


def test_an_item_is_claimed_once(idle_indexer: Indexer) -> None:
    _queued_item(idle_indexer)
    store = _services(idle_indexer).queue
    assert call_in_app(idle_indexer, lambda: store.claim_next(NOW)) is not None
    assert call_in_app(idle_indexer, lambda: store.claim_next(NOW)) is None


def test_an_item_cancelled_while_searching_cannot_move_to_sending(idle_indexer: Indexer) -> None:
    item_id = _queued_item(idle_indexer)
    store = _services(idle_indexer).queue

    async def scenario() -> bool:
        await store.claim_next(NOW)
        await store.cancel(item_id, NOW)
        return await store.mark_sending(item_id, NOW)

    assert call_in_app(idle_indexer, scenario) is False


def test_a_cancelled_item_cannot_be_overwritten_by_an_error(idle_indexer: Indexer) -> None:
    item_id = _queued_item(idle_indexer)
    store = _services(idle_indexer).queue

    async def scenario() -> bool:
        await store.claim_next(NOW)
        await store.cancel(item_id, NOW)
        return await store.mark_error(item_id, "interrupted", NOW)

    assert call_in_app(idle_indexer, scenario) is False
    assert idle_indexer.queue_item(item_id)["status"] == "cancelled"


def test_sent_is_only_recorded_from_sending(idle_indexer: Indexer) -> None:
    item_id = _queued_item(idle_indexer)
    store = _services(idle_indexer).queue

    async def scenario() -> tuple[bool, bool]:
        await store.claim_next(NOW)
        early = await store.mark_sent(item_id, "nzbget", "5", NOW)
        await store.mark_sending(item_id, NOW)
        return early, await store.mark_sent(item_id, "nzbget", "5", NOW)

    assert call_in_app(idle_indexer, scenario) == (False, True)


def test_an_unknown_error_code_gets_the_internal_error_message(idle_indexer: Indexer) -> None:
    item_id = _queued_item(idle_indexer)
    store = _services(idle_indexer).queue

    async def scenario() -> None:
        await store.claim_next(NOW)
        await store.mark_error(item_id, "made-up-code", NOW)

    call_in_app(idle_indexer, scenario)
    assert idle_indexer.queue_item(item_id)["error_message"] == ERROR_MESSAGES["internal_error"]


# --- sending time (R16.8) ------------------------------------------------------------------

LATER = datetime(2026, 6, 1, 10, 7, tzinfo=UTC)


def test_moving_to_sending_records_the_sending_time(idle_indexer: Indexer) -> None:
    item_id = _queued_item(idle_indexer)
    store = _services(idle_indexer).queue

    async def scenario() -> None:
        await store.claim_next(NOW)
        await store.mark_sending(item_id, LATER)

    call_in_app(idle_indexer, scenario)
    item = idle_indexer.queue_item(item_id)
    assert (item["started_at"], item["sending_at"]) == (
        "2026-06-01T10:00:00Z",
        "2026-06-01T10:07:00Z",
    )


def test_a_searching_item_has_no_sending_time(idle_indexer: Indexer) -> None:
    item_id = _queued_item(idle_indexer)
    store = _services(idle_indexer).queue
    call_in_app(idle_indexer, lambda: store.claim_next(NOW))
    assert idle_indexer.queue_item(item_id)["sending_at"] is None


def test_a_retry_clears_the_sending_time(idle_indexer: Indexer) -> None:
    item_id = _queued_item(idle_indexer)
    store = _services(idle_indexer).queue

    async def scenario() -> None:
        await store.claim_next(NOW)
        await store.mark_sending(item_id, LATER)
        await store.mark_error(item_id, "client_failed", LATER)
        await store.retry(item_id, LATER)

    call_in_app(idle_indexer, scenario)
    assert idle_indexer.queue_item(item_id)["sending_at"] is None


def test_recovering_an_interrupted_send_clears_the_sending_time(idle_indexer: Indexer) -> None:
    item_id = _queued_item(idle_indexer)
    store = _services(idle_indexer).queue

    async def scenario() -> None:
        await store.claim_next(NOW)
        await store.mark_sending(item_id, LATER)
        await store.recover_interrupted(LATER)

    call_in_app(idle_indexer, scenario)
    assert idle_indexer.queue_item(item_id)["sending_at"] is None


def test_an_item_cancelled_while_sending_cannot_be_recorded_as_sent(
    idle_indexer: Indexer,
) -> None:
    item_id = _queued_item(idle_indexer)
    store = _services(idle_indexer).queue

    async def scenario() -> bool:
        await store.claim_next(NOW)
        await store.mark_sending(item_id, NOW)
        await store.cancel(item_id, NOW)
        return await store.mark_sent(item_id, "nzbget", "41", NOW)

    assert call_in_app(idle_indexer, scenario) is False
    assert idle_indexer.queue_item(item_id)["status"] == "cancelled"


def test_a_stopped_download_is_only_recorded_for_its_own_nzbid(idle_indexer: Indexer) -> None:
    item_id = _queued_item(idle_indexer)
    store = _services(idle_indexer).queue

    async def scenario() -> bool:
        await store.claim_next(NOW)
        await store.mark_sending(item_id, NOW)
        await store.mark_sent(item_id, "nzbget", "41", NOW)
        return await store.cancel_download(item_id, "42", NOW)

    assert call_in_app(idle_indexer, scenario) is False
    assert idle_indexer.queue_item(item_id)["status"] == "sent_to_client"
