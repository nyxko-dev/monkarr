"""Fetch then parse a feed: the one step shared by the test route and the refresh."""

import asyncio
from dataclasses import dataclass

from app.parse_settings import ExclusionSettings
from app.rss_fetch import FeedSource, Fetch, message_for
from app.rss_mapping import Mapping
from app.rss_parser import FeedParseError, ParsedFeed, parse_feed


@dataclass(frozen=True)
class FeedLoad:
    ok: bool
    parsed: ParsedFeed | None = None
    http_status: int | None = None
    error_code: str | None = None
    message: str | None = None
    byparr_used: bool = False


async def load_feed(
    fetch: Fetch,
    source: FeedSource,
    mapping: Mapping | None = None,
    exclusions: ExclusionSettings | None = None,
) -> FeedLoad:
    """Never raises for a network or document problem: the outcome carries a code."""
    result = await fetch(source)
    if not result.ok or result.body is None:
        return FeedLoad(
            False,
            http_status=result.http_status,
            error_code=result.error_code,
            message=result.message,
            byparr_used=result.byparr_used,
        )
    body = result.body
    try:
        parsed = await asyncio.to_thread(lambda: parse_feed(body, mapping, exclusions=exclusions))
    except FeedParseError as error:
        return FeedLoad(
            False,
            http_status=result.http_status,
            error_code=error.code,
            message=message_for(error.code),
            byparr_used=result.byparr_used,
        )
    return FeedLoad(True, parsed, result.http_status, byparr_used=result.byparr_used)
