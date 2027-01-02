"""Synthetic groups for the native search tests: interleaved posts, forged dates, holes.

Everything is fictional. Article `n` is dated `BASE_TIME + n * SECONDS_PER_ARTICLE` (plus a
jitter), filler articles fill every number the posts do not use, and the segments of a post
are shuffled over a span of article numbers (out of order, interleaved with the filler).
"""

import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from pydantic import SecretStr

from app.run_spec import RunSpec
from app.search_window import SearchWindow
from app.settings_models import AppSettings, SearchWindowSettings, UsenetSettings
from app.usenet.sampler import Tuning
from tests.usenet.fake_news import FakeArticle, FakeGroup

BASE_TIME = int(datetime(2026, 12, 25, 0, 0, tzinfo=UTC).timestamp())
SECONDS_PER_ARTICLE = 1
USER = "user-fictif"
PASSWORD = "secret-fictif"
SMALL = Tuning(
    probe_size=50,
    initial_stride=2000,
    sweep_stride=200,
    chunk_size=400,
    request_size=100,
    max_request_size=100,
    bound_resolution=100,
    gallop_start=500,
)
"""Sizes small enough for groups of a few tens of thousands of articles."""


@dataclass
class PostSpec:
    """One fictional post. `start` and `spread` place its segments among the article numbers."""

    tag: str
    start: int
    files: int = 3
    segments: int = 5
    spread: int = 300
    poster: str = "poster-a@example.invalid"
    header: str | None = None
    """Text before the file counter; default `<tag>`. None-like empty string: no header."""
    missing: set[tuple[int, int]] = field(default_factory=set)
    """(file, segment) pairs that were never posted (1-based)."""
    yenc: bool = True
    seed: int = 1

    def subject(self, file: int, segment: int) -> str:
        header = self.tag if self.header is None else self.header
        name = f"{self.tag}.part{file:02d}.rar"
        keyword = "yEnc " if self.yenc else ""
        prefix = f"{header} " if header else ""
        return (
            f'{prefix}[{file:02d}/{self.files:02d}] - "{name}" {keyword}({segment}/{self.segments})'
        )

    def message_id(self, file: int, segment: int) -> str:
        return f"{self.tag}-{file}-{segment}@fake.invalid"


def article_date(number: int) -> int:
    return BASE_TIME + number * SECONDS_PER_ARTICLE


def build_group(
    name: str,
    size: int,
    posts: list[PostSpec],
    *,
    forged: float = 0.0,
    seed: int = 7,
    first_number: int = 1,
) -> FakeGroup:
    """A group of `size` articles numbered from `first_number`, with the posts inside."""
    rng = random.Random(seed)  # noqa: S311 - deterministic test data
    taken: dict[int, tuple[PostSpec, int, int]] = {}
    for post in posts:
        pending = [
            (f, s)
            for f in range(1, post.files + 1)
            for s in range(1, post.segments + 1)
            if (f, s) not in post.missing
        ]
        local = random.Random(post.seed)  # noqa: S311
        local.shuffle(pending)
        room = max(post.spread, len(pending))
        slots = sorted(local.sample(range(post.start, post.start + room), len(pending)))
        for slot, (f, s) in zip(slots, pending, strict=True):
            while slot in taken:
                slot += 1
            taken[slot] = (post, f, s)
    articles: list[FakeArticle] = []
    for number in range(first_number, first_number + size):
        date = article_date(number) + rng.randint(-2, 2)
        if forged and rng.random() < forged:
            date = rng.choice([BASE_TIME - 10**8, BASE_TIME + 10**8])  # years away
        if number in taken:
            post, f, s = taken[number]
            articles.append(
                FakeArticle(number, post.subject(f, s), post.poster, date, post.message_id(f, s))
            )
        else:
            subject = f'other-{number % 97} [1/1] - "file{number}.bin" yEnc (1/1)'
            articles.append(
                FakeArticle(number, subject, "filler@example.invalid", date, f"filler-{number}@x")
            )
    return FakeGroup(name, articles)


def run_spec(
    port: int,
    subject: str,
    groups: list[str],
    *,
    timestamp: int | None = None,
    day: date | None = None,
    hours_back: int = 1,
    hours_forward: int = 1,
    connections: int = 4,
    title: str = "Release.Fictive.1080p",
    password: str | None = None,
    poster: str | None = None,
    ssl: bool = False,
    retries: int = 3,
    timeout: int = 5,
    host: str = "127.0.0.1",
) -> RunSpec:
    """A run against the fake server on `port` (by default a timestamp window around 20 000)."""
    if timestamp is None and day is None:
        timestamp = article_date(20_000)
    settings = AppSettings(
        usenet=UsenetSettings(
            host=host,
            port=port,
            ssl=ssl,
            username=USER,
            password=SecretStr(PASSWORD),
            connections=connections,
        ),
        search_window=SearchWindowSettings(overview_timeout=timeout, overview_retries=retries),
    )
    reference_day = day or datetime.fromtimestamp(timestamp or BASE_TIME, UTC).date()
    return RunSpec(
        subject=subject,
        title=title,
        groups=tuple(groups),
        reference_password=SecretStr(password) if password else None,
        window=SearchWindow(reference_day, hours_back, hours_forward, timestamp),
        client_category=None,
        settings=settings,
        poster=poster,
    )
