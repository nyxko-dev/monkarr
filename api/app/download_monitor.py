"""Download monitor (ADR 0014, R20): follows the download of every sent entry in its client.

Its own task, started and stopped by the queue worker, so a slow or unreachable client never
delays a search. Every `interval` seconds it reads, for each `sent_to_client` entry whose download
is not settled and was sent less than 7 days ago, the progress in the client that accepted it
(NZBGet or SABnzbd, ADR 0022, whatever the active client is) and stores it on the entry (phase +
snapshot). A final phase settles the entry; an id the client no longer knows (neither queue nor
history, e.g. cleaned by Sonarr/Radarr "Remove completed") settles it as gone and keeps the last
snapshot. A client error, or a client no longer configured, changes nothing: the entry is read
again at the next round.

Never logs a name, a message of the client or an exception text: ids and exception types only.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime

from app.config_store import ConfigStore
from app.download_client import DownloadClientError
from app.download_clients import DownloadClients
from app.download_models import FINAL_PHASES
from app.queue_store import QueueStore

log = logging.getLogger("monkarr.downloads")

DEFAULT_INTERVAL_SECONDS = 15.0


class DownloadMonitor:
    def __init__(
        self,
        *,
        queue: QueueStore,
        store: ConfigStore,
        clients: DownloadClients,
        now: Callable[[], datetime],
        interval: float = DEFAULT_INTERVAL_SECONDS,
    ) -> None:
        self._queue = queue
        self._store = store
        self._clients = clients
        self._now = now
        self._interval = interval
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.wait({task})

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            try:
                await self.poll_once()
            except Exception as error:
                log.error("download monitor error: %s", type(error).__name__)

    async def poll_once(self) -> int:
        """Read the progress of every followed entry once. Returns the number of entries updated."""
        settings = self._store.load()
        updated = 0
        for item_id, kind, download_id in await self._queue.followed_downloads(self._now()):
            await self._clients.detect("sabnzbd" if kind == "sabnzbd" else "nzbget", settings)
            client = self._clients.of_entry(kind, settings)
            if not client.configured():
                continue  # its settings were cleared: nothing can be read
            try:
                progress = await client.find(download_id, self._now())
            except DownloadClientError as error:
                log.info("item %d: %s not readable (%s)", item_id, client.kind, error.diagnostic)
                continue  # state kept, retried at the next round
            except Exception as error:
                log.error("item %d: download read failed: %s", item_id, type(error).__name__)
                continue
            if progress is None:
                stored = await self._queue.mark_download_gone(item_id, download_id, self._now())
                if stored:
                    log.info("item %d: no longer in %s", item_id, client.kind)
            else:
                stored = await self._queue.store_download(
                    item_id, download_id, progress, self._now()
                )
                if stored and progress.phase in FINAL_PHASES:
                    log.info("item %d: download settled (%s)", item_id, progress.phase)
            updated += int(stored)
        return updated
