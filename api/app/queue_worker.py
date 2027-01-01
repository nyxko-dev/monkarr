"""The queue worker: one asyncio task that turns `queued` entries into NZBs in the download client.

Lifecycle of a search entry (ADRs 0012, 0013, R16): claim the next `queued` entry (priority
entries first, then the oldest; `searching`), run the usual direct search with the runner, then
send the NZB it found to the active download client (NZBGet or SABnzbd, ADR 0022), and record
`sent_to_client` with the client and its id only after the client confirmed. An NZB file entry
(ADR 0018) skips the search: `searching` -> `sending` at once, and its own NZB is sent. An entry
whose forced re-download was asked (ADR 0019) is sent with NZBGet's duplicate check disabled. An
entry cancelled while it was being sent (ADR 0020) is never recorded as sent: if the client
accepted its NZB anyway, the worker deletes it from that client.
Entries come from RSS items grabbed through Newznab, from manual searches and from NZB files
added on the new download page. The worker is the only
starter of searches (one at a time) and never interrupts the one in progress. Once an entry
is sent, the download monitor (ADR 0014) follows its download in its client in a separate task. Any
failure becomes `error` with a safe code (see `ERROR_CODES`). Every line of the search output
(already redacted) is appended to the entry's log while the search runs.

Never logs an item name, a password or an exception text: ids and codes only.
"""

import asyncio
import contextlib
import dataclasses
import logging
import secrets
from collections.abc import Callable
from datetime import datetime, timedelta

from pydantic import SecretStr, ValidationError

from app.categories import CategoryTarget
from app.client_profiles import warning_line
from app.config_store import ConfigStore
from app.download_client import AppendRequest, DownloadClient, client_label
from app.download_clients import DownloadClients
from app.download_monitor import DownloadMonitor
from app.nzb_summary import NzbParseError, summarize_nzb
from app.nzbmonkey_config import ConfigGenerationError, check_config
from app.queue_logs import LogWriter, PendingLine, QueueLogStore
from app.queue_store import ERROR_MESSAGES, QueueStore
from app.redaction import EventLevel
from app.rss_feeds import FeedService
from app.rss_items import ItemStore, RssItem
from app.run_spec import RunSpec, prepare_run, resolve_category
from app.runner import NzbMonkeyRunner, RunnerBusyError, RunOutcome, RunStatus
from app.schemas import RunRequest
from app.settings_models import AppSettings
from app.timefmt import from_iso, to_iso

log = logging.getLogger("monkarr.queue")

DEFAULT_POLL_SECONDS = 2.0
PURGE_INTERVAL = timedelta(hours=24)
ERROR_CODES = (
    "item_incomplete",
    "no_post_date",
    "item_invalid",
    "post_date_in_future",
    "nzb_not_found",
    "search_failed",
    "search_timeout",
    "client_failed",
    "client_not_configured",
    "usenet_not_configured",
    "interrupted",
    "internal_error",
)
"""Every `error_code` a queue item can carry."""

_SEARCH_FAILED_PREFIXES = (
    "nzb-monkey-go exited with code",
    "unable to start",
    "internal error",
    "invalid configuration",
    "another run is already",
)


