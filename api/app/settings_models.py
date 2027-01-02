"""Persistent settings models, their public (secret-free) view and update semantics.

Secrets (Usenet password, NZBGet password, SABnzbd API key) are `SecretStr`: they never appear in
repr, in a default dump or in validation errors. They are write-only through the
update model and only readable as a `configured` flag through the public view.
"""

import re
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    SerializationInfo,
    StrictBool,
    field_serializer,
    model_validator,
)

from app.categories import DEFAULT_RULES, CategoryRule
from app.client_profiles import NzbgetProfileId, SabnzbdProfileId
from app.parse_settings import (
    ExclusionSettings,
    LabelSettings,
    default_exclusions,
    default_labels,
)
from app.search_window import TIMESTAMP_MARGIN_HOURS, WINDOW_MARGIN_HOURS
from app.validation import check_field, check_host, check_http_url

MAX_CONNECTIONS = 100
MAX_RULES = 50
MIN_HOURS_BACK = 1
MIN_HOURS_FORWARD = 1
"""A margin of 0 is refused for both (R4.10)."""
MAX_WINDOW_HOURS = 168
"""One week: beyond it the direct search would scan far more headers than useful."""
DEFAULT_OVERVIEW_TIMEOUT = 15
"""Seconds a server may stay silent on a command before its connection is dropped (R4.11)."""
DEFAULT_OVERVIEW_RETRIES = 3
MIN_OVERVIEW_TIMEOUT = 1
MAX_OVERVIEW_TIMEOUT = 300
MIN_OVERVIEW_RETRIES = 1
MAX_OVERVIEW_RETRIES = 10
"""0 is refused for the timeout and the retries (R4.12)."""
DEFAULT_USENET_PORT = 563
DEFAULT_NZBGET_HOST = "nzbget"
DEFAULT_NZBGET_PORT = 6789
DEFAULT_SABNZBD_HOST = "sabnzbd"
DEFAULT_SABNZBD_PORT = 8080
MAX_URL_BASE_LENGTH = 100
ClientKind = Literal["nzbget", "sabnzbd"]
"""The download clients Monkarr can send NZBs to; one is active at a time (ADR 0021)."""
DEFAULT_CLIENT: ClientKind = "nzbget"
REVEAL_SECRETS_CONTEXT = "reveal_secrets"
"""Serialization context key: set to True to dump secrets in clear (storage only)."""
SECRET_MASK = "**********"  # noqa: S105 - display mask, not a secret
SECRET_FIELDS: frozenset[tuple[str, str]] = frozenset(
    {("usenet", "password"), ("nzbget", "password"), ("sabnzbd", "api_key")}
)
"""(section, field) of every secret: stored encrypted one by one, never in clear at rest.
`indexer.api_key_hash` is not listed: it is a SHA-256 hash of a random 256-bit key."""
MIN_RSS_CACHE_SECONDS = 30
MAX_RSS_CACHE_SECONDS = 86_400
DEFAULT_RSS_CACHE_SECONDS = 300
MAX_PUBLIC_URL_LENGTH = 300
MIN_HISTORY_DAYS = 1
MAX_HISTORY_DAYS = 365
DEFAULT_HISTORY_DAYS = 30
MIN_BYPARR_TIMEOUT_SECONDS = 10
MAX_BYPARR_TIMEOUT_SECONDS = 300
DEFAULT_BYPARR_TIMEOUT_SECONDS = 60
"""How long Byparr may take to open a page (its `maxTimeout`), for the feeds and the test."""


def _host(value: str) -> str:
    return check_host(value)


def _login(value: str) -> str:
    return check_field(value, "username")


def _category_name(value: str) -> str:
    check_field(value, "category")
    if value != value.strip():
        raise ValueError("category must not start or end with spaces")
    return value


def _secret(value: SecretStr) -> SecretStr:
    check_field(value.get_secret_value(), "password")
    return value


def _api_key(value: SecretStr) -> SecretStr:
    check_field(value.get_secret_value(), "api_key")
    return value


_URL_BASE_RE = re.compile(r"^(/[A-Za-z0-9._~-]+)*/?$")


def _url_base(value: str) -> str:
    """Empty, or a path such as `/sabnzbd` (letters, digits, `._~-`, no `..`); trailing `/`
    dropped."""
    if not _URL_BASE_RE.match(value) or any(part == ".." for part in value.split("/")):
        raise ValueError("url_base must be empty or a path such as /sabnzbd")
    return value.rstrip("/")


