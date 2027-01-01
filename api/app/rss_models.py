"""Feed models: stored feed, HTTP output (`Feed`), input (`FeedWrite`, `FeedTestRequest`)."""

import re
from dataclasses import dataclass, field
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.rss_fetch import FeedSource
from app.rss_mapping import Mapping, default_mapping
from app.settings_models import ByparrSettings, CategoryName
from app.validation import check_field, check_http_url, has_control_chars

MediaType = Literal["movie", "tv", "console", "audio", "pc", "xxx", "books", "other"]
CategoryTarget = Literal["sonarr", "radarr", "none"]

MEDIA_DEFAULTS: dict[str, tuple[int, str]] = {
    "movie": (2000, "radarr"),
    "tv": (5000, "sonarr"),
    "console": (1000, "none"),
    "audio": (3000, "none"),
    "pc": (4000, "none"),
    "xxx": (6000, "none"),
    "books": (7000, "none"),
    "other": (8000, "none"),
}
MAX_HEADERS = 20
MAX_HEADER_VALUE_LENGTH = 2000
_HEADER_NAME_RE = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]{1,100}$")
FORBIDDEN_HEADERS = frozenset(
    {"host", "content-length", "transfer-encoding", "connection", "user-agent"}
)
"""`User-Agent` has its own field; the others are managed by the HTTP client."""

_INPUT = ConfigDict(extra="forbid", hide_input_in_errors=True)


def _url(value: str) -> str:
    try:
        return check_http_url(value, "url")
    except ValueError as error:
        if "credentials" in str(error):
            raise ValueError("url must not contain credentials: use a header") from None
        raise


def _name(value: str) -> str:
    check_field(value, "name")
    if not value.strip() or value != value.strip():
        raise ValueError("name must not be empty or padded with spaces")
    return value


def _user_agent(value: str) -> str:
    check_field(value, "user_agent")
    if not value.strip() or value != value.strip():
        raise ValueError("user_agent must not be empty or padded with spaces")
    return value


Url = Annotated[str, Field(min_length=1), AfterValidator(_url)]
FeedName = Annotated[str, Field(min_length=1, max_length=100), AfterValidator(_name)]
UserAgent = Annotated[str, Field(min_length=1, max_length=300), AfterValidator(_user_agent)]
NewznabCategory = Annotated[int, Field(strict=True, ge=1, le=999_999)]
MAX_RETENTION_DAYS = 365
DEFAULT_RETENTION_DAYS = 30
RetentionDays = Annotated[int, Field(strict=True, ge=0, le=MAX_RETENTION_DAYS)]
"""Days a feed keeps its entries (indexed items not seen, finished entries); 0 = for ever."""


def check_header(name: str, value: str | None) -> None:
    """Raise ValueError (never echoing the value) for an unusable header."""
    if not _HEADER_NAME_RE.fullmatch(name):
        raise ValueError("header names must be HTTP tokens")
    if name.lower() in FORBIDDEN_HEADERS:
        raise ValueError("this header is managed by Monkarr")
    if value is not None and (
        len(value) > MAX_HEADER_VALUE_LENGTH or has_control_chars(value) or not value.strip()
    ):
        raise ValueError("header values must be single-line, non-empty text")


class HeaderInfo(BaseModel):
    name: str
    configured: Literal[True] = True


class FeedStatus(BaseModel):
    ok: bool
    http_status: int | None = None
    item_count: int | None = None
    error_code: str | None = None
    message: str | None = None


class FeedItemStats(BaseModel):
    """How many entries of the feed the database holds, by stage of the queue."""

    total: int = 0
    indexed: int = 0
    """Read from the feed, offered to Newznab, never grabbed."""
    active: int = 0
    """Grabbed and waiting or in progress: `queued`, `searching`, `sending`."""
    sent: int = 0
    """`sent_to_client` (removed from the queue view or not)."""
    failed: int = 0
    """`error` or `cancelled` (removed from the queue view or not)."""


