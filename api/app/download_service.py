"""Download progress with a short per-run cache.

Several browser tabs (or a fast poll) must not hammer the download client: the progress of a
run is computed at most once per `CACHE_SECONDS`, and concurrent requests of the
same run share that one computation. Failures are not cached.
"""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.download_client import DownloadClient
from app.download_models import DownloadProgress

CACHE_SECONDS = 1.0


@dataclass
class _Slot:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    value: DownloadProgress | None = None
    computed_at: float = 0.0


class DownloadProgressService:
    """`get` = cached `DownloadClient.find`, keyed by run id."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._clock = clock
        self._now = now
        self._slots: dict[str, _Slot] = {}

    async def get(
        self, run_id: str, client: DownloadClient, download_id: str
    ) -> DownloadProgress | None:
        """Progress of the run's NZB, None if the client does not have it (not cached).

        Raises DownloadClientError if the client cannot be read.
        """
        self._sweep()
        slot = self._slots.setdefault(run_id, _Slot())
        async with slot.lock:
            if slot.value is not None and self._clock() - slot.computed_at < CACHE_SECONDS:
                return slot.value
            value = await client.find(download_id, self._now())
            if value is None:
                return None
            slot.value, slot.computed_at = value, self._clock()
            return value

    def _sweep(self) -> None:
        """Forget idle slots (bounded memory: one slot per polled run)."""
        now = self._clock()
        for run_id, slot in list(self._slots.items()):
            if not slot.lock.locked() and now - slot.computed_at >= CACHE_SECONDS:
                del self._slots[run_id]