def _public_url(value: str) -> str:
    """http(s) URL with a host, no credentials, no query, no fragment; trailing `/` dropped."""
    check_field(value, "public_url")
    try:
        parts = urlsplit(value)
        _ = parts.port  # raises ValueError on a bad port
    except ValueError:
        raise ValueError("public_url must be an http(s) URL") from None
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or "?" in value
        or "#" in value
        or any(ch.isspace() for ch in value)
    ):
        raise ValueError("public_url must be an http(s) URL without credentials, query or fragment")
    return value.rstrip("/")


def _byparr_url(value: str) -> str:
    return check_http_url(value, "url")


Host = Annotated[str, AfterValidator(_host)]
ByparrUrl = Annotated[str, Field(min_length=1), AfterValidator(_byparr_url)]
PublicUrl = Annotated[
    str, Field(min_length=1, max_length=MAX_PUBLIC_URL_LENGTH), AfterValidator(_public_url)
]
RssCacheSeconds = Annotated[
    int, Field(strict=True, ge=MIN_RSS_CACHE_SECONDS, le=MAX_RSS_CACHE_SECONDS)
]
HistoryDays = Annotated[int, Field(strict=True, ge=MIN_HISTORY_DAYS, le=MAX_HISTORY_DAYS)]
ByparrTimeout = Annotated[
    int, Field(strict=True, ge=MIN_BYPARR_TIMEOUT_SECONDS, le=MAX_BYPARR_TIMEOUT_SECONDS)
]
Port = Annotated[int, Field(strict=True, ge=1, le=65535)]
Connections = Annotated[int, Field(strict=True, ge=1, le=MAX_CONNECTIONS)]
Login = Annotated[str, Field(min_length=1, max_length=300), AfterValidator(_login)]
Secret = Annotated[SecretStr, Field(min_length=1, max_length=300), AfterValidator(_secret)]
ApiKey = Annotated[SecretStr, Field(min_length=1, max_length=300), AfterValidator(_api_key)]
UrlBase = Annotated[str, Field(max_length=MAX_URL_BASE_LENGTH), AfterValidator(_url_base)]
CategoryName = Annotated[str, Field(max_length=300), AfterValidator(_category_name)]
HoursBack = Annotated[int, Field(strict=True, ge=MIN_HOURS_BACK, le=MAX_WINDOW_HOURS)]
OverviewTimeout = Annotated[
    int, Field(strict=True, ge=MIN_OVERVIEW_TIMEOUT, le=MAX_OVERVIEW_TIMEOUT)
]
OverviewRetries = Annotated[
    int, Field(strict=True, ge=MIN_OVERVIEW_RETRIES, le=MAX_OVERVIEW_RETRIES)
]
HoursForward = Annotated[int, Field(strict=True, ge=MIN_HOURS_FORWARD, le=MAX_WINDOW_HOURS)]

_BASE_CONFIG = ConfigDict(extra="forbid", hide_input_in_errors=True)


def _reveal(info: SerializationInfo) -> bool:
    context = info.context
    return isinstance(context, dict) and context.get(REVEAL_SECRETS_CONTEXT) is True


def _dump_secret(value: SecretStr | None, info: SerializationInfo) -> str | None:
    if value is None:
        return None
    return value.get_secret_value() if _reveal(info) else SECRET_MASK


class UsenetSettings(BaseModel):
    """Usenet provider used by the direct search."""

    model_config = _BASE_CONFIG

    host: Host | None = None
    port: Port = DEFAULT_USENET_PORT
    ssl: bool = True
    username: Login | None = None
    password: Secret | None = None
    connections: Connections = 4

    @field_serializer("password")
    def _serialize_password(self, value: SecretStr | None, info: SerializationInfo) -> str | None:
        return _dump_secret(value, info)


NzbgetApiProfile = Literal["auto"] | NzbgetProfileId
SabnzbdApiProfile = Literal["auto"] | SabnzbdProfileId
"""`auto`: the API profile follows the version the client reports; else forced (ADR 0023)."""


class NzbgetSettings(BaseModel):
    """NZBGet instance receiving the NZB (internal Docker network by default)."""

    model_config = _BASE_CONFIG

    host: Host = DEFAULT_NZBGET_HOST
    port: Port = DEFAULT_NZBGET_PORT
    ssl: bool = False
    username: Login | None = None
    password: Secret | None = None
    api_profile: NzbgetApiProfile = "auto"

    @field_serializer("password")
    def _serialize_password(self, value: SecretStr | None, info: SerializationInfo) -> str | None:
        return _dump_secret(value, info)


