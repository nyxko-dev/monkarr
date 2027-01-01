"""Wiring of the application services (built once, at startup)."""

import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

import httpx2
from argon2 import PasswordHasher

from app.api_key import ApiKeyService
from app.api_models import ConnectionTestResult, NzbgetTestResult
from app.auth import AuthPolicy, AuthService, LoginThrottle
from app.config import AppConfig
from app.config_store import ConfigStore
from app.download_monitor import DEFAULT_INTERVAL_SECONDS, DownloadMonitor
from app.download_service import DownloadProgressService
from app.nntp_check import check_nntp
from app.nzbget_check import check_nzbget
from app.nzbget_progress import JsonRpcTransport
from app.nzbget_push import push_nzb
from app.nzbget_rpc import post_jsonrpc
from app.nzbget_send import NzbgetPusher
from app.ocr import OcrEngine
from app.queue_logs import QueueLogStore
from app.queue_store import QueueStore
from app.queue_worker import DEFAULT_POLL_SECONDS, QueueWorker
from app.rss_feeds import FeedService
from app.rss_fetch import FeedFetcher
from app.rss_items import ItemStore
from app.rss_refresh import FeedRefresher
from app.runner import NzbMonkeyRunner, RunnerConfig
from app.sessions import SessionStore
from app.settings_models import NzbgetSettings, UsenetSettings

NntpChecker = Callable[[UsenetSettings], Awaitable[ConnectionTestResult]]
NzbgetChecker = Callable[[NzbgetSettings], Awaitable[NzbgetTestResult]]


@dataclass
class ServiceOptions:
    """Overridable collaborators (tests inject clocks, fast hashers, fakes)."""

    clock: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    hasher: PasswordHasher = field(default_factory=PasswordHasher)
    auth_policy: AuthPolicy = field(default_factory=AuthPolicy)
    idle_seconds: float | None = None
    absolute_seconds: float | None = None
    ocr: OcrEngine | None = None
    nntp_checker: NntpChecker | None = None
    nzbget_checker: NzbgetChecker | None = None
    nzbget_pusher: NzbgetPusher | None = None
    nzbget_transport: JsonRpcTransport | None = None
    """JSON-RPC transport of the download progress calls (tests inject a fake)."""
    rss_transport: httpx2.AsyncBaseTransport | None = None
    """Transport of the feed fetches and Byparr calls (tests inject a mock; no real network)."""
    worker_poll_seconds: float = DEFAULT_POLL_SECONDS
    """How often the queue worker looks at the queue when nothing woke it."""
    download_poll_seconds: float = DEFAULT_INTERVAL_SECONDS
    """How often the download monitor reads NZBGet for the sent entries (ADR 0014)."""
    worker_enabled: bool = True
    """False: the worker loop does not run (tests drive `run_once` by hand)."""


@dataclass
class Services:
    config: AppConfig
    store: ConfigStore
    auth: AuthService
    throttle: LoginThrottle
    policy: AuthPolicy
    sessions: SessionStore
    ocr: OcrEngine
    now: Callable[[], datetime]
    nntp_checker: NntpChecker
    nzbget_checker: NzbgetChecker
    nzbget_pusher: NzbgetPusher
    downloads: DownloadProgressService
    nzbget_transport: JsonRpcTransport
    """JSON-RPC transport of the calls that read or edit the NZBGet queue."""
    feeds: FeedService
    items: ItemStore
    refresher: FeedRefresher
    api_keys: ApiKeyService
    queue: QueueStore
    queue_logs: QueueLogStore
    worker: QueueWorker
    download_monitor: DownloadMonitor

    def close(self) -> None:
        """Release the database (at shutdown)."""
        self.store.close()


def build_services(
    environ: Mapping[str, str], options: ServiceOptions, config: AppConfig | None = None
) -> Services:
    """Create every service from the environment.

    Fails fast (ConfigStoreError, ConfigError, AdminPasswordMissingError) with a
    clear message when `MONKARR_SECRET_KEY`, the admin password or another setting
    is missing or invalid.
    """
    config = config or AppConfig.from_env(environ)
    store = ConfigStore.from_env(environ)
    auth = AuthService.bootstrap(
        store,
        config.admin_username,
        config.admin_password.get_secret_value() if config.admin_password else None,
        options.hasher,
    )
    config = replace(config, admin_password=None)  # the plaintext is no longer needed
    policy = options.auth_policy
    session_args: dict[str, float] = {}
    if options.idle_seconds is not None:
        session_args["idle_seconds"] = options.idle_seconds
    if options.absolute_seconds is not None:
        session_args["absolute_seconds"] = options.absolute_seconds
    database = store.database  # opens, migrates and key-checks monkarr.db (fails fast)
    fetcher = FeedFetcher(config.app_version, transport=options.rss_transport)
    feeds = FeedService(database, store.box, fetcher, options.now, lambda: store.load().byparr.url)
    items = ItemStore(database, store.box)
    queue = QueueStore(database)
    queue_logs = QueueLogStore(database)
    pusher = options.nzbget_pusher or push_nzb
    monitor = DownloadMonitor(
        queue=queue,
        store=store,
        transport=options.nzbget_transport or post_jsonrpc,
        now=options.now,
        interval=options.download_poll_seconds,
    )
    worker = QueueWorker(
        queue=queue,
        items=items,
        feeds=feeds,
        store=store,
        runner=NzbMonkeyRunner(RunnerConfig.from_env(environ)),
        logs=queue_logs,
        pusher=pusher,
        now=options.now,
        poll_seconds=options.worker_poll_seconds,
        enabled=options.worker_enabled,
        monitor=monitor,
        nzbget_transport=options.nzbget_transport or post_jsonrpc,
    )
    return Services(
        config=config,
        store=store,
        auth=auth,
        throttle=LoginThrottle(
            window_seconds=policy.window_seconds,
            max_per_ip=policy.max_failures_per_ip,
            max_global=policy.max_failures_global,
            clock=options.clock,
        ),
        policy=policy,
        sessions=SessionStore(clock=options.clock, **session_args),
        ocr=options.ocr or OcrEngine(),
        now=options.now,
        nntp_checker=options.nntp_checker or check_nntp,
        nzbget_checker=options.nzbget_checker or check_nzbget,
        nzbget_pusher=pusher,
        downloads=DownloadProgressService(
            options.nzbget_transport or post_jsonrpc, clock=options.clock, now=options.now
        ),
        nzbget_transport=options.nzbget_transport or post_jsonrpc,
        feeds=feeds,
        items=items,
        refresher=FeedRefresher(
            feeds, items, fetcher, options.now, lambda: store.load().exclusions
        ),
        api_keys=ApiKeyService(store),
        queue=queue,
        queue_logs=queue_logs,
        worker=worker,
        download_monitor=monitor,
    )
