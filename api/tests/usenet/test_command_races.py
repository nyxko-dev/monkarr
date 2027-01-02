"""The live race between the compressed and the plain header commands (R24.5, R24.13).

The fake server throttles the replies of each command per article (`article_delay`), so which
command is faster is a choice of the test, not of the timing noise of an in-process server."""

import itertools
import re

from pydantic import SecretStr

from app.nzb_summary import summarize_nzb
from app.redaction import EventLevel
from app.settings_models import UsenetSettings
from app.usenet.command_race import CommandRace, Ticket
from app.usenet.headers import HeaderProfile, Variant
from app.usenet.nntp_client import NntpConnection
from app.usenet.pool import ConnectionPool
from tests.usenet.corpus import PASSWORD, SMALL, USER, run_spec
from tests.usenet.fake_news import ALL_COMMANDS, FakeNews, fake_server_for
from tests.usenet.test_engine import (
    GROUP,
    Lines,
    default_group,
    messages,
    nzb_of,
    overview_spans,
    progress_lines,
    search,
)

ZLIB_SLOW = {"XZHDR": 4e-4, "XZVER": 4e-4}
"""The compressed commands cost 40 ms per 100 articles: the plain ones win."""
PLAIN_SLOW = {"XHDR": 4e-4, "XOVER": 4e-4, "HDR": 4e-4, "OVER": 4e-4}
"""The plain commands cost 40 ms per 100 articles: the compressed ones win."""
ALIKE = {"XZHDR": 3e-4, "XZVER": 3e-4, "XHDR": 3e-4, "XOVER": 3e-4}
"""Every command costs the same per article."""

ZVER = Variant("XZVER", True)
XOVER = Variant("XOVER", False)
OVERVIEW_RACE = re.compile(
    r"Overviews: XZVER \d[\d ]* articles/s per connection, XOVER \d[\d ]* \u2192 (XZVER|XOVER)"
)
SUBJECT_RACE = re.compile(
    r"Subjects: XZHDR \d[\d ]* articles/s per connection, XHDR \d[\d ]* \u2192 (XZHDR|XHDR)"
)


# --- the race itself ------------------------------------------------------------------------------


def race(per_side: int = 2, said: list[str] | None = None) -> CommandRace:
    lines = said if said is not None else []
    return CommandRace("Overviews", ZVER, XOVER, per_side, lines.append)


def run(target: CommandRace, compressed_rate: float, plain_rate: float, per_side: int = 2) -> None:
    """Complete `per_side` timed requests of each command at the given articles/s."""
    for _ in range(2 * per_side):
        ticket = target.pick()
        rate = compressed_rate if ticket.variant == ZVER else plain_rate
        target.record(ticket, 1000, 1000 / rate)


def test_the_faster_command_wins_the_race() -> None:
    target = race()
    run(target, 2_100, 7_400)
    assert target.current == XOVER


def test_the_compressed_command_wins_when_it_is_the_faster() -> None:
    target = race()
    run(target, 7_400, 2_100)
    assert target.current == ZVER


def test_a_tie_keeps_the_compressed_command() -> None:
    target = race()
    run(target, 1_000, 1_000)
    assert target.current == ZVER


def test_a_plain_command_only_a_little_faster_does_not_replace_the_compressed_one() -> None:
    target = race()
    run(target, 1_000, 1_190)
    assert target.current == ZVER


def test_a_plain_command_at_least_twenty_percent_faster_replaces_the_compressed_one() -> None:
    target = race()
    run(target, 1_000, 1_210)
    assert target.current == XOVER


def test_the_race_is_open_until_each_command_has_its_timed_requests() -> None:
    target = race(per_side=2)
    for _ in range(3):
        ticket = target.pick()
        target.record(ticket, 1000, 1.0)
    assert target.pending
    assert target.current == ZVER


def test_the_two_commands_alternate_while_the_race_is_open() -> None:
    target = race(per_side=2)
    assert [target.pick().variant for _ in range(4)].count(ZVER) == 2


def test_a_request_beyond_the_race_uses_the_preferred_command_and_is_not_timed() -> None:
    target = race(per_side=2)
    for _ in range(4):
        target.pick()
    assert target.pick() == Ticket(ZVER, False)


def test_a_command_without_alternative_has_no_race_and_says_nothing() -> None:
    said: list[str] = []
    target = CommandRace("Overviews", ZVER, None, 2, said.append)
    assert not target.pending
    assert target.pick() == Ticket(ZVER, False)
    target.record(Ticket(ZVER, True), 1000, 1.0)
    assert said == []


def test_a_decided_race_is_not_timed_again() -> None:
    said: list[str] = []
    target = race(said=said)
    run(target, 2_100, 7_400)
    target.record(Ticket(ZVER, True), 1000, 0.001)
    assert target.current == XOVER
    assert len(said) == 1


def test_the_race_line_gives_both_rates_and_the_winner() -> None:
    said: list[str] = []
    run(race(said=said), 2_100, 7_400)
    assert said == ["Overviews: XZVER 2 100 articles/s per connection, XOVER 7 400 \u2192 XOVER"]


