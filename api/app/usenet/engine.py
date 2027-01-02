"""The direct search: `NativeSearchRunner.run(spec, on_line) -> RunOutcome` (ADR 0002).

It is the search engine of the queue worker: one run at a time, a maximum duration,
cancellation that leaves nothing behind, a redacted log through `on_line`, and a `RunOutcome`
whose NZB is built in memory (nothing is written to disk).

Steps of a run, per group in the order given (the first group with a complete or acceptable
post wins):

1. the header commands of the server are negotiated once (capabilities.py);
2. the window of the settings is turned into article numbers (window_bounds.py);
3. the window is read by sampling, then around the first hit (group_search.py);
4. the best post is chosen (complete first, else within the tolerance; the poster only breaks
   ties), its overviews are read and the NZB is written (nzb_writer.py).

Every log line is a fixed format: the arguments of the run at its start (R24.13), then numbers
and group names, and the elapsed time at its end; the text of a server reply and any secret
never appear in it (the reference password is only written as a mask).
"""

import asyncio
import logging
import os
import ssl
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from app.nzb_file import MAX_NZB_BYTES, RetrievedNzb
from app.redaction import MASK, EventLevel, Redactor
from app.run_spec import RunSpec
from app.search_runner import (
    DEFAULT_TIMEOUT_SECONDS,
    ENV_TIMEOUT,
    RunnerBusyError,
    RunOutcome,
)
from app.usenet.capabilities import negotiate
from app.usenet.command_race import CommandRaces
from app.usenet.errors import (
    NntpAuthError,
    NntpCommandError,
    NntpLimitError,
    NntpTransportError,
    SearchFailedError,
)
from app.usenet.group_search import GroupSearch
from app.usenet.headers import HeaderProfile, HeaderSource, LineMatcher
from app.usenet.nntp_client import NntpConnection
from app.usenet.nzb_writer import build_nzb, nzb_file_name
from app.usenet.pool import DEFAULT_RETRY_DELAY_SECONDS, ConnectionPool
from app.usenet.post_assembly import Post, PostAssembler
from app.usenet.sampler import DEFAULT_TUNING, Tuning
from app.usenet.window_bounds import TimeWindow, find_article_range, window_times

log = logging.getLogger("monkarr.usenet")

LineSink = Callable[[EventLevel, str], None]
CONNECT_TIMEOUT_SECONDS = 20.0
MAX_RESOLVE_ATTEMPTS = 3
MAX_POSTER_CANDIDATES = 8


@dataclass(frozen=True)
class SearchConfig:
    """Engine options that are not user settings."""

    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    """Maximum duration of a run (R6.7)."""
    connect_timeout: float = CONNECT_TIMEOUT_SECONDS
    retry_delay: float = DEFAULT_RETRY_DELAY_SECONDS
    tuning: Tuning = DEFAULT_TUNING
    """Sizes of the probes, chunks and bound search (tests shrink them)."""
    ssl_context: ssl.SSLContext | None = None
    """Tests only: a context trusting the fake server's certificate. Default: the system
    trust store, certificate chain and host name verified."""

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> SearchConfig:
        env = os.environ if environ is None else environ
        return cls(timeout_seconds=float(env.get(ENV_TIMEOUT, DEFAULT_TIMEOUT_SECONDS)))


def _secrets(spec: RunSpec) -> list[str]:
    """Every value that must never appear in a log line."""
    usenet = spec.settings.usenet
    values = [
        spec.reference_password.get_secret_value() if spec.reference_password else "",
        usenet.password.get_secret_value() if usenet.password else "",
        usenet.username or "",
    ]
    return [value for value in values if value]


def _utc(moment: int) -> str:
    return datetime.fromtimestamp(moment, UTC).strftime("%d.%m.%Y %H:%M UTC")


def format_elapsed(seconds: float) -> str:
    """Duration of a run for the log: `8.4 s`, `1 min 12 s`, `1 h 02 min 03 s`."""
    if seconds < 60:
        return f"{seconds:.1f} s"
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours} h {minutes:02d} min {secs:02d} s"
    return f"{minutes} min {secs:02d} s"


