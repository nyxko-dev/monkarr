"""Settings routes (secrets are write-only) and the connection tests."""

from fastapi import APIRouter
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

from app.api_models import ClientTestResult, ConnectionTestResult
from app.config_store import ConfigStoreError
from app.deps import ServicesDep, SessionDep, load_settings
from app.download_clients import clean_version
from app.errors import ApiError
from app.services import Services
from app.settings_models import AppSettings, ClientKind, PublicSettings, SettingsUpdate, to_public

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=PublicSettings)
async def read_settings(services: ServicesDep, _: SessionDep) -> PublicSettings:
    return to_public(load_settings(services))


@router.put("", response_model=PublicSettings)
async def update_settings(
    update: SettingsUpdate, services: ServicesDep, _: SessionDep
) -> PublicSettings:
    """Partial update: omitted fields stay; a secret is replaced only if provided."""
    try:
        before = services.store.load().exclusions if update.exclusions is not None else None
        updated = services.store.update(update)
        if update.exclusions is not None and updated.exclusions != before:
            await services.feeds.invalidate_checks()  # the items are read again (ADR 0016)
        return to_public(updated)
    except ValidationError as error:  # the merged result is invalid
        errors = [
            {**item, "loc": ("body", *item["loc"])}
            for item in error.errors(include_input=False, include_url=False)
        ]
        raise RequestValidationError(errors) from None
    except ConfigStoreError as error:
        raise ApiError(503, "settings_unavailable", str(error)) from None


@router.post("/usenet/test", response_model=ConnectionTestResult)
async def test_usenet(services: ServicesDep, _: SessionDep) -> ConnectionTestResult:
    """Test the SAVED Usenet settings (TLS + NNTP authentication)."""
    return await services.nntp_checker(load_settings(services).usenet)


@router.post("/nzbget/test", response_model=ClientTestResult)
async def test_nzbget(services: ServicesDep, _: SessionDep) -> ClientTestResult:
    """Test the SAVED NZBGet settings (JSON-RPC `version`); the version read picks the profile."""
    settings = load_settings(services)
    return _with_profile(
        services, "nzbget", settings, await services.nzbget_checker(settings.nzbget)
    )


@router.post("/sabnzbd/test", response_model=ClientTestResult)
async def test_sabnzbd(services: ServicesDep, _: SessionDep) -> ClientTestResult:
    """Test the SAVED SABnzbd settings (`version`, then `get_cats` with the API key)."""
    settings = load_settings(services)
    result = await services.sabnzbd_checker(settings.sabnzbd)
    return _with_profile(services, "sabnzbd", settings, result)


def _with_profile(
    services: Services, kind: ClientKind, settings: AppSettings, result: ClientTestResult
) -> ClientTestResult:
    """Remember the version the test read (ADR 0023) and add the API profile it resolves to.

    A failed test forgets the version: the next send reads it again."""
    services.clients.versions.remember(kind, settings, clean_version(result.version))
    resolution = services.clients.resolution(kind, settings)
    return result.model_copy(
        update={"api_profile": resolution.profile.id, "version_status": resolution.status}
    )


@router.post("/byparr/test", response_model=ClientTestResult)
async def test_byparr(services: ServicesDep, _: SessionDep) -> ClientTestResult:
    """Test the SAVED Byparr URL (its `/health` route; nothing is solved)."""
    return await services.byparr_checker(load_settings(services).byparr)


class ApiKeyResponse(BaseModel):
    api_key: str


@router.post("/indexer/api-key", response_model=ApiKeyResponse)
async def rotate_api_key(services: ServicesDep, _: SessionDep) -> ApiKeyResponse:
    """Generate a new indexer API key; it is returned this once and the old one stops working."""
    try:
        return ApiKeyResponse(api_key=services.api_keys.rotate())
    except ConfigStoreError as error:
        raise ApiError(503, "settings_unavailable", str(error)) from None