class SabnzbdSettings(BaseModel):
    """SABnzbd instance receiving the NZB (ADR 0021): its API answers at
    `http(s)://host:port{url_base}/api` and authenticates with the full API key."""

    model_config = _BASE_CONFIG

    host: Host = DEFAULT_SABNZBD_HOST
    port: Port = DEFAULT_SABNZBD_PORT
    ssl: bool = False
    url_base: UrlBase = ""
    api_key: ApiKey | None = None
    api_profile: SabnzbdApiProfile = "auto"

    @field_serializer("api_key")
    def _serialize_api_key(self, value: SecretStr | None, info: SerializationInfo) -> str | None:
        return _dump_secret(value, info)


class DownloadClientSettings(BaseModel):
    """Which download client receives the NZBs (ADR 0021): NZBGet by default."""

    model_config = _BASE_CONFIG

    active: ClientKind = DEFAULT_CLIENT


class CategorySettings(BaseModel):
    """Download client category names and forum label rules."""

    model_config = _BASE_CONFIG

    sonarr_category: CategoryName = "tv"
    radarr_category: CategoryName = "movies"
    rules: list[CategoryRule] = Field(
        default_factory=lambda: list(DEFAULT_RULES), max_length=MAX_RULES
    )


class SearchWindowSettings(BaseModel):
    """Direct search settings (UI tab "Search"): window margins in hours,
    one pair per kind of post date (R4.5, R4.6), and the Usenet overview request timeout (seconds)
    and retries (R4.11), and whether the post time typed on the New download page is in UTC by
    default (R4.9; a browser-only preference, the server never reads it)."""

    model_config = _BASE_CONFIG

    timestamp_hours_back: HoursBack = TIMESTAMP_MARGIN_HOURS
    timestamp_hours_forward: HoursForward = TIMESTAMP_MARGIN_HOURS
    day_hours_back: HoursBack = WINDOW_MARGIN_HOURS
    day_hours_forward: HoursForward = WINDOW_MARGIN_HOURS
    overview_timeout: OverviewTimeout = DEFAULT_OVERVIEW_TIMEOUT
    overview_retries: OverviewRetries = DEFAULT_OVERVIEW_RETRIES
    post_time_utc: StrictBool = False


class IndexerSettings(BaseModel):
    """Newznab indexer (ADR 0012): hashed API key, public base URL, RSS cache duration."""

    model_config = _BASE_CONFIG

    api_key_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    public_url: PublicUrl | None = None
    rss_cache_seconds: RssCacheSeconds = DEFAULT_RSS_CACHE_SECONDS


class ByparrSettings(BaseModel):
    """Byparr service solving Cloudflare for the feeds that use it (R14.8): one URL for all,
    and how long Byparr may take to open a page."""

    model_config = _BASE_CONFIG

    url: ByparrUrl | None = None
    timeout_seconds: ByparrTimeout = DEFAULT_BYPARR_TIMEOUT_SECONDS


class QueueSettings(BaseModel):
    """Queue history (ADR 0013): how long finished entries and their logs are kept."""

    model_config = _BASE_CONFIG

    history_days: HistoryDays = DEFAULT_HISTORY_DAYS


class AppSettings(BaseModel):
    """All persistent settings. Defaults apply when nothing is stored yet."""

    model_config = _BASE_CONFIG

    usenet: UsenetSettings = Field(default_factory=UsenetSettings)
    download_client: DownloadClientSettings = Field(default_factory=DownloadClientSettings)
    nzbget: NzbgetSettings = Field(default_factory=NzbgetSettings)
    sabnzbd: SabnzbdSettings = Field(default_factory=SabnzbdSettings)
    categories: CategorySettings = Field(default_factory=CategorySettings)
    search_window: SearchWindowSettings = Field(default_factory=SearchWindowSettings)
    indexer: IndexerSettings = Field(default_factory=IndexerSettings)
    queue: QueueSettings = Field(default_factory=QueueSettings)
    byparr: ByparrSettings = Field(default_factory=ByparrSettings)
    labels: LabelSettings = Field(default_factory=default_labels)
    exclusions: ExclusionSettings = Field(default_factory=default_exclusions)


def dump_for_storage(settings: AppSettings) -> dict[str, Any]:
    """Dump settings with secrets in clear: ONLY for the encrypted store."""
    return settings.model_dump(mode="json", context={REVEAL_SECRETS_CONTEXT: True})


