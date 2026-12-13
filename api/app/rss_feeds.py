"""Feeds service: CRUD, validation of the merged configuration, connection test.

Header values are secrets: stored encrypted as one token (`headers_enc`, the JSON object of
all headers), write-only through the API (the public `Feed` only lists names).
"""

import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime

from fastapi.exceptions import RequestValidationError

from app.db import Database
from app.rss_fetch import Fetch
from app.rss_load import load_feed
from app.rss_mapping import FIELDS, REQUIRED_FIELDS, Mapping, mapping_errors, read_mapping
from app.rss_models import (
    MEDIA_DEFAULTS,
    FeedSpec,
    FeedStatus,
    FeedTestItem,
    FeedTestRequest,
    FeedTestResult,
    FeedWrite,
    StoredFeed,
)
from app.rss_parser import ParsedItem
from app.secret_box import SecretBox
from app.timefmt import to_iso

TEST_ITEM_COUNT = 5
_SELECT = "SELECT * FROM rss_feeds"


class FeedNotFoundError(Exception):
    """No feed with this id."""


class FeedBusyError(Exception):
    """An item of the feed is being searched or sent."""


def _invalid(field: str, message: str) -> RequestValidationError:
    return RequestValidationError([{"type": "value_error", "loc": ("body", field), "msg": message}])


def resolve_spec(base: StoredFeed | None, write: FeedWrite, *, for_test: bool = False) -> FeedSpec:
    """Merge a write onto the stored feed (update) or onto the defaults (create), then check.

    Raises `RequestValidationError` (422) for what only the merged result can show.
    """
    given = write.model_fields_set

    def pick(name: str, default: object) -> object:
        if name in given:
            return getattr(write, name)
        return getattr(base, name) if base is not None else default

    media_type = str(pick("media_type", "other"))
    default_category, default_target = MEDIA_DEFAULTS[media_type]
    fresh = base is None  # media defaults only apply on creation
    category = pick("newznab_category", default_category if fresh else None)
    target = pick("category_target", default_target if fresh else None)
    name = pick("name", "Feed test" if for_test else None)
    url = pick("url", None)
    if name is None:
        raise _invalid("name", "name is required")
    if url is None:
        raise _invalid("url", "url is required")
    headers: dict[str, str] = {}
    if "headers" in given and write.headers is not None:
        stored = base.headers if base is not None else {}
        stored_ci = {k.lower(): v for k, v in stored.items()}
        for header_name, header_value in write.headers.items():
            if header_value is None:
                if header_name.lower() not in stored_ci:
                    raise _invalid(
                        "headers", "a header without a value has no stored value to keep"
                    )
                header_value = stored_ci[header_name.lower()]
            headers[header_name] = header_value
    elif base is not None:
        headers = dict(base.headers)
    use_byparr = bool(pick("use_byparr", False))
    byparr_url = pick("byparr_url", None)
    if use_byparr and not byparr_url:
        raise _invalid("byparr_url", "byparr_url is required when use_byparr is on")
    return FeedSpec(
        name=str(name),
        url=str(url),
        media_type=media_type,
        newznab_category=int(category) if category is not None else default_category,  # type: ignore[call-overload]
        category_target=str(target) if target is not None else default_target,
        nzbget_category=pick("nzbget_category", None),  # type: ignore[arg-type]
        user_agent=pick("user_agent", None),  # type: ignore[arg-type]
        headers=headers,
        use_byparr=use_byparr,
        byparr_url=byparr_url,  # type: ignore[arg-type]
        enabled=bool(pick("enabled", True)),
        mapping=_resolve_mapping(base, write),
    )


def _resolve_mapping(base: StoredFeed | None, write: FeedWrite) -> Mapping:
    """The given mapping (checked: every field, valid sources), else the stored one/defaults."""
    if "mapping" in write.model_fields_set and write.mapping is not None:
        if errors := mapping_errors(write.mapping):
            raise RequestValidationError(errors)
        return {name: list(write.mapping[name]) for name in FIELDS}
    return {k: list(v) for k, v in base.mapping.items()} if base is not None else read_mapping(None)


