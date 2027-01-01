"""RSS feeds routes (session + CSRF): CRUD and the connection test. Header values are write-only."""

from fastapi import APIRouter, Response

from app.deps import ServicesDep, SessionDep
from app.errors import ApiError
from app.rss_feeds import FeedBusyError, FeedNotFoundError
from app.rss_models import Feed, FeedTestRequest, FeedTestResult, FeedWrite

router = APIRouter(prefix="/api/rss/feeds", tags=["rss"])

_NOT_FOUND = ApiError(404, "feed_not_found", "Feed not found")


@router.get("", response_model=list[Feed])
async def list_feeds(services: ServicesDep, _: SessionDep) -> list[Feed]:
    return [feed.to_public() for feed in await services.feeds.list_feeds()]


@router.post("", response_model=Feed, status_code=201)
async def create_feed(write: FeedWrite, services: ServicesDep, _: SessionDep) -> Feed:
    return (await services.feeds.create(write)).to_public()


@router.post("/test", response_model=FeedTestResult)
async def test_feed(
    request: FeedTestRequest, services: ServicesDep, _: SessionDep
) -> FeedTestResult:
    """Fetch and parse the feed as configured in the request; nothing is saved."""
    return await services.feeds.test(request)


@router.put("/{feed_id}", response_model=Feed)
async def update_feed(feed_id: int, write: FeedWrite, services: ServicesDep, _: SessionDep) -> Feed:
    try:
        return (await services.feeds.update(feed_id, write)).to_public()
    except FeedNotFoundError:
        raise _NOT_FOUND from None


@router.delete("/{feed_id}", status_code=204)
async def delete_feed(feed_id: int, services: ServicesDep, _: SessionDep) -> Response:
    try:
        await services.feeds.delete(feed_id)
    except FeedNotFoundError:
        raise _NOT_FOUND from None
    except FeedBusyError:
        raise ApiError(
            409, "feed_busy", "An item of this feed is being searched or sent: wait or cancel it"
        ) from None
    services.refresher.forget(feed_id)
    return Response(status_code=204)
