"""Live choice between the compressed and the plain header command of a server (R24.5).

Which one reads faster depends on the installation, not on the provider alone: compressed
replies carry far fewer bytes but the server spends its time compressing them (a fast link
often reads plain `XOVER` several times faster than `XZVER`, a slow link the opposite). So when
a server has both, a short race measures them on real requests: the first requests of the
phase alternate between the two commands, each one timed on its connection (articles per
second), and once each side has `per_side` timed requests the faster one is kept for the rest
of the run. The compressed command is kept unless the plain one is at least `PLAIN_GAIN` times
faster (ties and noise). Every request of the race is a useful one (a disjoint range the phase
had to read anyway), so the race reads nothing twice and nothing extra.
"""

from collections.abc import Callable
from dataclasses import dataclass
from statistics import fmean
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # headers.py builds on this module: a runtime import would be circular
    from app.usenet.headers import HeaderProfile, Variant

PLAIN_GAIN = 1.20
"""The plain command replaces the compressed one only when its requests are this much faster."""

Say = Callable[[str], None]
"""Writes one line of the search log."""


def spaced(number: float) -> str:
    """`7400` as `7 400`, for the log."""
    return f"{round(number):,}".replace(",", " ")


@dataclass(frozen=True)
class Ticket:
    """The command a request must use, and whether its timing counts for the race."""

    variant: Variant
    counted: bool


class CommandRace:
    """Race between a preferred (compressed) command and its plain alternative."""

    def __init__(
        self,
        label: str,
        preferred: Variant,
        alternative: Variant | None,
        per_side: int,
        say: Say | None = None,
    ) -> None:
        self._label = label
        self._preferred = preferred
        self._alternative = alternative
        self._per_side = max(1, per_side)
        self._say = say
        self._assigned = {preferred: 0}
        self._rates: dict[Variant, list[float]] = {preferred: []}
        if alternative is not None:
            self._assigned[alternative] = 0
            self._rates[alternative] = []
        self._winner: Variant | None = preferred if alternative is None else None

    @property
    def pending(self) -> bool:
        """True while the winner is not known: requests then say nothing about the size."""
        return self._winner is None

    @property
    def current(self) -> Variant:
        """The command to use when nothing asks for a ticket: the winner, else the preferred."""
        return self._winner or self._preferred

    def pick(self) -> Ticket:
        """The command of the next request. While the race is open the two commands alternate
        until each one was given `per_side` requests; a request beyond that, before the
        result is known, uses the preferred command and is not timed."""
        if self._winner is not None:
            return Ticket(self._winner, False)
        variant = min(self._assigned, key=lambda item: self._assigned[item])
        if self._assigned[variant] >= self._per_side:
            return Ticket(self._preferred, False)
        self._assigned[variant] += 1
        return Ticket(variant, True)

    def record(self, ticket: Ticket, articles: int, seconds: float) -> None:
        """A timed request read `articles` in `seconds` on its own connection."""
        if not ticket.counted or self._winner is not None or self._alternative is None:
            return
        self._rates[ticket.variant].append(articles / max(seconds, 1e-6))
        if all(len(rates) >= self._per_side for rates in self._rates.values()):
            self._decide(self._alternative)

    def _decide(self, alternative: Variant) -> None:
        preferred_rate = fmean(self._rates[self._preferred])
        alternative_rate = fmean(self._rates[alternative])
        plain_wins = alternative_rate >= preferred_rate * PLAIN_GAIN
        self._winner = alternative if plain_wins else self._preferred
        if self._say is not None:
            self._say(
                f"{self._label}: {self._preferred.describe()} {spaced(preferred_rate)} "
                f"articles/s per connection, {alternative.describe()} "
                f"{spaced(alternative_rate)} \u2192 {self._winner.describe()}"
            )


@dataclass(frozen=True)
class CommandRaces:
    """The races of a run: one for the subjects and dates, one for the overviews. They live as
    long as the run, so a second group uses the winners without racing again."""

    subjects: CommandRace
    overviews: CommandRace

    @classmethod
    def for_profile(cls, profile: HeaderProfile, per_side: int, say: Say | None) -> CommandRaces:
        return cls(
            CommandRace(
                "Subjects", profile.subject_variant, profile.plain_subject_variant, per_side, say
            ),
            CommandRace(
                "Overviews",
                profile.overview_variant,
                profile.plain_overview_variant,
                per_side,
                say,
            ),
        )

    @classmethod
    def without_race(cls, profile: HeaderProfile) -> CommandRaces:
        """The preferred commands of the profile, never raced."""
        return cls(
            CommandRace("Subjects", profile.subject_variant, None, 1),
            CommandRace("Overviews", profile.overview_variant, None, 1),
        )

    def of(self, *, overviews: bool) -> CommandRace:
        return self.overviews if overviews else self.subjects