def _stored_mapping(mapping: Mapping) -> str | None:
    """JSON of a mapping; NULL for the default one."""
    return None if mapping == read_mapping(None) else json.dumps(mapping)


class FeedService:
    def __init__(
        self, db: Database, box: SecretBox, fetch: Fetch, now: Callable[[], datetime]
    ) -> None:
        self._db = db
        self._box = box
        self._fetch = fetch
        self._now = now

    # --- row mapping ----------------------------------------------------------------------

    def _from_row(self, row: sqlite3.Row) -> StoredFeed:
        headers = json.loads(self._box.open(row["headers_enc"])) if row["headers_enc"] else {}
        status = FeedStatus.model_validate_json(row["last_status"]) if row["last_status"] else None
        return StoredFeed(
            name=row["name"],
            url=row["url"],
            media_type=row["media_type"],
            newznab_category=row["newznab_category"],
            category_target=row["category_target"],
            nzbget_category=row["nzbget_category"],
            user_agent=row["user_agent"],
            headers=headers,
            use_byparr=bool(row["use_byparr"]),
            byparr_url=row["byparr_url"],
            enabled=bool(row["enabled"]),
            mapping=self._read_mapping(row["mapping"]),
            id=row["id"],
            last_checked_at=row["last_checked_at"],
            last_status=status,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _read_mapping(raw: str | None) -> Mapping:
        try:
            return read_mapping(json.loads(raw) if raw else None)
        except ValueError:
            return read_mapping(None)

    def _values(self, spec: FeedSpec) -> tuple[object, ...]:
        headers_enc = self._box.seal(json.dumps(spec.headers)) if spec.headers else None
        return (
            spec.name, spec.url, spec.media_type, spec.newznab_category, spec.category_target,
            spec.nzbget_category, spec.user_agent, headers_enc, int(spec.use_byparr),
            spec.byparr_url, int(spec.enabled), _stored_mapping(spec.mapping),
        )  # fmt: skip

    # --- operations -----------------------------------------------------------------------

    async def list_feeds(self) -> list[StoredFeed]:
        def work(conn: sqlite3.Connection) -> list[StoredFeed]:
            return [self._from_row(r) for r in conn.execute(f"{_SELECT} ORDER BY id")]

        return await self._db.run(work)

    async def get(self, feed_id: int) -> StoredFeed:
        def work(conn: sqlite3.Connection) -> StoredFeed:
            row = conn.execute(f"{_SELECT} WHERE id = ?", (feed_id,)).fetchone()
            if row is None:
                raise FeedNotFoundError
            return self._from_row(row)

        return await self._db.run(work)

    async def create(self, write: FeedWrite) -> StoredFeed:
        spec = resolve_spec(None, write)
        now = to_iso(self._now())

        def work(conn: sqlite3.Connection) -> StoredFeed:
            cursor = conn.execute(
                "INSERT INTO rss_feeds (name, url, media_type, newznab_category, category_target,"
                " nzbget_category, user_agent, headers_enc, use_byparr, byparr_url, enabled,"
                " mapping, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*self._values(spec), now, now),
            )
            row = conn.execute(f"{_SELECT} WHERE id = ?", (cursor.lastrowid,)).fetchone()
            return self._from_row(row)

        return await self._db.run(work)

    async def update(self, feed_id: int, write: FeedWrite) -> StoredFeed:
        now = to_iso(self._now())

        def work(conn: sqlite3.Connection) -> StoredFeed:
            row = conn.execute(f"{_SELECT} WHERE id = ?", (feed_id,)).fetchone()
            if row is None:
                raise FeedNotFoundError
            stored = self._from_row(row)
            spec = resolve_spec(stored, write)
            conn.execute(
                "UPDATE rss_feeds SET name = ?, url = ?, media_type = ?, newznab_category = ?,"
                " category_target = ?, nzbget_category = ?, user_agent = ?, headers_enc = ?,"
                " use_byparr = ?, byparr_url = ?, enabled = ?, mapping = ?, updated_at = ?"
                " WHERE id = ?",
                (*self._values(spec), now, feed_id),
            )
            if spec.mapping != stored.mapping:  # the next refresh must re-read the feed
                conn.execute("UPDATE rss_feeds SET last_checked_at = NULL WHERE id = ?", (feed_id,))
            return self._from_row(conn.execute(f"{_SELECT} WHERE id = ?", (feed_id,)).fetchone())

        return await self._db.run(work)

    async def delete(self, feed_id: int) -> None:
        """Delete a feed and (cascade) its items; refused while one of them is in progress."""

        def work(conn: sqlite3.Connection) -> None:
            if conn.execute("SELECT 1 FROM rss_feeds WHERE id = ?", (feed_id,)).fetchone() is None:
                raise FeedNotFoundError
            busy = conn.execute(
                "SELECT 1 FROM rss_items WHERE feed_id = ? AND status IN ('searching', 'sending')"
                " LIMIT 1",
                (feed_id,),
            ).fetchone()
            if busy is not None:
                raise FeedBusyError
            conn.execute("DELETE FROM rss_feeds WHERE id = ?", (feed_id,))

        await self._db.run(work)

    async def invalidate_checks(self) -> None:
        """Forget when every feed was checked: the next refresh fetches them all again."""

        def work(conn: sqlite3.Connection) -> None:
            conn.execute("UPDATE rss_feeds SET last_checked_at = NULL")

        await self._db.run(work)

    async def record_status(self, feed_id: int, status: FeedStatus, checked_at: datetime) -> None:
        """Store the outcome of a refresh; a feed deleted meanwhile is ignored."""

        def work(conn: sqlite3.Connection) -> None:
            conn.execute(
                "UPDATE rss_feeds SET last_checked_at = ?, last_status = ? WHERE id = ?",
                (to_iso(checked_at), status.model_dump_json(), feed_id),
            )

        await self._db.run(work)

    async def test(self, request: FeedTestRequest) -> FeedTestResult:
        """Fetch and parse without saving anything (stored secrets reused with `feed_id`)."""
        base = None
        if request.feed_id is not None:
            try:
                base = await self.get(request.feed_id)
            except FeedNotFoundError:
                raise _invalid("feed_id", "unknown feed") from None
        spec = resolve_spec(base, request, for_test=True)
        load = await load_feed(self._fetch, spec.source(), spec.mapping)
        items = load.parsed.items if load.parsed else []
        return FeedTestResult(
            ok=load.ok,
            http_status=load.http_status,
            error_code=load.error_code,
            message=load.message,
            byparr_used=load.byparr_used,
            item_count=len(items),
            items=[_test_item(i) for i in items[:TEST_ITEM_COUNT]],
            available_sources=load.parsed.available_sources if load.parsed else [],
        )


def _test_item(item: ParsedItem) -> FeedTestItem:
    """What the test shows for one item: the value of each field (the password only as a bool)."""
    fields: dict[str, str | list[str] | bool | None] = {
        "subject": item.filename,
        "release": item.release_name,
        "groups": list(item.groups),
        "password": item.password is not None,
        "pub_date": item.pub_date,
        "title": item.title,
        "guid": item.guid,
        "link": item.link,
        "category": item.category_label,
        "language": item.language,
        "subtitles": item.subtitles,
    }
    missing = [
        name for name in FIELDS if name in REQUIRED_FIELDS and fields[name] in (None, [], False)
    ]
    return FeedTestItem(
        release_name=item.release_name,
        filename=item.filename,
        groups=list(item.groups),
        password_set=item.password is not None,
        pub_date=item.pub_date,
        category_label=item.category_label,
        fields=fields,
        matched={name: item.matched.get(name) for name in FIELDS},
        missing=missing,
    )


def utc_now() -> datetime:
    return datetime.now(UTC)