def _arguments(spec: RunSpec, times: TimeWindow, connections: int) -> list[str]:
    """The arguments of a run as log lines (R24.13). The reference password is only shown as
    a mask; the Usenet host and credentials are never part of it."""
    window = spec.window
    if window.timestamp is not None:
        moment = datetime.fromtimestamp(window.timestamp, UTC).strftime("%d.%m.%Y %H:%M:%S UTC")
    else:
        moment = window.day.strftime("%d.%m.%Y")
    return [
        "Arguments provided:",
        f"Release:     {spec.title}",
        f"Header:      {spec.subject}",
        f"Poster:      {spec.poster or 'none'}",
        f"Password:    {MASK if spec.reference_password else 'none'}",
        f"Groups:      {', '.join(spec.groups)}",
        f"Date:        {moment}",
        f"Window:      {_utc(times.start)} to {_utc(times.end)}",
        f"Category:    {spec.client_category or 'none'}",
        f"Connections: {connections}",
    ]


class NativeSearchRunner:
    """Searches the Usenet server directly; at most one run at a time."""

    def __init__(self, config: SearchConfig | None = None) -> None:
        self._config = config or SearchConfig()
        self._busy = False

    @property
    def busy(self) -> bool:
        return self._busy

    async def run(
        self,
        spec: RunSpec,
        on_line: LineSink,
        on_started: Callable[[], None] | None = None,
    ) -> RunOutcome:
        """Execute one run and return its outcome.

        Raises RunnerBusyError if a run is in progress and re-raises CancelledError after
        having closed every connection.
        """
        if self._busy:
            raise RunnerBusyError("a run is already in progress")
        self._busy = True
        redactor = Redactor(_secrets(spec))
        started = time.monotonic()

        def emit(level: EventLevel, message: str) -> None:
            on_line(level, redactor.clean(message))

        try:
            return await self._outcome(spec, emit, on_started)
        finally:
            self._busy = False
            try:
                emit("info", f"Elapsed: {format_elapsed(time.monotonic() - started)}")
            except Exception:  # the log may be closed when a run is cancelled
                log.warning("the elapsed line could not be written")

    async def _outcome(
        self, spec: RunSpec, emit: LineSink, on_started: Callable[[], None] | None
    ) -> RunOutcome:
        try:
            if on_started is not None:
                on_started()
            async with asyncio.timeout(self._config.timeout_seconds):
                nzb = await _Run(spec, self._config, emit).execute()
        except TimeoutError:
            emit("error", "The run exceeded the time limit and was stopped")
            return RunOutcome("timeout")
        except SearchFailedError as error:
            emit("error", f"Search failed: {error}")
            return RunOutcome("failed")
        except asyncio.CancelledError:
            raise
        except Exception as error:
            log.error("native search failed: %s", type(error).__name__)
            emit("error", "Internal error while running the search")
            return RunOutcome("failed")
        if nzb is None:
            emit("error", "No results found in the search window")
            return RunOutcome("failed")
        return RunOutcome("succeeded", nzb)


class _PhaseClock:
    """Wall time of the phases of a group search, and the CPU time the process spent meanwhile
    (a CPU time close to the wall time means the search is bound by the client, not the server)."""

    def __init__(self) -> None:
        self._start = self._mark = time.monotonic()
        self._cpu = time.process_time()

    def lap(self) -> float:
        now = time.monotonic()
        elapsed, self._mark = now - self._mark, now
        return elapsed

    def total(self) -> float:
        return time.monotonic() - self._start

    def cpu(self) -> float:
        return time.process_time() - self._cpu


def _rate(articles: int, seconds: float) -> int:
    """Articles per second of a phase, 0 when it took no measurable time."""
    return round(articles / seconds) if seconds > 0 else 0


