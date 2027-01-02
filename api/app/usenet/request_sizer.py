"""Size of the requests read around a hit, adapted to the server (R24.4).

A request costs a fixed latency plus a time proportional to its articles, so on a fast link
large requests read faster than small ones. The size starts at `base` and doubles, up to
`cap`, while the measured throughput of the completed requests (articles per second, one
request at a time, whatever the others do) keeps improving; as soon as a doubling does not
improve it by `GAIN` the size goes back to the previous one and stays there. A small post
never leaves the base size: it is over before enough requests have completed.
"""

from collections.abc import Callable

GAIN = 1.10
"""A larger size is kept only when its requests are at least this much faster per article."""


class RequestSizer:
    def __init__(self, base: int, cap: int, batch: Callable[[], int]) -> None:
        self._base = base
        self._cap = max(base, cap)
        self._batch = batch
        self._size = base
        self._rates: dict[int, list[float]] = {}
        self._previous_rate: float | None = None
        self._locked = self._cap == base

    @property
    def size(self) -> int:
        """Articles of the next request while the post is not known to be near its end."""
        return self._size

    @property
    def base(self) -> int:
        return self._base

    def record(self, size: int, articles: int, seconds: float) -> None:
        """A request that was asked for `size` articles read `articles` of them in `seconds`.
        Only requests of the current size count: the few that were in flight when it
        changed say nothing about it."""
        if self._locked or size != self._size or articles < size:
            return
        rates = self._rates.setdefault(size, [])
        rates.append(articles / max(seconds, 1e-6))
        if len(rates) < max(2, self._batch() // 2):
            return
        rate = sum(rates) / len(rates)
        if self._previous_rate is not None and rate < self._previous_rate * GAIN:
            self._size = size // 2  # the doubling did not pay: back to the previous size
            self._locked = True
            return
        self._previous_rate = rate
        self._size = min(self._cap, size * 2)
        self._locked = self._size == size  # already at the cap