def test_a_gzip_command_is_told_from_the_same_plain_one_in_the_race_line() -> None:
    said: list[str] = []
    target = CommandRace(
        "Overviews", Variant("XOVER", True), Variant("XOVER", False), 1, said.append
    )
    run(target, 1_000, 1_000, per_side=1)
    assert said == [
        "Overviews: XOVER (gzip) 1 000 articles/s per connection, XOVER 1 000 \u2192 XOVER (gzip)"
    ]


def test_a_profile_races_only_the_plain_commands_that_work() -> None:
    raced = HeaderProfile(False, "XZHDR", "XZHDR", "XZVER", "XHDR", "XOVER")
    assert raced.plain_overview_variant == XOVER
    assert raced.plain_subject_variant == Variant("XHDR", False)
    plain = HeaderProfile(False, "XHDR", "XHDR", "XOVER", "XHDR", "XOVER")
    assert plain.plain_overview_variant is None  # the preferred commands already are plain
    assert plain.plain_subject_variant is None
    alone = HeaderProfile(False, "XZHDR", "XZHDR", "XZVER")
    assert alone.plain_overview_variant is None


# --- the race inside a search -------------------------------------------------------------------


class Seen:
    """Where in the command log of the server each line of the search log was written."""

    def __init__(self, server: FakeNews) -> None:
        self._server = server
        self.at: dict[str, int] = {}
        self.framings_at: dict[str, int] = {}

    def __call__(self, _: EventLevel, message: str) -> None:
        key = message.split(":")[0]
        self.at.setdefault(key, len(self._server.commands))
        self.framings_at.setdefault(key, len(self._server.framings))


def race_lines(lines: Lines, pattern: re.Pattern[str]) -> list[str]:
    return [message for message in messages(lines).splitlines() if pattern.fullmatch(message)]


def around_spans(server: FakeNews, verb: str) -> list[tuple[int, int]]:
    return [
        span
        for span in overview_spans(server.commands, verb)
        if span[1] - span[0] + 1 == SMALL.request_size
    ]


async def test_the_plain_overview_wins_when_the_compressed_one_is_slower() -> None:
    async with fake_server_for(default_group(), article_delay=ZLIB_SLOW) as server:
        outcome, lines = await search(server)
    assert summarize_nzb(nzb_of(outcome).content).segment_count == 40
    (line,) = race_lines(lines, OVERVIEW_RACE)
    assert line.endswith("\u2192 XOVER")


async def test_the_compressed_overview_wins_when_the_plain_one_is_slower() -> None:
    async with fake_server_for(default_group(), article_delay=PLAIN_SLOW) as server:
        _, lines = await search(server)
    (line,) = race_lines(lines, OVERVIEW_RACE)
    assert line.endswith("\u2192 XZVER")


async def test_a_tie_between_the_overview_commands_keeps_the_compressed_one() -> None:
    async with fake_server_for(default_group(), article_delay=ALIKE) as server:
        _, lines = await search(server)
    (line,) = race_lines(lines, OVERVIEW_RACE)
    assert line.endswith("\u2192 XZVER")


async def test_the_rest_of_the_read_around_the_hit_uses_the_winner() -> None:
    async with fake_server_for(default_group(), article_delay=ZLIB_SLOW) as server:
        seen = Seen(server)
        await search(server, on_line=seen)
        decided = seen.at["Overviews"]
        later = server.commands[decided:]
    connections = 4
    assert len(overview_spans(later, "XZVER")) <= connections  # only the ones in flight
    assert len(overview_spans(later, "XOVER")) > 2


async def test_the_requests_of_the_race_never_read_an_article_twice() -> None:
    async with fake_server_for(default_group(), article_delay=ZLIB_SLOW) as server:
        await search(server)
        around = sorted(around_spans(server, "XZVER") + around_spans(server, "XOVER"))
    assert around_spans(server, "XZVER") and around_spans(server, "XOVER")  # both took part
    assert all(before[1] < after[0] for before, after in itertools.pairwise(around))


async def test_the_final_overview_pass_stays_empty_with_the_plain_overview() -> None:
    async with fake_server_for(default_group(), article_delay=ZLIB_SLOW) as server:
        seen = Seen(server)
        await search(server, on_line=seen)
        after = server.commands[seen.at["Search done"] :]
    late = overview_spans(after, "XOVER") + overview_spans(after, "XZVER")
    # Only the headers of the first probe (which read subjects only) still need their overview.
    assert len(late) <= 1
    assert all(last - first + 1 <= SMALL.probe_size for first, last in late)


async def test_the_plain_overview_gives_every_match_its_overview() -> None:
    async with fake_server_for(default_group(), article_delay=ZLIB_SLOW) as server:
        outcome, _ = await search(server)
    assert summarize_nzb(nzb_of(outcome).content).segment_count == 40


async def test_the_progress_lines_give_the_size_of_the_requests() -> None:
    async with fake_server_for(default_group()) as server:
        _, lines = await search(server)
    progress = progress_lines(lines)
    assert progress
    assert all(re.search(r", requests of \d[\d ]*$", line) for line in progress)
    assert progress[0].endswith(f"requests of {SMALL.request_size}")


