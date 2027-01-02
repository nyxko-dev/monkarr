"""Everything needed to launch one run, derived from a validated request."""

from dataclasses import dataclass
from datetime import datetime

from pydantic import SecretStr

from app.categories import CategoryTarget, match_rule, resolve_client_category
from app.schemas import RunRequest
from app.search_window import SearchWindow, compute_search_window, parse_post_day
from app.settings_models import AppSettings


@dataclass(frozen=True, repr=False)
class RunSpec:
    """Immutable inputs of a run. Holds secrets: never log or serialize it."""

    subject: str
    title: str
    groups: tuple[str, ...]
    reference_password: SecretStr | None
    window: SearchWindow
    client_category: str | None
    settings: AppSettings
    category_target: CategoryTarget = "none"
    category_label: str | None = None
    """Forum category label, kept so the category can be recomputed when the target changes."""
    poster: str | None = None
    """Author of the post, when the request names one: only a tie-breaker between candidate
    posts (R1.7, R24.9)."""

    def __repr__(self) -> str:
        return "RunSpec(...)"


def resolve_category(
    settings: AppSettings, target: CategoryTarget, category_label: str | None
) -> str | None:
    """NZBGet category for a destination, from the forum label and the saved settings.

    A rule may name its own NZBGet category; it only applies if the chosen target
    is the one that rule selects (resolve_client_category checks it).
    """
    rule = match_rule(category_label, settings.categories.rules) if category_label else None
    return resolve_client_category(
        target,
        settings.categories.sonarr_category,
        settings.categories.radarr_category,
        rule,
    )


def prepare_run(request: RunRequest, settings: AppSettings, now: datetime) -> RunSpec:
    """Compute the search window and NZBGet category for a request.

    The NZBGet category is the matching forum rule's own category when it has
    one and targets the chosen destination, else the configured Sonarr/Radarr name.

    The window is computed at launch time (`now`) from the mandatory post day, the optional
    post timestamp and the margins saved in the settings (R4.9).
    Raises ValueError for a post day or timestamp in the future.
    """
    day = parse_post_day(request.post_date)
    if day is None:  # unreachable: RunRequest already validated the format
        raise ValueError("post date must be a valid DD.MM.YYYY date")
    window = compute_search_window(day, now, request.post_timestamp, settings.search_window)
    return RunSpec(
        subject=request.subject,
        title=request.title or request.subject,
        groups=tuple(request.groups),
        reference_password=request.reference_password,
        window=window,
        client_category=resolve_category(settings, request.category_target, request.category_label),
        settings=settings,
        category_target=request.category_target,
        category_label=request.category_label,
        poster=request.poster,
    )