# --- Public view: secrets replaced by a "configured" flag ---------------------------------


class SecretStatus(BaseModel):
    """Presence indicator replacing a secret value."""

    model_config = ConfigDict(frozen=True)

    configured: bool


class PublicUsenetSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    host: str | None
    port: int
    ssl: bool
    username: str | None
    password: SecretStatus
    connections: int


class PublicNzbgetSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    host: str
    port: int
    ssl: bool
    username: str | None
    password: SecretStatus
    api_profile: NzbgetApiProfile


class PublicSabnzbdSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    host: str
    port: int
    ssl: bool
    url_base: str
    api_key: SecretStatus
    api_profile: SabnzbdApiProfile


class PublicIndexerSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    api_key_configured: bool
    public_url: str | None
    rss_cache_seconds: int


class PublicSettings(BaseModel):
    """What the settings API may return: no secret value, ever."""

    model_config = ConfigDict(frozen=True)

    usenet: PublicUsenetSettings
    download_client: DownloadClientSettings
    nzbget: PublicNzbgetSettings
    sabnzbd: PublicSabnzbdSettings
    categories: CategorySettings
    search_window: SearchWindowSettings
    indexer: PublicIndexerSettings
    queue: QueueSettings
    byparr: ByparrSettings
    labels: LabelSettings
    exclusions: ExclusionSettings


def to_public(settings: AppSettings) -> PublicSettings:
    """Build the read-only view where each secret becomes `{"configured": bool}`."""
    usenet, nzbget, sabnzbd = settings.usenet, settings.nzbget, settings.sabnzbd
    return PublicSettings(
        usenet=PublicUsenetSettings(
            host=usenet.host,
            port=usenet.port,
            ssl=usenet.ssl,
            username=usenet.username,
            password=SecretStatus(configured=usenet.password is not None),
            connections=usenet.connections,
        ),
        nzbget=PublicNzbgetSettings(
            host=nzbget.host,
            port=nzbget.port,
            ssl=nzbget.ssl,
            username=nzbget.username,
            password=SecretStatus(configured=nzbget.password is not None),
            api_profile=nzbget.api_profile,
        ),
        download_client=settings.download_client,
        sabnzbd=PublicSabnzbdSettings(
            host=sabnzbd.host,
            port=sabnzbd.port,
            ssl=sabnzbd.ssl,
            url_base=sabnzbd.url_base,
            api_key=SecretStatus(configured=sabnzbd.api_key is not None),
            api_profile=sabnzbd.api_profile,
        ),
        categories=settings.categories,
        search_window=settings.search_window,
        indexer=PublicIndexerSettings(
            api_key_configured=settings.indexer.api_key_hash is not None,
            public_url=settings.indexer.public_url,
            rss_cache_seconds=settings.indexer.rss_cache_seconds,
        ),
        queue=settings.queue,
        byparr=settings.byparr,
        labels=settings.labels,
        exclusions=settings.exclusions,
    )


# --- Update model: write-only secret semantics --------------------------------------------


class _SecretUpdate(BaseModel):
    """Base for sections holding a secret.

    `password` absent/None keeps the stored value, a value replaces it and
    `clear_password=True` removes it. Giving both is ambiguous and refused.
    """

    model_config = _BASE_CONFIG

    password: Secret | None = None
    clear_password: bool = False

    @model_validator(mode="after")
    def _password_or_clear(self) -> _SecretUpdate:
        if self.password is not None and self.clear_password:
            raise ValueError("password and clear_password are mutually exclusive")
        return self


class UsenetUpdate(_SecretUpdate):
    """Partial update: only fields that are explicitly set are changed."""

    host: Host | None = None
    port: Port = DEFAULT_USENET_PORT
    ssl: bool = True
    username: Login | None = None
    connections: Connections = 4


class NzbgetUpdate(_SecretUpdate):
    """Partial update: only fields that are explicitly set are changed."""

    host: Host = DEFAULT_NZBGET_HOST
    port: Port = DEFAULT_NZBGET_PORT
    ssl: bool = False
    username: Login | None = None
    api_profile: NzbgetApiProfile = "auto"


