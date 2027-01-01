"""Per-feed retention (R18.4): each feed keeps its entries for `retention_days` (0 = for ever)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.services import Services
from app.timefmt import to_iso
from tests.db_support import raw_execute, raw_query
from tests.queue_support import Indexer, call_in_app


def _ago(days: float) -> str:
    return to_iso(datetime.now(UTC) - timedelta(days=days))


def _purge(indexer: Indexer) -> None:
    services: Services = indexer.client.app.state.services  # type: ignore[attr-defined]
    call_in_app(indexer, lambda: services.worker.run_retention(force=True))


def _ids(data_dir: Path) -> set[int]:
    return {r[0] for r in raw_query(data_dir, "SELECT id FROM rss_items")}


def _feed_items(indexer: Indexer, data_dir: Path, **fields: object) -> tuple[int, list[int]]:
    """A new feed (refreshed) and the ids of its items."""
    feed_id = int(indexer.add_feed(**fields)["id"])
    indexer.item_ids()
    rows = raw_query(data_dir, "SELECT id FROM rss_items WHERE feed_id = ? ORDER BY id", (feed_id,))
    return feed_id, [r[0] for r in rows]


def _finish(data_dir: Path, item_id: int, days_ago: float, status: str = "sent_to_client") -> None:
    raw_execute(
        data_dir,
        "UPDATE rss_items SET status = ?, finished_at = ? WHERE id = ?",
        (status, _ago(days_ago), item_id),
    )


def _unseen(data_dir: Path, item_id: int, days: float) -> None:
    raw_execute(
        data_dir, "UPDATE rss_items SET last_seen_at = ? WHERE id = ?", (_ago(days), item_id)
    )


def _set_history(indexer: Indexer, days: int) -> None:
    response = indexer.client.put(
        "/api/settings", json={"queue": {"history_days": days}}, headers=indexer.csrf
    )
    assert response.status_code == 200


# --- the setting ----------------------------------------------------------------------------------


def test_a_new_feed_keeps_its_entries_30_days(idle_indexer: Indexer) -> None:
    assert idle_indexer.add_feed()["retention_days"] == 30


@pytest.mark.parametrize("days", [0, 1, 30, 365])
def test_a_retention_from_0_to_365_days_is_accepted(idle_indexer: Indexer, days: int) -> None:
    assert idle_indexer.add_feed(retention_days=days)["retention_days"] == days


@pytest.mark.parametrize("days", [-1, 366, 1.5, "30", None])
def test_another_retention_is_refused(idle_indexer: Indexer, days: object) -> None:
    body = {"name": "F", "url": "https://forum.example.invalid/rss", "retention_days": days}
    response = idle_indexer.client.post("/api/rss/feeds", json=body, headers=idle_indexer.csrf)
    assert response.status_code == 422


def test_an_update_changes_the_retention_and_keeps_it_when_omitted(idle_indexer: Indexer) -> None:
    feed = idle_indexer.add_feed()
    url = f"/api/rss/feeds/{feed['id']}"
    changed = idle_indexer.client.put(url, json={"retention_days": 0}, headers=idle_indexer.csrf)
    assert changed.json()["retention_days"] == 0
    kept = idle_indexer.client.put(url, json={"name": "Autre"}, headers=idle_indexer.csrf)
    assert kept.json()["retention_days"] == 0


# --- indexed items ------------------------------------------------------------------------------


def test_an_indexed_item_unseen_longer_than_its_feed_keeps_is_purged(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    _, (stale, recent, *_) = _feed_items(idle_indexer, data_dir, retention_days=5)
    _unseen(data_dir, stale, 6)
    _unseen(data_dir, recent, 4)
    _purge(idle_indexer)
    remaining = _ids(data_dir)
    assert stale not in remaining
    assert recent in remaining


def test_a_feed_at_0_never_purges_its_indexed_items(idle_indexer: Indexer, data_dir: Path) -> None:
    _, (item_id, *_) = _feed_items(idle_indexer, data_dir, retention_days=0)
    _unseen(data_dir, item_id, 3650)
    _purge(idle_indexer)
    assert item_id in _ids(data_dir)


# --- finished entries ---------------------------------------------------------------------------


@pytest.mark.parametrize("status", ["sent_to_client", "error", "cancelled"])
def test_a_finished_entry_older_than_its_feed_keeps_is_purged(
    idle_indexer: Indexer, data_dir: Path, status: str
) -> None:
    _, (item_id, *_) = _feed_items(idle_indexer, data_dir, retention_days=5)
    _finish(data_dir, item_id, 6, status)
    _purge(idle_indexer)
    assert item_id not in _ids(data_dir)


def test_a_finished_entry_within_its_feed_retention_is_kept(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    _, (item_id, *_) = _feed_items(idle_indexer, data_dir, retention_days=10)
    _finish(data_dir, item_id, 9)
    _purge(idle_indexer)
    assert item_id in _ids(data_dir)


def test_the_feed_retention_wins_over_a_longer_history_setting(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    _set_history(idle_indexer, 365)
    _, (item_id, *_) = _feed_items(idle_indexer, data_dir, retention_days=5)
    _finish(data_dir, item_id, 6)
    _purge(idle_indexer)
    assert item_id not in _ids(data_dir)


def test_a_feed_at_0_keeps_its_finished_entries_for_ever(
    idle_indexer: Indexer, data_dir: Path
) -> None:
    _set_history(idle_indexer, 1)
    _, (item_id, *_) = _feed_items(idle_indexer, data_dir, retention_days=0)
    _finish(data_dir, item_id, 3650)
    _purge(idle_indexer)
    assert item_id in _ids(data_dir)


def test_an_active_entry_is_never_purged_by_its_feed(idle_indexer: Indexer, data_dir: Path) -> None:
    _, ids = _feed_items(idle_indexer, data_dir, retention_days=1)
    for item_id, status in zip(ids, ("queued", "searching", "sending"), strict=False):
        raw_execute(
            data_dir,
            "UPDATE rss_items SET status = ?, last_seen_at = ?, updated_at = ? WHERE id = ?",
            (status, _ago(400), _ago(400), item_id),
        )
    _purge(idle_indexer)
    assert set(ids[:3]) <= _ids(data_dir)


def test_each_feed_applies_its_own_retention(idle_indexer: Indexer, data_dir: Path) -> None:
    _, (short, *_) = _feed_items(idle_indexer, data_dir, name="Court", retention_days=2)
    _, (long, *_) = _feed_items(idle_indexer, data_dir, name="Long", retention_days=20)
    _finish(data_dir, short, 3)
    _finish(data_dir, long, 3)
    _purge(idle_indexer)
    remaining = _ids(data_dir)
    assert short not in remaining
    assert long in remaining


def test_the_logs_go_with_an_entry_its_feed_purged(idle_indexer: Indexer, data_dir: Path) -> None:
    from app.queue_logs import PendingLine

    _, (item_id, *_) = _feed_items(idle_indexer, data_dir, retention_days=1)
    services: Services = idle_indexer.client.app.state.services  # type: ignore[attr-defined]
    line = PendingLine(_ago(0), "info", "une ligne fictive")
    call_in_app(idle_indexer, lambda: services.queue_logs.append(item_id, 1, [line]))
    _finish(data_dir, item_id, 2)
    _purge(idle_indexer)
    logs = raw_query(data_dir, "SELECT COUNT(*) FROM queue_logs WHERE item_id = ?", (item_id,))
    assert logs[0][0] == 0
