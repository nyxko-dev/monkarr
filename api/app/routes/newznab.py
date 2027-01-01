"""Newznab API for Prowlarr and the trigger link for Sonarr/Radarr (ADR 0012, R15).

Public routes outside `/api`: no session, no CSRF, no origin check; every request needs the
indexer API key (`apikey`), compared in constant time against its stored hash. Responses are
never cached. Newznab errors are `<error code description/>` with HTTP 200 (as Newznab does);
the trigger link answers HTTP errors since Sonarr/Radarr only look at the status code there.
A key is never echoed, logged or stored (the access log holds the route template only).
"""

import logging
from collections.abc import Sequence

from fastapi import APIRouter, Request, Response

from app.deps import ServicesDep
from app.newznab_categories import STANDARD_NAMES, custom_categories, expand_categories
from app.newznab_placeholder import content_disposition, placeholder_nzb
from app.newznab_query import NewznabParamError, make_filter, parse_params
from app.newznab_xml import caps_xml, error_xml, results_xml
from app.rss_items import RssItem
from app.rss_models import StoredFeed
from app.services import Services

router = APIRouter(prefix="/newznab", tags=["newznab"])
_audit = logging.getLogger("monkarr.audit")
log = logging.getLogger("monkarr.rss")

SCAN_LIMIT = 10_000
"""Items read for one search before `q`/`season`/`ep` filtering (newest first)."""
NO_STORE = {"Cache-Control": "no-store"}
XML_TYPE = "application/xml; charset=utf-8"
SEARCH_FUNCTIONS = {
    "search": False,
    "tvsearch": True,
    "tv-search": True,
    "movie": False,
    "movie-search": False,
}
"""Function name -> is a tv search (`season` and `ep` apply)."""

INCORRECT_CREDENTIALS = (100, "Incorrect user credentials")
MISSING_PARAMETER = (200, "Missing parameter")
INCORRECT_PARAMETER = (201, "Incorrect parameter")
NO_SUCH_FUNCTION = (202, "No such function")
NO_SUCH_ITEM = (300, "No such item")


def _xml(body: bytes, status: int = 200) -> Response:
    return Response(body, status_code=status, media_type=XML_TYPE, headers=NO_STORE)


def _error(error: tuple[int, str], status: int = 200) -> Response:
    return _xml(error_xml(*error), status)


def base_url(services: Services, request: Request) -> str:
    """`public_url` from the settings, else the address the request came through."""
    public = services.store.load().indexer.public_url
    return (public or str(request.base_url)).rstrip("/")


def _feeds_for(feeds: Sequence[StoredFeed], categories: set[int] | None) -> list[StoredFeed]:
    return [
        f for f in feeds if f.enabled and (categories is None or f.newznab_category in categories)
    ]


@router.get("/api", include_in_schema=False)
async def newznab_api(request: Request, services: ServicesDep) -> Response:
    query = request.query_params
    api_key = query.get("apikey")
    if not services.api_keys.verify_api_key(api_key):
        return _error(INCORRECT_CREDENTIALS)
    function = query.get("t", "").strip().lower()
    if not function:
        return _error(MISSING_PARAMETER)
    feeds = await services.feeds.list_feeds()
    if function == "caps":
        enabled = [(f.newznab_category, f.name) for f in feeds if f.enabled]
        return _xml(caps_xml(custom_categories(enabled)))
    if function not in SEARCH_FUNCTIONS:
        return _error(NO_SUCH_FUNCTION)
    try:
        params = parse_params(query)
    except NewznabParamError:
        return _error(INCORRECT_PARAMETER)
    assert api_key is not None  # noqa: S101 - verified above
    expanded = expand_categories(params.categories) if params.categories else None
    settings = services.store.load()
    try:
        await services.refresher.refresh_feeds(
            _feeds_for(feeds, expanded), float(settings.indexer.rss_cache_seconds)
        )
    except Exception as error:  # the cached items are still served
        log.warning("refresh before a search failed: %s", type(error).__name__)
    found = await services.items.search(
        categories=sorted(expanded) if expanded is not None else None, limit=SCAN_LIMIT
    )
    accepts = make_filter(params, tv=SEARCH_FUNCTIONS[function]).accepts
    matching = [entry for entry in found if accepts(entry[0])]
    page = matching[params.offset : params.offset + params.limit]
    names = {
        **STANDARD_NAMES,
        **custom_categories([(f.newznab_category, f.name) for f in feeds if f.enabled]),
    }
    return _xml(
        results_xml(
            page,
            names=names,
            offset=params.offset,
            total=len(matching),
            base_url=base_url(services, request),
            api_key=api_key,
        )
    )


def _item_id(raw: str) -> int | None:
    return int(raw) if raw.isascii() and raw.isdigit() and len(raw) <= 9 else None


@router.get("/trigger/{item_id}", include_in_schema=False)
async def trigger(item_id: str, request: Request, services: ServicesDep) -> Response:
    """Queue the item and answer the placeholder NZB at once (no network work here).

    401 for a bad key, 404 for an unknown item and for an item without file name or group (it
    is marked `item_incomplete` in the queue: Sonarr/Radarr then report the failed download
    instead of waiting for a file that will never come).
    """
    if not services.api_keys.verify_api_key(request.query_params.get("apikey")):
        return _error(INCORRECT_CREDENTIALS, 401)
    identifier = _item_id(item_id)
    if identifier is None:
        return _error(NO_SUCH_ITEM, 404)
    result = await services.queue.trigger(identifier, services.now())
    item: RssItem | None = result.item
    if item is None:
        return _error(NO_SUCH_ITEM, 404)
    if result.incomplete:
        _audit.warning("item %d cannot be queued: incomplete", item.id)
        return _error((NO_SUCH_ITEM[0], "Item is incomplete: no file name or no group"), 404)
    if result.queued:
        _audit.info("item %d queued by a trigger", item.id)
        services.worker.wake()
    headers = {
        **NO_STORE,
        "Content-Disposition": content_disposition(item.release_name, item.id),
    }
    return Response(
        placeholder_nzb(item, services.now()), media_type="application/x-nzb", headers=headers
    )
