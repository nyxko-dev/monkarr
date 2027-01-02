"""Wiring of the application services (built once, at startup)."""

import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

import httpx2
from argon2 import PasswordHasher

from app.api_key import ApiKeyService
from app.api_models import ClientTestResult, ConnectionTestResult
from app.auth import AuthPolicy, AuthService, LoginThrottle
from app.byparr_check import check_byparr
from app.config import AppConfig
from app.config_store import ConfigStore
from app.download_clients import DownloadClients
from app.download_monitor import DEFAULT_INTERVAL_SECONDS, DownloadMonitor
from app.download_service import DownloadProgressService
from app.nntp_check import check_nntp
from app.nzbget_check import check_nzbget
from app.nzbget_client import NzbgetPusher
from app.nzbget_progress import JsonRpcTransport
from app.nzbget_push import push_nzb
from app.nzbget_rpc import post_jsonrpc
from app.ocr import OcrEngine
from app.queue_logs import QueueLogStore
from app.queue_store import QueueStore
from app.queue_worker import DEFAULT_POLL_SECONDS, QueueWorker
from app.rss_feeds import FeedService
from app.rss_fetch import FeedFetcher
from app.rss_items import ItemStore
from app.rss_refresh import FeedRefresher
from app.sabnzbd_check import check_sabnzbd
from app.sabnzbd_http import SabnzbdTransport, call_api
from app.search_runner import SearchRunner
from app.sessions import SessionStore
from app.settings_models import ByparrSettings, NzbgetSettings, SabnzbdSettings, UsenetSettings
from app.usenet.engine import NativeSearchRunner, SearchConfig

NntpChecker = Callable[[UsenetSettings], Awaitable[ConnectionTestResult]]
NzbgetChecker = Callable[[NzbgetSettings], Awaitable[ClientTestResult]]
SabnzbdChecker = Callable[[SabnzbdSettings], Awaitable[ClientTestResult]]
ByparrChecker = Callable[[ByparrSettings], Awaitable[ClientTestResult]]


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
    """JSON-RPC transport of the NZBGet progress and edit calls (tests inject a fake)."""
    sabnzbd_checker: SabnzbdChecker | None = None
    sabnzbd_transport: SabnzbdTransport | None = None
    """Transport of every SABnzbd API call (tests inject a fake; no real network)."""
    rss_transport: httpx2.AsyncBaseTransport | None = None
    """Transport of the feed fetches and Byparr calls (tests inject a mock; no real network)."""
    worker_poll_seconds: float = DEFAULT_POLL_SECONDS
    """How often the queue worker looks at the queue when nothing woke it."""
    download_poll_seconds: float = DEFAULT_INTERVAL_SECONDS
    """How often the download monitor reads the clients for the sent entries (ADR 0014)."""
    search_runner: SearchRunner | None = None
    """The search engine of the queue worker (tests inject a fake; default: the native search)."""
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
    sabnzbd_checker: SabnzbdChecker
    byparr_checker: ByparrChecker
    clients: DownloadClients
    """The download clients (NZBGet, SABnzbd, ADR 0021) bound to their transports."""
    downloads: DownloadProgressService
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
    feeds = FeedService(database, store.box, fetcher, options.now, lambda: store.load().byparr)
    items = ItemStore(database, store.box)
    queue = QueueStore(database)
    queue_logs = QueueLogStore(database)
    clients = DownloadClients(
        nzbget_pusher=options.nzbget_pusher or push_nzb,
        nzbget_transport=options.nzbget_transport or post_jsonrpc,
        sabnzbd_transport=options.sabnzbd_transport or call_api,
    )
    monitor = DownloadMonitor(
        queue=queue,
        store=store,
        clients=clients,
        now=options.now,
        interval=options.download_poll_seconds,
    )
    worker = QueueWorker(
        queue=queue,
        items=items,
        feeds=feeds,
        store=store,
        runner=options.search_runner or NativeSearchRunner(SearchConfig.from_env(environ)),
        logs=queue_logs,
        clients=clients,
        now=options.now,
        poll_seconds=options.worker_poll_seconds,
        enabled=options.worker_enabled,
        monitor=monitor,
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
        sabnzbd_checker=options.sabnzbd_checker or _sabnzbd_checker(clients.sabnzbd_transport),
        byparr_checker=_byparr_checker(options.rss_transport),
        clients=clients,
        downloads=DownloadProgressService(clock=options.clock, now=options.now),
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


def _sabnzbd_checker(transport: SabnzbdTransport) -> SabnzbdChecker:
    """The SABnzbd test bound to the SABnzbd transport (the fake one in the tests)."""

    async def check(settings: SabnzbdSettings) -> ClientTestResult:
        return await check_sabnzbd(settings, transport=transport)

    return check


def _byparr_checker(transport: httpx2.AsyncBaseTransport | None) -> ByparrChecker:
    """The Byparr test bound to the feed transport (a mock in the tests)."""

    async def check(settings: ByparrSettings) -> ClientTestResult:
        return await check_byparr(
            settings.url, timeout_seconds=settings.timeout_seconds, transport=transport
        )

    return check
