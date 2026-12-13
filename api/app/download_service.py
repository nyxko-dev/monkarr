"""Download progress with a short per-run cache.

Several browser tabs (or a fast poll) must not hammer NZBGet: the progress of a
run is computed at most once per `CACHE_SECONDS`, and concurrent requests of the
same run share that one computation. Failures are not cached.
"""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.download_models import DownloadProgress
from app.nzbget_progress import JsonRpcTransport, NzbgetProgressClient
from app.settings_models import NzbgetSettings

CACHE_SECONDS = 1.0


@dataclass
class _Slot:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    value: DownloadProgress | None = None
    computed_at: float = 0.0


class DownloadProgressService:
    """`get` = cached `NzbgetProgressClient.fetch`, keyed by run id."""

    def __init__(
        self,
        transport: JsonRpcTransport,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = NzbgetProgressClient(transport)
        self._clock = clock
        self._now = now
        self._slots: dict[str, _Slot] = {}

    async def get(
        self, run_id: str, settings: NzbgetSettings, nzbget_id: int
    ) -> DownloadProgress | None:
        """Progress of the run's NZB, None if NZBGet does not have it (not cached).

        Raises NzbgetProgressError if NZBGet cannot be read.
        """
        self._sweep()
        slot = self._slots.setdefault(run_id, _Slot())
        async with slot.lock:
            if slot.value is not None and self._clock() - slot.computed_at < CACHE_SECONDS:
                return slot.value
            value = await self._client.find(settings, nzbget_id, self._now())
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