async def test_a_server_with_one_overview_command_does_not_race() -> None:
    for works in ({"XZHDR", "XZVER"}, {"XHDR", "XOVER"}):
        async with fake_server_for(default_group(), works=works) as server:
            _, lines = await search(server)
        assert "Overviews:" not in messages(lines)
        assert "Subjects:" not in messages(lines)


async def test_the_subjects_race_on_the_probes_of_the_sampling() -> None:
    async with fake_server_for(default_group(), article_delay=ZLIB_SLOW) as server:
        spec = run_spec(server.port, "Nothing.Matches.This", [GROUP])
        _, lines = await search(server, spec)
        plain = [command for command in server.commands if command.startswith("XHDR Subject")]
    (line,) = race_lines(lines, SUBJECT_RACE)
    assert line.endswith("\u2192 XHDR")
    assert len(plain) > 4  # the rest of the window was read with the winner


async def test_the_window_bounds_are_not_raced() -> None:
    async with fake_server_for(default_group(), article_delay=ZLIB_SLOW) as server:
        _, lines = await search(server)
        dates = [c for c in server.commands if re.fullmatch(r"X\w*HDR Date \d+-\d+", c)]
    assert dates and all(command.startswith("XZHDR") for command in dates)
    assert "Overviews:" in messages(lines)


# --- servers whose compression is the XFEATURE switch -----------------------------------------


GZIP_ONLY = set(ALL_COMMANDS) - {"XZHDR", "XZVER"}
GZIP_SLOW = {"XHDR+GZIP": 4e-4, "XOVER+GZIP": 4e-4}
"""The same commands cost 40 ms per 100 articles on a connection in the compressed mode."""


async def test_a_plain_read_never_uses_a_connection_where_xfeature_was_enabled() -> None:
    async with fake_server_for(default_group(), works=GZIP_ONLY, article_delay=GZIP_SLOW) as server:
        outcome, lines = await search(server)
        framings = set(server.framings)
    assert summarize_nzb(nzb_of(outcome).content).segment_count == 40
    (line,) = race_lines(
        lines, re.compile(r"Overviews: XOVER \(gzip\) \d[\d ]* articles/s per connection, .*")
    )
    assert line.endswith("\u2192 XOVER")
    # Both framings of the same command were read, each on a connection of its own.
    assert {("XOVER", True), ("XOVER", False)} <= framings


async def test_after_a_plain_win_the_overviews_are_no_longer_read_in_the_gzip_mode() -> None:
    async with fake_server_for(default_group(), works=GZIP_ONLY, article_delay=GZIP_SLOW) as server:
        seen = Seen(server)
        await search(server, on_line=seen)
        later = server.framings[seen.framings_at["Overviews"] :]
    assert ("XOVER", False) in later
    assert later.count(("XOVER", True)) <= 4  # only the requests in flight at the decision


async def test_the_gzip_overview_wins_on_a_server_with_only_the_feature_when_plain_is_slower() -> (
    None
):
    async with fake_server_for(
        default_group(), works=GZIP_ONLY, article_delay={"XOVER": 4e-4, "XHDR": 4e-4}
    ) as server:
        outcome, lines = await search(server)
    assert summarize_nzb(nzb_of(outcome).content).segment_count == 40
    (line,) = race_lines(
        lines, re.compile(r"Overviews: XOVER \(gzip\) \d[\d ]* articles/s per connection, .*")
    )
    assert line.endswith("\u2192 XOVER (gzip)")


# --- the pool hands out the framing a command needs ---------------------------------------------


async def pooled(server: FakeNews, size: int) -> ConnectionPool:
    settings = UsenetSettings(
        host="127.0.0.1", port=server.port, ssl=False, username=USER, password=SecretStr(PASSWORD)
    )

    async def plain() -> NntpConnection:
        return await NntpConnection.open(settings, timeout=1.0, connect_timeout=2.0)

    async def compressed() -> NntpConnection:
        connection = await plain()
        assert await connection.enable_compression()
        return connection

    return ConnectionPool(plain, size, retries=2, retry_delay=0, compressed_factory=compressed)


async def framing(connection: NntpConnection) -> bool:
    return connection.compressed_replies


async def test_a_plain_read_never_gets_a_connection_where_the_feature_was_enabled() -> None:
    async with fake_server_for(default_group()) as server:
        pool = await pooled(server, 3)
        assert await pool.run(framing, gzip=True) is True
        assert await pool.run(framing, gzip=False) is False
        assert await pool.run(framing, gzip=True) is True
        assert await pool.run(framing, gzip=False) is False
        assert server.connections_opened == 2  # one of each kind, reused
        await pool.close()


async def test_a_full_pool_swaps_an_idle_connection_of_the_other_framing() -> None:
    async with fake_server_for(default_group()) as server:
        pool = await pooled(server, 1)
        assert await pool.run(framing, gzip=True) is True
        assert await pool.run(framing, gzip=False) is False
        assert server.connections_opened == 2
        assert server.max_open <= 2  # the swapped one was closed (it may still be closing)
        assert await pool.run(framing, gzip=None) is False  # any connection will do
        assert server.connections_opened == 2
        await pool.close()
