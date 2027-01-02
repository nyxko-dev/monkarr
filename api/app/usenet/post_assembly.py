"""Grouping of matching headers into posts, completeness and tolerance (R24.8, R24.9).

Every header whose subject contains the searched name is a `Hit`. Hits are grouped by post
(`ParsedSubject.post_key`: header text, or base file name when the header is empty, plus the
number of files), then by file name, then by segment number. Segments arrive out of order and
interleaved with other posts, so nothing here depends on the order in which hits are added.

- A post is *complete* when every file of the post is present (`[k/N]`) and each file has all
  its segments (`(p/P)`). When the subjects give no file counter the number of files is
  unknown: the post is complete when every file seen has all its segments.
- When the search ends without a complete post, the best candidate is accepted only within
  the tolerance: at most one file missing and at most 1 % of the segments missing (counted
  over the files present).
"""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field

from app.usenet.errors import SearchFailedError
from app.usenet.subjects import ParsedSubject, parse_subject

MAX_MISSING_FILES = 1
MAX_MISSING_SEGMENTS_PERCENT = 1.0
DEFAULT_MAX_HITS = 1_000_000
"""A name that matches more headers than this is too generic to be a post name."""


@dataclass(slots=True)
class Overview:
    """The overview fields the NZB needs, for one article."""

    message_id: str
    poster: str
    date: int
    size: int


@dataclass(slots=True)
class Hit:
    """One header whose subject contains the searched name."""

    number: int
    subject: str
    overview: Overview | None = None


@dataclass(slots=True)
class PostFile:
    """One file of a post: its segments by number, the lowest article number winning."""

    name: str
    index: int
    segment_total: int
    segments: dict[int, Hit] = field(default_factory=dict)

    @property
    def is_full(self) -> bool:
        return len(self.segments) >= self.segment_total


@dataclass(slots=True)
class Post:
    """The files and segments seen so far for one post key."""

    key: tuple[str, int]
    file_total: int | None
    files: dict[str, PostFile] = field(default_factory=dict)

    @property
    def files_missing(self) -> int:
        if self.file_total is None:
            return 0
        return max(0, self.file_total - len(self.files))

    @property
    def segments_expected(self) -> int:
        return sum(file.segment_total for file in self.files.values())

    @property
    def segments_present(self) -> int:
        return sum(min(len(file.segments), file.segment_total) for file in self.files.values())

    @property
    def segments_missing_percent(self) -> float:
        expected = self.segments_expected
        if expected == 0:
            return 100.0
        return (expected - self.segments_present) / expected * 100

    @property
    def is_complete(self) -> bool:
        return (
            bool(self.files)
            and self.files_missing == 0
            and all(file.is_full for file in self.files.values())
        )

    @property
    def is_acceptable(self) -> bool:
        """Within the tolerance (a complete post always is)."""
        return (
            bool(self.files)
            and self.files_missing <= MAX_MISSING_FILES
            and self.segments_missing_percent <= MAX_MISSING_SEGMENTS_PERCENT
        )

    @property
    def rank(self) -> tuple[int, float, int]:
        """Lower is better: fewer files missing, then fewer segments missing, then the
        post seen first (lowest article number)."""
        first = min(
            (hit.number for file in self.files.values() for hit in file.segments.values()),
            default=0,
        )
        return self.files_missing, self.segments_missing_percent, first

    def ordered_files(self) -> list[PostFile]:
        return sorted(self.files.values(), key=lambda file: (file.index, file.name))

    def hits(self) -> list[Hit]:
        return [hit for file in self.ordered_files() for hit in file.segments.values()]


class PostAssembler:
    """Collects hits and answers which posts exist and whether one is complete."""

    def __init__(self, max_hits: int = DEFAULT_MAX_HITS) -> None:
        self._max_hits = max_hits
        self._by_number: dict[int, Hit] = {}
        self._numbers: list[int] = []
        self._sorted = True
        self._posts: dict[tuple[str, int], Post] = {}
        self.duplicate_segments = 0

    @property
    def hit_count(self) -> int:
        return len(self._by_number)

    def add(self, number: int, subject: str, overview: Overview | None = None) -> Hit | None:
        """Register a matching header; None when that article number was already added."""
        if number in self._by_number:
            return None
        if len(self._by_number) >= self._max_hits:
            raise SearchFailedError("The search name matches too many headers to be a post name")
        hit = Hit(number, subject, overview)
        self._by_number[number] = hit
        if self._numbers and number < self._numbers[-1]:
            self._sorted = False
        self._numbers.append(number)
        self._place(hit, parse_subject(subject))
        return hit

    def _place(self, hit: Hit, parsed: ParsedSubject) -> None:
        key = parsed.post_key
        post = self._posts.get(key)
        if post is None:
            post = self._posts[key] = Post(key, parsed.file_total)
        file = post.files.get(parsed.file_name)
        if file is None:
            file = post.files[parsed.file_name] = PostFile(
                parsed.file_name, parsed.file_index, parsed.segment_total
            )
        file.segment_total = max(file.segment_total, parsed.segment_total)
        known = file.segments.get(parsed.segment_index)
        if known is None:
            file.segments[parsed.segment_index] = hit
        else:
            self.duplicate_segments += 1
            if hit.number < known.number:  # the oldest upload of the segment wins
                file.segments[parsed.segment_index] = hit

    def count_in(self, first: int, last: int) -> int:
        """Number of hits with an article number in [first, last]."""
        if not self._sorted:
            self._numbers.sort()
            self._sorted = True
        return bisect_right(self._numbers, last) - bisect_left(self._numbers, first)

    def posts(self) -> list[Post]:
        """Every post seen, best first."""
        return sorted(self._posts.values(), key=lambda post: post.rank)

    def complete_posts(self) -> list[Post]:
        return [post for post in self.posts() if post.is_complete]

    def acceptable_posts(self) -> list[Post]:
        return [post for post in self.posts() if post.is_acceptable]
