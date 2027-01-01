"""Send a found NZB to NZBGet: the one code path of the queue worker (ADR 0013).

The NZB and the reference password only live in the `AppendRequest`; the outcome is the
`PushResult` (the NZBGet id or a fixed diagnostic code).
"""

from collections.abc import Awaitable, Callable

from pydantic import SecretStr

from app.nzbget_push import AppendRequest, PushResult
from app.settings_models import NzbgetSettings

NzbgetPusher = Callable[[NzbgetSettings, AppendRequest], Awaitable[PushResult]]


async def send_nzb(
    pusher: NzbgetPusher,
    settings: NzbgetSettings,
    *,
    title: str,
    nzb: bytes,
    category: str | None,
    password: SecretStr | None,
    force_duplicate: bool = False,
) -> PushResult:
    """Append the NZB to NZBGet, once (file name `title.nzb`, `*unpack:password` if any;
    NZBGet's duplicate check disabled when `force_duplicate`, ADR 0019).

    It succeeded if and only if `result.nzbget_id` is set (NZBGet answered an id above 0).
    """
    append = AppendRequest(
        title=title,
        nzb=nzb,
        category=category,
        password=password,
        force_duplicate=force_duplicate,
    )
    try:
        return await pusher(settings, append)
    finally:
        del append


def nzbget_configured(settings: NzbgetSettings) -> bool:
    """NZBGet counts as configured once its user name is saved.

    The host and port have defaults (`nzbget:6789`), so they cannot tell; NZBGet ships with
    authentication on, so a saved user name shows the settings were filled in (ADR 0013).
    """
    return bool(settings.username)