class SabnzbdUpdate(BaseModel):
    """Partial update: only explicitly set fields change. `api_key` follows the write-only
    semantics of `_SecretUpdate` (absent keeps, a value replaces, `clear_api_key` removes)."""

    model_config = _BASE_CONFIG

    host: Host = DEFAULT_SABNZBD_HOST
    port: Port = DEFAULT_SABNZBD_PORT
    ssl: bool = False
    url_base: UrlBase = ""
    api_key: ApiKey | None = None
    clear_api_key: bool = False
    api_profile: SabnzbdApiProfile = "auto"

    @model_validator(mode="after")
    def _key_or_clear(self) -> SabnzbdUpdate:
        if self.api_key is not None and self.clear_api_key:
            raise ValueError("api_key and clear_api_key are mutually exclusive")
        return self


class DownloadClientUpdate(BaseModel):
    """Partial update: only explicitly set fields change."""

    model_config = _BASE_CONFIG

    active: ClientKind = DEFAULT_CLIENT


class CategoriesUpdate(BaseModel):
    """Partial update: only fields that are explicitly set are changed."""

    model_config = _BASE_CONFIG

    sonarr_category: CategoryName = "tv"
    radarr_category: CategoryName = "movies"
    rules: list[CategoryRule] = Field(default_factory=list, max_length=MAX_RULES)


class SearchWindowUpdate(BaseModel):
    """Partial update: only fields that are explicitly set are changed."""

    model_config = _BASE_CONFIG

    timestamp_hours_back: HoursBack = TIMESTAMP_MARGIN_HOURS
    timestamp_hours_forward: HoursForward = TIMESTAMP_MARGIN_HOURS
    day_hours_back: HoursBack = WINDOW_MARGIN_HOURS
    day_hours_forward: HoursForward = WINDOW_MARGIN_HOURS
    overview_timeout: OverviewTimeout = DEFAULT_OVERVIEW_TIMEOUT
    overview_retries: OverviewRetries = DEFAULT_OVERVIEW_RETRIES
    post_time_utc: StrictBool = False


class IndexerUpdate(BaseModel):
    """Partial update: only explicitly set fields change (the API key has its own route)."""

    model_config = _BASE_CONFIG

    public_url: PublicUrl | None = None
    rss_cache_seconds: RssCacheSeconds = DEFAULT_RSS_CACHE_SECONDS


class QueueUpdate(BaseModel):
    """Partial update: only explicitly set fields change."""

    model_config = _BASE_CONFIG

    history_days: HistoryDays = DEFAULT_HISTORY_DAYS


class ByparrUpdate(BaseModel):
    """Partial update: only explicitly set fields change (an explicit null clears the URL)."""

    model_config = _BASE_CONFIG

    url: ByparrUrl | None = None
    timeout_seconds: ByparrTimeout = DEFAULT_BYPARR_TIMEOUT_SECONDS


class SettingsUpdate(BaseModel):
    """Partial settings update; an omitted section or field is left untouched."""

    model_config = _BASE_CONFIG

    usenet: UsenetUpdate | None = None
    download_client: DownloadClientUpdate | None = None
    nzbget: NzbgetUpdate | None = None
    sabnzbd: SabnzbdUpdate | None = None
    categories: CategoriesUpdate | None = None
    search_window: SearchWindowUpdate | None = None
    indexer: IndexerUpdate | None = None
    queue: QueueUpdate | None = None
    byparr: ByparrUpdate | None = None
    labels: LabelSettings | None = None
    exclusions: ExclusionSettings | None = None


SECTIONS = (
    "usenet",
    "download_client",
    "nzbget",
    "sabnzbd",
    "categories",
    "search_window",
    "indexer",
    "queue",
    "byparr",
    "labels",
    "exclusions",
)


def apply_update(current: AppSettings, update: SettingsUpdate) -> AppSettings:
    """Return `current` with `update` applied; secrets follow write-only semantics.

    Non-secret fields change only when explicitly set (an explicit None on an
    optional field clears it). A secret changes only through a non-None
    `password` / `api_key` (replace) or `clear_password` / `clear_api_key` (remove).
    """
    data = dump_for_storage(current)
    for name in SECTIONS:
        section = getattr(update, name)
        if section is None:
            continue
        changes = section.model_dump(
            mode="json",
            exclude_unset=True,
            exclude={"password", "clear_password", "api_key", "clear_api_key"},
        )
        data[name].update(changes)
        if isinstance(section, SabnzbdUpdate):
            if section.clear_api_key:
                data[name]["api_key"] = None
            elif section.api_key is not None:
                data[name]["api_key"] = section.api_key.get_secret_value()
        if isinstance(section, _SecretUpdate):
            if section.clear_password:
                data[name]["password"] = None
            elif section.password is not None:
                data[name]["password"] = section.password.get_secret_value()
    return AppSettings.model_validate(data)
