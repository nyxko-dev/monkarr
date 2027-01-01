"""Serving the Next.js static export, safely.

Resolution of a URL path: exact file, then `<path>.html`, then `<path>/index.html`,
else `404.html` (status 404). A request can never leave the static directory:
`..` segments, backslashes, NUL bytes and dotfiles are refused outright, and the
resolved real path (symlinks followed) must stay inside the resolved root.
"""

import contextlib
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from app.errors import error_payload

router = APIRouter()

IMMUTABLE_PREFIX = "_next/static/"
HTML_CACHE_CONTROL = "no-cache"
ASSET_CACHE_CONTROL = "public, max-age=31536000, immutable"


def _segments(url_path: str) -> list[str] | None:
    """Clean path segments, or None if the path is suspicious."""
    if "\x00" in url_path or "\\" in url_path:
        return None
    segments = [part for part in url_path.split("/") if part not in ("", ".")]
    if any(part == ".." or part.startswith(".") for part in segments):
        return None
    return segments


def _inside(root: Path, candidate: Path) -> Path | None:
    try:
        real = candidate.resolve(strict=True)
    except OSError, RuntimeError, ValueError:
        return None
    return real if real.is_file() and real.is_relative_to(root) else None


def resolve_static(root: Path, url_path: str) -> Path | None:
    """Map a URL path to a file under `root`, or None (not found / refused)."""
    segments = _segments(url_path)
    if segments is None:
        return None
    try:
        real_root = root.resolve(strict=True)
    except OSError:
        return None
    if not real_root.is_dir():
        return None
    relative = Path(*segments) if segments else Path()
    candidates = (
        [real_root / "index.html"]
        if not segments
        else [
            real_root / relative,
            real_root / f"{relative}.html",
            real_root / relative / "index.html",
        ]
    )
    for candidate in candidates:
        found = _inside(real_root, candidate)
        if found is not None:
            return found
    return None


def _file_response(path: Path, root: Path, status_code: int = 200) -> FileResponse:
    response = FileResponse(path, status_code=status_code)
    is_asset = False
    with contextlib.suppress(ValueError, OSError):
        is_asset = path.relative_to(root.resolve()).as_posix().startswith(IMMUTABLE_PREFIX)
    response.headers["Cache-Control"] = ASSET_CACHE_CONTROL if is_asset else HTML_CACHE_CONTROL
    return response


@router.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
async def serve_static(path: str, request: Request) -> Response:
    """Catch-all registered after the API routes: `/api/*` never reaches the UI fallback."""
    if path == "api" or path.startswith("api/"):
        return JSONResponse(error_payload("not_found", "Not Found"), status_code=404)
    root: Path = request.app.state.services.config.static_dir
    found = resolve_static(root, path)
    if found is not None:
        return _file_response(found, root)
    not_found_page = resolve_static(root, "404.html")
    if not_found_page is not None:
        return _file_response(not_found_page, root, status_code=404)
    return JSONResponse(error_payload("not_found", "Not Found"), status_code=404)
