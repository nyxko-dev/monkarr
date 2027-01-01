"""History purge: finished manual entries and their logs older than `queue.history_days`
(ADR 0013); RSS entries follow their feed (R18.4, tests/test_feed_retention.py)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.queue_logs import PendingLine
from app.services import Services
from app.timefmt import to_iso
from tests.db_support import raw_execute, raw_query
from tests.queue_support import Indexer, call_in_app, launch


def _ago(days: float) -> str:
    return to_iso(datetime.now(UTC) - timedelta(days=days))


def _set_days(indexer: Indexer, days: int) -> None:
    response = indexer.client.put(
        "/api/settings", json={"queue": {"history_days": days}}, headers=indexer.csrf
    )
    assert response.status_code == 200


def _finish(data_dir: Path, item_id: int, status: str, days_ago: float) -> None:
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = ?, finished_at = ? WHERE id = ?",
        (status, _ago(days_ago), item_id),
    )


def _purge(indexer: Indexer) -> None:
    services: Services = indexer.client.app.state.services  # type: ignore[attr-defined]
    call_in_app(indexer, lambda: services.worker.run_retention(force=True))


def _ids(data_dir: Path) -> set[int]:
    return {r[0] for r in raw_query(data_dir, "SELECT id FROM rss_items")}


def _add_log(indexer: Indexer, item_id: int) -> None:
    services: Services = indexer.client.app.state.services  # type: ignore[attr-defined]
    line = PendingLine(_ago(0), "info", "une ligne fictive")
    call_in_app(indexer, lambda: services.queue_logs.append(item_id, 1, [line]))


def test_a_finished_entry_older_than_the_history_is_purged(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    item_id = launch(idle_indexer)["id"]
    _finish(data_dir, item_id, "sent_to_client", 31)
    _purge(idle_indexer)
    assert item_id not in _ids(data_dir)


def test_a_finished_entry_within_the_history_is_kept(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = launch(idle_indexer)["id"]
    _finish(data_dir, item_id, "sent_to_client", 29)
    _purge(idle_indexer)
    assert item_id in _ids(data_dir)


def test_the_history_setting_sets_the_limit(idle_indexer: Indexer, data_dir: Path) -> None:
    _set_days(idle_indexer, 3)
    old, recent = launch(idle_indexer)["id"], launch(idle_indexer)["id"]
    _finish(data_dir, old, "error", 4)
    _finish(data_dir, recent, "error", 2)
    _purge(idle_indexer)
    assert _ids(data_dir) == {recent}


def test_a_longer_history_keeps_what_30_days_would_purge(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    _set_days(idle_indexer, 90)
    item_id = launch(idle_indexer)["id"]
    _finish(data_dir, item_id, "cancelled", 60)
    _purge(idle_indexer)
    assert item_id in _ids(data_dir)


def test_every_finished_status_is_purged(idle_indexer: Indexer, data_dir: Path) -> None:
    ids = [launch(idle_indexer)["id"] for _ in range(3)]
    for item_id, status in zip(ids, ("sent_to_client", "error", "cancelled"), strict=True):
        _finish(data_dir, item_id, status, 40)
    _purge(idle_indexer)
    assert _ids(data_dir) == set()


def test_a_hidden_old_entry_is_purged_too(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = launch(idle_indexer)["id"]
    _finish(data_dir, item_id, "error", 40)
    raw_execute(data_dir, "UPDATE rss_items SET hidden_at = ? WHERE id = ?", (_ago(39), item_id))
    _purge(idle_indexer)
    assert item_id not in _ids(data_dir)


def test_the_logs_are_purged_with_their_entry(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = launch(idle_indexer)["id"]
    _add_log(idle_indexer, item_id)
    _finish(data_dir, item_id, "sent_to_client", 40)
    _purge(idle_indexer)
    assert raw_query(data_dir, "SELECT COUNT(*) FROM queue_logs")[0][0] == 0


def test_the_logs_of_a_kept_entry_are_kept(idle_indexer: Indexer, data_dir: Path) -> None:
    item_id = launch(idle_indexer)["id"]
    _add_log(idle_indexer, item_id)
    _finish(data_dir, item_id, "sent_to_client", 5)
    _purge(idle_indexer)
    assert raw_query(data_dir, "SELECT COUNT(*) FROM queue_logs")[0][0] == 1


def test_an_active_entry_is_never_purged(idle_indexer: Indexer, data_dir: Path) -> None:
    _set_days(idle_indexer, 1)
    ids = [launch(idle_indexer)["id"] for _ in range(3)]
    for item_id, status in zip(ids, ("queued", "searching", "sending"), strict=True):
        raw_execute(
            data_dir,
            "UPDATE rss_items SET status = ?, created_at = ?, triggered_at = ?, finished_at = ?"
            " WHERE id = ?",
            (status, _ago(400), _ago(400), _ago(400), item_id),
        )
    _purge(idle_indexer)
    assert _ids(data_dir) == set(ids)


def test_an_old_rss_item_follows_its_feed_not_the_history_setting(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    _set_days(idle_indexer, 5)
    idle_indexer.add_feed()
    item_id = int(idle_indexer.item_ids(q="S01E02")["Serie.Fictive.S01E02.1080p"])
    idle_indexer.trigger(item_id)
    _finish(data_dir, item_id, "sent_to_client", 6)
    _purge(idle_indexer)
    assert item_id in _ids(data_dir)  # its feed keeps its entries 30 days (R18.4)


def test_a_stale_indexed_item_keeps_the_30_days_whatever_the_history(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    _set_days(idle_indexer, 365)
    idle_indexer.add_feed()
    ids = [int(i) for i in idle_indexer.item_ids().values()]
    stale, recent = ids[0], ids[1]
    raw_execute(data_dir, "UPDATE rss_items SET last_seen_at = ? WHERE id = ?", (_ago(31), stale))
    _purge(idle_indexer)
    remaining = _ids(data_dir)
    assert stale not in remaining
    assert recent in remaining


def test_a_recent_indexed_item_is_kept_with_a_short_history(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    _set_days(idle_indexer, 1)
    idle_indexer.add_feed()
    ids = {int(i) for i in idle_indexer.item_ids().values()}
    raw_execute(data_dir, "UPDATE rss_items SET last_seen_at = ?", (_ago(10),))
    _purge(idle_indexer)
    assert _ids(data_dir) == ids


def test_the_purge_runs_at_most_once_a_day(idle_indexer: Indexer, data_dir: Path) -> None:
    services: Services = idle_indexer.client.app.state.services  # type: ignore[attr-defined]
    item_id = launch(idle_indexer)["id"]
    call_in_app(idle_indexer, lambda: services.worker.run_retention(force=True))
    _finish(data_dir, item_id, "sent_to_client", 40)
    call_in_app(idle_indexer, lambda: services.worker.run_retention(force=False))
    assert item_id in _ids(data_dir)