class _ItemFailure(Exception):
    """An item that cannot be processed; `code` is one of `ERROR_CODES`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class SearchLog:
    """What the worker needs to know of the output of a search to classify a failure."""

    def __init__(self) -> None:
        self.no_result = False
        self.failed = False

    def see(self, message: str) -> None:
        lowered = message.lower()
        if "no result" in lowered:
            self.no_result = True
        if lowered.startswith(_SEARCH_FAILED_PREFIXES):
            self.failed = True


def search_error_code(status: RunStatus, seen: SearchLog) -> str:
    """Error code of a search that ended without an NZB to send."""
    if status == "timeout":
        return "search_timeout"
    if status == "cancelled":
        return "interrupted"
    if seen.no_result:
        return "nzb_not_found"
    if seen.failed:
        return "search_failed"
    return "nzb_not_found"


@dataclasses.dataclass
class _ActiveRun:
    run_id: str
    item_id: int
    task: asyncio.Task[RunOutcome]


class QueueWorker:
    def __init__(
        self,
        *,
        queue: QueueStore,
        items: ItemStore,
        feeds: FeedService,
        store: ConfigStore,
        runner: NzbMonkeyRunner,
        logs: QueueLogStore,
        clients: DownloadClients,
        now: Callable[[], datetime],
        poll_seconds: float = DEFAULT_POLL_SECONDS,
        enabled: bool = True,
        monitor: DownloadMonitor | None = None,
    ) -> None:
        self._queue = queue
        self._items = items
        self._feeds = feeds
        self._store = store
        self._runner = runner
        self._logs = logs
        self._clients = clients
        self._now = now
        self._poll = poll_seconds
        self._enabled = enabled
        self._monitor = monitor
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._last_purge: datetime | None = None
        self._active: _ActiveRun | None = None

    # --- lifecycle --------------------------------------------------------------------------

    async def start(self) -> None:
        """Recover the items a restart interrupted, then start the loop."""
        recovered = await self._queue.recover_interrupted(self._now())
        if recovered:
            log.warning("%d interrupted item(s) put back in the queue", recovered)
        if self._enabled:
            self._task = asyncio.create_task(self._loop())
            if self._monitor is not None:
                await self._monitor.start()  # its own task: a search is never delayed by it

    async def stop(self) -> None:
        if self._monitor is not None:
            await self._monitor.stop()
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.wait({task})

    def wake(self) -> None:
        """Look at the queue now (an item was queued)."""
        self._wake.set()

    def is_active(self, item_id: int) -> bool:
        """True while the worker still handles this entry (its log may still receive lines)."""
        return self._active is not None and self._active.item_id == item_id

    async def cancel_run(self, run_id: str) -> None:
        """Stop the search of the entry with this run id and wait until its process is gone."""
        active = self._active
        if active is not None and active.run_id == run_id and not active.task.done():
            active.task.cancel()
            await asyncio.wait({active.task})

    async def _loop(self) -> None:
        while True:
            self._wake.clear()  # before the work: a wake during it is not lost
            progressed = False
            try:
                await self.run_retention(force=False)
                progressed = await self.run_once()
            except Exception as error:
                log.error("queue worker error: %s", type(error).__name__)
            if progressed:
                continue
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), self._poll)

    async def run_retention(self, *, force: bool) -> None:
        """Purge old entries, at most once a day.

        Finished manual and NZB file entries (`sent_to_client`, `error`, `cancelled`, hidden or
        not) older than `queue.history_days` go with their logs; each feed purges its finished
        entries and its `indexed` items not seen after its own `retention_days` (0 = never).
        """
        now = self._now()
        if not force and self._last_purge is not None and now - self._last_purge < PURGE_INTERVAL:
            return
        self._last_purge = now
        history_days = self._store.load().queue.history_days
        stale = await self._items.purge_stale(now)
        finished = await self._items.purge_finished(now, history_days)
        if stale or finished:
            log.info("retention: %d stale and %d finished item(s) purged", stale, finished)

    # --- one item ---------------------------------------------------------------------------

    async def run_once(self) -> bool:
        """Process the next queued entry. True when an entry was handled."""
        item = await self._queue.claim_next(self._now())
        if item is None:
            return False
        try:
            await self._process(item)
        except asyncio.CancelledError:
            raise
        except _ItemFailure as failure:
            await self._fail(item, failure.code)
        except Exception as error:
            log.error("item %d failed: %s", item.id, type(error).__name__)
            await self._fail(item, "internal_error")
        return True

    async def _fail(self, item: RssItem, code: str, writer: LogWriter | None = None) -> None:
        """Mark the entry `error`; its fixed message first goes to its log (if still running).

        With a live `writer` the line goes through it, so it stays after the lines it follows.
        A cancelled entry gets no extra line.
        """
        if await self._queue.status_of(item.id) in ("searching", "sending"):
            message = ERROR_MESSAGES.get(code, ERROR_MESSAGES["internal_error"])
            if writer is not None:
                writer.add("error", message)
            else:
                await self._note(item, "error", message)
        if await self._queue.mark_error(item.id, code, self._now()):
            log.info("item %d: error %s", item.id, code)

    async def _note(self, item: RssItem, level: EventLevel, message: str) -> None:
        """Add one fixed line to the entry's log (a storage failure never fails the entry)."""
        line = PendingLine(to_iso(self._now()), level, message)
        try:
            await self._logs.append(item.id, item.attempts, [line])
        except Exception as error:
            log.error("item %d: log line lost: %s", item.id, type(error).__name__)

    async def _process(self, item: RssItem) -> None:
        await self._logs.start_attempt(item.id, item.attempts, self._now())
        if item.nzb_sha256 is not None:
            await self._send_provided(item)
            return
        spec = await self._build_spec(item)
        writer = LogWriter(self._logs, item.id, item.attempts, self._now)
        writer.start()
        seen = SearchLog()
        run_id = secrets.token_urlsafe(16)

        def on_line(level: EventLevel, message: str) -> None:
            seen.see(message)
            writer.add(level, message)

        try:
            task = asyncio.create_task(self._search(spec, on_line))
            self._active = _ActiveRun(run_id, item.id, task)
            try:
                if not await self._queue.set_run(item.id, run_id, self._now()):
                    task.cancel()  # cancelled before it started
                await asyncio.wait({task})
            except asyncio.CancelledError:  # the worker stops: stop the search too
                task.cancel()
                await asyncio.wait({task})
                raise
            outcome = RunOutcome("cancelled", None) if task.cancelled() else task.result()
            await self._conclude(item, spec, outcome, seen, writer)
        finally:
            await writer.close()  # `_active` stays set until the last line is written
            self._active = None
            del spec

    async def _send_provided(self, item: RssItem) -> None:
        """NZB file entry (ADR 0018): no search, its own NZB goes straight to the client."""
        if not await self._queue.mark_sending(item.id, self._now()):
            return  # cancelled meanwhile: nothing is sent
        settings = self._store.load()
        client = await self._client_for_send(settings)
        label = client_label(client.kind)
        await self._note_profile(item, client, settings, None)
        await self._note(item, "info", f"NZB file provided: no search, sending it to {label}")
        nzb = await self._items.reveal_nzb(item.id)
        if nzb is None:
            raise _ItemFailure("item_invalid")
        password = self._items.reveal_password(item)
        target: CategoryTarget = {"sonarr": "sonarr", "radarr": "radarr"}.get(
            item.category_target or "", "none"
        )  # type: ignore[assignment]
        category = item.client_category or resolve_category(settings, target, item.category_label)
        request = AppendRequest(
            title=item.release_name,
            nzb=nzb,
            category=category,
            password=SecretStr(password) if password else None,
            force_duplicate=bool(item.force_duplicate) and client.supports_force_duplicate,
        )
        del nzb, password
        await self._send(item, client, request, None)

    async def _client_for_send(self, settings: AppSettings) -> DownloadClient:
        """The active client, with its API profile from its version (read unless cached)."""
        await self._clients.detect(settings.download_client.active, settings)
        return self._clients.active(settings)

    async def _note_profile(
        self,
        item: RssItem,
        client: DownloadClient,
        settings: AppSettings,
        writer: LogWriter | None,
    ) -> None:
        """A warning line when the client's version was not tested (ADR 0024)."""
        if not client.configured():
            return  # the send fails with client_not_configured, nothing to warn about
        resolution = self._clients.resolution(client.kind, settings)
        line = warning_line(client_label(client.kind), resolution)
        if line is None:
            return
        if writer is None:
            await self._note(item, "warning", line)
        else:
            writer.add("warning", line)

    async def _send(
        self,
        item: RssItem,
        client: DownloadClient,
        request: AppendRequest,
        writer: LogWriter | None,
    ) -> None:
        """Send the NZB once; `sent_to_client` with the client and its id, or `error` with the
        reason the send failed (`client_not_configured` before any call when the client's
        settings are missing)."""
        try:
            if not client.configured():
                await self._fail(item, "client_not_configured", writer)
                return
            result = await client.send(request)
        finally:
            del request
        label = client_label(client.kind)
        if result.download_id is None:
            code = (
                "client_not_configured"
                if result.diagnostic == "not_configured"
                else "client_failed"
            )
            await self._fail(item, code, writer)
            return
        download_id = result.download_id
        await self._line(item, writer, "info", f"Sent to {label} (id {download_id})")
        if await self._queue.mark_sent(item.id, client.kind, download_id, self._now()):
            log.info("item %d: sent to %s", item.id, client.kind)
            return
        if await self._queue.status_of(item.id) == "cancelled":
            await self._withdraw(item, client, download_id, writer)

    async def _withdraw(
        self, item: RssItem, client: DownloadClient, download_id: str, writer: LogWriter | None
    ) -> None:
        """Delete from the client the NZB of an entry cancelled while it was sent (ADR 0020)."""
        label = client_label(client.kind)
        result = await client.stop(download_id, None)
        if result.ok:
            line = f"Cancelled while sending: NZB deleted in {label} (id {download_id})"
            await self._line(item, writer, "warning", line)
            log.info("item %d: cancelled while sending, deleted in %s", item.id, client.kind)
            return
        line = (
            f"Cancelled while sending, but {label} did not delete the NZB (id {download_id},"
            f" {result.outcome}): delete it in {label}"
        )
        await self._line(item, writer, "error", line)
        log.warning(
            "item %d: cancelled while sending, %s delete %s", item.id, client.kind, result.outcome
        )

    async def _line(
        self, item: RssItem, writer: LogWriter | None, level: EventLevel, message: str
    ) -> None:
        """One fixed line in the entry's log: through the live writer of a search, else alone."""
        if writer is not None:
            writer.add(level, message)
        else:
            await self._note(item, level, message)

    async def _search(
        self, spec: RunSpec, on_line: Callable[[EventLevel, str], None]
    ) -> RunOutcome:
        """Run the binary; every failure is turned into an outcome plus a fixed log line."""
        try:
            outcome = await self._runner.run(spec, on_line)
            if outcome.status == "failed" and outcome.exit_code not in (None, 0):
                on_line("error", f"nzb-monkey-go exited with code {outcome.exit_code}")
            if outcome.status == "succeeded" and outcome.nzb is not None:
                try:
                    # Off the event loop: the NZB can be tens of MiB.
                    await asyncio.to_thread(summarize_nzb, outcome.nzb.content)
                except NzbParseError as error:
                    on_line("error", f"{error.message} ({error.code})")
                    return RunOutcome("failed", outcome.exit_code)
            return outcome
        except ConfigGenerationError as error:
            on_line("error", f"Invalid configuration: {error}")
        except RunnerBusyError:
            on_line("error", "Another run is already in progress")
        except asyncio.CancelledError:
            on_line("warning", "Run cancelled")
            raise
        except Exception:
            # Details are withheld on purpose: they could echo a secret.
            on_line("error", "Internal error while running the search")
        return RunOutcome("failed", None)

    async def _build_spec(self, item: RssItem) -> RunSpec:
        """RunSpec of an entry (RSS fields or manual fields -> search fields) or `_ItemFailure`."""
        settings = self._store.load()
        override: str | None
        if item.source == "manual":
            payload = self._manual_payload(item)
            override = item.client_category
        else:
            payload, override = await self._rss_payload(item)
        try:
            request = RunRequest.model_validate(payload)
        except ValidationError:
            raise _ItemFailure("item_invalid") from None
        finally:
            del payload
        try:
            spec = prepare_run(request, settings, self._now())
        except ValueError:
            raise _ItemFailure("post_date_in_future") from None
        if override:
            spec = dataclasses.replace(spec, client_category=override)
        try:
            check_config(spec.settings, spec.window)
        except ConfigGenerationError:
            raise _ItemFailure("usenet_not_configured") from None
        return spec

    def _manual_payload(self, item: RssItem) -> dict[str, object]:
        """Search fields of a manual entry: what the user typed, as stored (ADR 0013)."""
        password = self._items.reveal_password(item)
        return {
            "subject": item.filename or "",
            "title": item.release_name,
            "groups": item.groups,
            "reference_password": SecretStr(password) if password else None,
            "post_date": item.post_date or "",
            "post_timestamp": item.post_timestamp,
            "category_target": item.category_target or "none",
            "category_label": item.category_label,
        }

    async def _rss_payload(self, item: RssItem) -> tuple[dict[str, object], str | None]:
        """Search fields of an RSS item (ADR 0012 2) and its feed's client category."""
        if item.pub_date is None:
            raise _ItemFailure("no_post_date")
        try:
            published = from_iso(item.pub_date)
        except ValueError:
            raise _ItemFailure("no_post_date") from None
        assert item.feed_id is not None  # noqa: S101 - an RSS item always has a feed
        feed = await self._feeds.get(item.feed_id)
        password = self._items.reveal_password(item)
        payload: dict[str, object] = {
            "subject": item.filename or "",
            "title": item.release_name,
            "groups": item.groups,
            "reference_password": SecretStr(password) if password else None,
            "post_date": published.strftime("%d.%m.%Y"),
            "post_timestamp": int(published.timestamp()),
            "category_target": feed.category_target,
        }
        return payload, feed.client_category

    async def _conclude(
        self, item: RssItem, spec: RunSpec, outcome: RunOutcome, seen: SearchLog, writer: LogWriter
    ) -> None:
        """Send the NZB the finished search found, or record why there is none."""
        if outcome.status != "succeeded" or outcome.nzb is None:
            await self._fail(item, search_error_code(outcome.status, seen), writer)
            return
        if not await self._queue.mark_sending(item.id, self._now()):
            return  # cancelled while it searched: nothing is sent
        settings = self._store.load()
        client = await self._client_for_send(settings)
        await self._note_profile(item, client, settings, writer)
        writer.add("info", f"NZB found, sending it to {client_label(client.kind)}")
        request = AppendRequest(
            title=spec.title,
            nzb=outcome.nzb.content,
            category=spec.client_category,
            password=spec.reference_password,
            force_duplicate=bool(item.force_duplicate) and client.supports_force_duplicate,
        )
        await self._send(item, client, request, writer)