class Feed(BaseModel):
    """What the API returns: header values are never included."""

    id: int
    name: str
    url: str
    media_type: MediaType
    newznab_category: int
    category_target: CategoryTarget
    client_category: str | None
    user_agent: str | None
    headers: list[HeaderInfo]
    use_byparr: bool
    """Fetch through Byparr (its URL is a setting, R14.8)."""
    enabled: bool
    mapping: Mapping
    """Effective field mapping: `{field: [source, ...]}` with every field (ADR 0015)."""
    retention_days: int
    """Days its entries are kept (indexed items not seen, finished entries); 0 = for ever."""
    last_checked_at: str | None
    last_status: FeedStatus | None
    item_stats: FeedItemStats
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class FeedSpec:
    """Validated, complete configuration of a feed (what is written to the database)."""

    name: str
    url: str
    media_type: str
    newznab_category: int
    category_target: str
    client_category: str | None
    user_agent: str | None
    headers: dict[str, str] = field(repr=False)
    use_byparr: bool
    enabled: bool
    mapping: Mapping = field(default_factory=default_mapping)
    retention_days: int = DEFAULT_RETENTION_DAYS

    def source(self, byparr: ByparrSettings) -> FeedSource:
        """How to fetch the feed; `byparr` is Settings > Byparr (URL None when unset)."""
        return FeedSource(
            self.url,
            self.user_agent,
            dict(self.headers),
            self.use_byparr,
            byparr.url,
            byparr.timeout_seconds,
        )


@dataclass(frozen=True)
class StoredFeed(FeedSpec):
    id: int = 0
    last_checked_at: str | None = None
    last_status: FeedStatus | None = None
    item_stats: FeedItemStats = field(default_factory=FeedItemStats)
    created_at: str = ""
    updated_at: str = ""

    def to_public(self) -> Feed:
        return Feed(
            id=self.id,
            name=self.name,
            url=self.url,
            media_type=self.media_type,
            newznab_category=self.newznab_category,
            category_target=self.category_target,
            client_category=self.client_category,
            user_agent=self.user_agent,
            headers=[HeaderInfo(name=n) for n in sorted(self.headers, key=str.lower)],
            use_byparr=self.use_byparr,
            enabled=self.enabled,
            mapping=self.mapping,
            retention_days=self.retention_days,
            last_checked_at=self.last_checked_at,
            last_status=self.last_status,
            item_stats=self.item_stats,
            created_at=self.created_at,
            updated_at=self.updated_at,
        )


class FeedWrite(BaseModel):
    """Create/update input. Absent = keep (update) or default (create); null clears the
    nullable fields. `headers`: `{name: value|null}`, null keeps the stored value, a name that
    is absent is removed, an absent `headers` keeps all."""

    model_config = _INPUT

    name: FeedName | None = None
    url: Url | None = None
    media_type: MediaType | None = None
    newznab_category: NewznabCategory | None = None
    category_target: CategoryTarget | None = None
    client_category: CategoryName | None = None
    user_agent: UserAgent | None = None
    headers: dict[str, str | None] | None = None
    use_byparr: bool | None = None
    enabled: bool | None = None
    mapping: dict[str, list[str]] | None = None
    """Full mapping (every field); its content is checked by `resolve_spec` (ADR 0015)."""
    retention_days: RetentionDays | None = None

    @model_validator(mode="after")
    def _checks(self) -> FeedWrite:
        required = (
            "name",
            "url",
            "media_type",
            "newznab_category",
            "category_target",
            "use_byparr",
            "enabled",
            "headers",
            "mapping",
            "retention_days",
        )
        for name in required:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} must not be null")
        if self.headers is not None:
            if len(self.headers) > MAX_HEADERS:
                raise ValueError(f"at most {MAX_HEADERS} headers are allowed")
            lowered = [n.lower() for n in self.headers]
            if len(set(lowered)) != len(lowered):
                raise ValueError("header names must be unique")
            for header_name, header_value in self.headers.items():
                check_header(header_name, header_value)
        if self.client_category == "":
            raise ValueError("client_category must not be empty")
        return self


class FeedTestRequest(FeedWrite):
    """Same fields as a write, plus the stored feed whose secrets are reused."""

    feed_id: int | None = None


class FeedTestItem(BaseModel):
    release_name: str
    filename: str | None
    groups: list[str]
    password_set: bool
    pub_date: str | None
    category_label: str | None
    fields: dict[str, str | list[str] | bool | int | None]
    """Value found for each mapped field (password: only whether one was found)."""
    matched: dict[str, str | None]
    """Mapping source that produced each value (None when none did); never a value."""
    missing: list[str]
    """Required fields with no value for this item."""


class FeedTestResult(BaseModel):
    ok: bool
    http_status: int | None
    error_code: str | None
    message: str | None
    byparr_used: bool
    item_count: int
    items: list[FeedTestItem]
    available_sources: list[str] = Field(default_factory=list)
    """Candidate sources seen in the first items of the feed."""
