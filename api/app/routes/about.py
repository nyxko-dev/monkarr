"""About route: application version and author, nzb-monkey-go version (authenticated)."""

from fastapi import APIRouter

from app.api_models import AboutInfo
from app.deps import ServicesDep, SessionDep

router = APIRouter(prefix="/api/about", tags=["about"])


@router.get("", response_model=AboutInfo)
async def read_about(services: ServicesDep, _: SessionDep) -> AboutInfo:
    config = services.config
    return AboutInfo(
        version=config.app_version,
        author=config.app_author,
        nzb_monkey_go_version=config.nzbmonkey_version,
    )
