"""POST /api/nzb/inspect: an NZB file provided by the user -> prefilled fields (ADR 0018).

Nothing is stored: the file is decoded, validated and read in memory, then dropped. Neither
its name, its content nor its password is logged (no logger on purpose).
"""

import asyncio

from fastapi import APIRouter

from app.deps import ServicesDep, SessionDep, load_settings
from app.errors import ApiError
from app.nzb_models import NzbDuplicate, NzbInspection, NzbInspectRequest, NzbSummaryOut
from app.nzb_upload import NzbPrefill, NzbUploadError, clean_filename, decode_nzb, inspect_nzb
from app.settings_models import AppSettings

router = APIRouter(prefix="/api/nzb", tags=["nzb"])

_STATUS = {"nzb_too_large": 413}


def nzb_error(error: NzbUploadError) -> ApiError:
    """422 for a document that is not a usable NZB, 413 for a too large one."""
    return ApiError(_STATUS.get(error.code, 422), error.code, error.message)


async def prefill(encoded: str, filename: str | None, settings: AppSettings) -> NzbPrefill:
    """Decode and inspect an NZB off the event loop; NzbUploadError -> ApiError."""
    try:
        content = decode_nzb(encoded)
        return await asyncio.to_thread(inspect_nzb, content, filename, settings)
    except NzbUploadError as error:
        raise nzb_error(error) from None


@router.post("/inspect", response_model=NzbInspection)
async def inspect(body: NzbInspectRequest, services: ServicesDep, _: SessionDep) -> NzbInspection:
    settings = load_settings(services)
    found = await prefill(body.nzb, body.filename, settings)
    duplicate = await services.items.find_nzb(found.sha256)
    summary = found.summary
    return NzbInspection(
        filename=clean_filename(body.filename),
        release=found.release,
        reference_password=found.password,
        category_label=found.category_label,
        category_target=found.category_target,
        target_source=found.target_source,
        nzbget_category=found.nzbget_category,
        summary=NzbSummaryOut(
            file_count=summary.file_count,
            total_bytes=summary.total_bytes,
            segment_count=summary.segment_count,
            groups=list(summary.groups),
            posters=list(summary.posters),
            posted_at=summary.posted_at,
            has_par2=summary.has_par2,
        ),
        warnings=[*found.warnings, *(["nzb_duplicate"] if duplicate else [])],
        duplicate=(
            NzbDuplicate(
                item_id=duplicate.item_id,
                status=duplicate.status,
                triggered_at=duplicate.triggered_at,
                visible=duplicate.visible,
            )
            if duplicate
            else None
        ),
    )