class _Run:
    """State of one run (connections, negotiated profile)."""

    def __init__(self, spec: RunSpec, config: SearchConfig, emit: LineSink) -> None:
        self._spec = spec
        self._config = config
        self._emit = emit
        self._usenet = spec.settings.usenet
        self._settings = spec.settings.search_window
        self._profile: HeaderProfile | None = None
        self._pool = ConnectionPool(
            self._open_plain,
            self._usenet.connections,
            retries=self._settings.overview_retries,
            retry_delay=config.retry_delay,
            compressed_factory=self._open_compressed,
        )
        self._races: CommandRaces | None = None

    # --- connections ------------------------------------------------------------------------

    async def _open_plain(self) -> NntpConnection:
        """A connected, authenticated connection; a failed attempt is retried."""
        retries = self._settings.overview_retries
        for attempt in range(1, retries + 1):
            try:
                return await NntpConnection.open(
                    self._usenet,
                    timeout=float(self._settings.overview_timeout),
                    connect_timeout=self._config.connect_timeout,
                    ssl_context=self._config.ssl_context,
                )
            except NntpAuthError:
                raise SearchFailedError(
                    "Authentication failed: check the Usenet user name and password"
                ) from None
            except NntpLimitError:
                raise
            except NntpTransportError:
                if attempt == retries:
                    raise SearchFailedError("The Usenet server cannot be reached") from None
                await asyncio.sleep(self._config.retry_delay * attempt)
        raise SearchFailedError("The Usenet server cannot be reached")  # pragma: no cover

    async def _open_compressed(self) -> NntpConnection:
        """A connection of the pool with XFEATURE COMPRESS GZIP on, for the commands whose
        compressed reply needs it (it cannot be undone, so the others use `_open_plain`)."""
        connection = await self._open_plain()
        try:
            ready = await connection.enable_compression()
        except BaseException:
            connection.abort()
            raise
        if not ready:
            connection.abort()
            raise NntpTransportError("compression refused")
        return connection

    # --- the run ----------------------------------------------------------------------------

    async def execute(self) -> RetrievedNzb | None:
        spec = self._spec
        times = window_times(spec.window)
        for line in _arguments(spec, times, self._usenet.connections):
            self._emit("info", line)
        if not self._usenet.host or not self._usenet.username or self._usenet.password is None:
            raise SearchFailedError("The Usenet provider is incomplete")
        try:
            for group in spec.groups:
                nzb = await self._search_group(group, times)
                if nzb is not None:
                    return nzb
            return None
        except NntpLimitError:
            raise SearchFailedError(
                "The Usenet server refused the connection (too many connections?)"
            ) from None
        finally:
            await self._pool.close()

    async def _prepare(self, group: str) -> HeaderSource | None:
        """Source of `group` with the server's commands negotiated; None if the group is not
        on the server or has no article."""
        try:
            if self._profile is None or self._races is None:
                negotiation = await negotiate(self._open_plain, group)
                self._profile = negotiation.profile
                self._pool.adopt(negotiation.connection)
                self._emit("info", f"Header commands: {self._profile.describe()}")
                self._races = CommandRaces.for_profile(
                    self._profile,
                    max(2, self._pool.size // 4),
                    lambda line: self._emit("info", line),
                )
                source = HeaderSource(self._pool, self._profile, group, self._races)
                source.info = negotiation.info
            else:
                source = HeaderSource(self._pool, self._profile, group, self._races)
                await source.select()
        except NntpCommandError as error:
            self._emit("warning", f"Group {group} is not available on the server ({error.code})")
            return None
        info = source.info
        if info.count <= 0 or info.high < info.low:
            self._emit("warning", f"Group {group} has no article")
            return None
        self._emit("info", f"Group {group}: articles {info.low}-{info.high}")
        return source

    async def _search_group(self, group: str, times_window: TimeWindow) -> RetrievedNzb | None:
        self._emit("info", f"Searching in group '{group}' ...")
        clock = _PhaseClock()
        source = await self._prepare(group)
        if source is None:
            return None
        connect = clock.lap()
        window = await find_article_range(
            source.date_at,
            source.info.low,
            source.info.high,
            times_window,
            parallel=self._pool.size,
            tuning=self._config.tuning,
        )
        bounds = clock.lap()
        self._emit(
            "info",
            f"Window: articles {window.first}-{window.last} "
            f"({window.last - window.first + 1} articles)",
        )
        assembler = PostAssembler()
        search = GroupSearch(
            source,
            LineMatcher(self._spec.subject),
            assembler,
            self._emit,
            width=lambda: self._pool.size,
            tuning=self._config.tuning,
            races=self._races,
        )
        await search.run(window)
        reading = clock.lap()
        stats = search.stats
        self._emit(
            "info",
            f"Search done: {stats.articles} articles read in {stats.requests} request(s), "
            f"{assembler.hit_count} matching header(s), "
            f"{_rate(stats.articles, reading)} articles/s",
        )
        nzb = await self._conclude(group, source, assembler)
        final = clock.lap()
        self._emit(
            "info",
            f"Timing: connection {format_elapsed(connect)}, "
            f"window bounds {format_elapsed(bounds)}, "
            f"sampling {format_elapsed(stats.sampling_seconds)}, "
            f"around the hit {format_elapsed(stats.around_seconds)}, "
            f"final overviews {format_elapsed(final)}; CPU {format_elapsed(clock.cpu())} "
            f"of {format_elapsed(clock.total())}",
        )
        return nzb

    # --- the post ---------------------------------------------------------------------------

    async def _conclude(
        self, group: str, source: HeaderSource, assembler: PostAssembler
    ) -> RetrievedNzb | None:
        candidates = assembler.complete_posts()
        if not candidates:
            candidates = assembler.acceptable_posts()
        if not candidates:
            self._describe_rejection(assembler)
            return None
        candidates = await self._poster_first(candidates, source)
        for post in candidates[:MAX_RESOLVE_ATTEMPTS]:
            if await self._resolve(post, source) and (post.is_complete or post.is_acceptable):
                self._describe(post, post.is_complete)
                return self._nzb(post, group)
            self._emit("warning", "A candidate lost segments that the server no longer lists")
        return None

    async def _poster_first(self, posts: list[Post], source: HeaderSource) -> list[Post]:
        """Several candidates and a known poster: the poster's posts come first (tie-break)."""
        poster = self._spec.poster
        if not poster or len(posts) < 2:
            return posts
        head = posts[:MAX_POSTER_CANDIDATES]
        firsts = {id(post): min(post.hits(), key=lambda hit: hit.number) for post in head}
        unread = [hit.number for hit in firsts.values() if hit.overview is None]
        found = await source.overviews(unread) if unread else {}
        wanted = poster.casefold()

        def is_from_poster(post: Post) -> bool:
            first = firsts.get(id(post))
            if first is None:
                return False
            overview = first.overview or found.get(first.number)
            return overview is not None and wanted in overview.poster.casefold()

        matching = [post for post in posts if is_from_poster(post)]
        return matching + [post for post in posts if post not in matching]

    async def _resolve(self, post: Post, source: HeaderSource) -> bool:
        """Read the overview (Message-ID, size, date, poster) of every segment that lacks it,
        then drop the segments the server no longer lists. False if nothing is left."""
        missing = [hit.number for hit in post.hits() if hit.overview is None]
        if missing:
            found = await source.overviews(missing)
            for hit in post.hits():
                if hit.overview is None:
                    hit.overview = found.get(hit.number)
        for name in list(post.files):
            file = post.files[name]
            file.segments = {n: h for n, h in file.segments.items() if h.overview is not None}
            if not file.segments:
                del post.files[name]
        return bool(post.files)

    def _nzb(self, post: Post, group: str) -> RetrievedNzb:
        spec = self._spec
        password = spec.reference_password.get_secret_value() if spec.reference_password else None
        content = build_nzb(post, group=group, title=spec.title, password=password)
        if len(content) > MAX_NZB_BYTES:
            raise SearchFailedError("The NZB is too large")
        return RetrievedNzb(file_name=nzb_file_name(spec.title), content=content)

    def _describe(self, post: Post, complete: bool) -> None:
        files = len(post.files)
        segments = post.segments_present
        if complete:
            self._emit("info", f"Post complete: {files} file(s), {segments} segment(s)")
            return
        self._emit(
            "warning",
            f"Best post is incomplete but within the tolerance: {post.files_missing} file(s) "
            f"and {post.segments_missing_percent:.2f} % of the segments missing "
            f"({segments}/{post.segments_expected} segments)",
        )

    def _describe_rejection(self, assembler: PostAssembler) -> None:
        posts = assembler.posts()
        if not posts:
            return
        best = posts[0]
        self._emit(
            "warning",
            f"Best candidate is too incomplete: {best.files_missing} file(s) and "
            f"{best.segments_missing_percent:.2f} % of the segments missing "
            f"({len(best.files)} file(s) found)",
        )
