"""The native search end to end against the fake server (R26): nothing real is contacted."""

import asyncio
import dataclasses
import itertools
import re
from collections.abc import Callable
from datetime import date
from functools import cache

import pytest

from app.nzb_file import RetrievedNzb
from app.nzb_summary import read_head, summarize_nzb
from app.queue_worker import SearchLog, search_error_code
from app.redaction import EventLevel
from app.run_spec import RunSpec
from app.search_runner import RunnerBusyError, RunOutcome
from app.usenet.engine import NativeSearchRunner, SearchConfig
from tests.usenet.corpus import (
    PASSWORD,
    SMALL,
    USER,
    PostSpec,
    build_group,
    run_spec,
)
from tests.usenet.fake_news import ALL_COMMANDS, PLAIN_ARTICLE_DELAY, FakeNews, fake_server_for

GROUP = "alt.binaries.fictive"
NEEDLE = "Fictive.Show.S01E01"
SIZE = 40_000
Lines = list[tuple[EventLevel, str]]


def post(**overrides: object) -> PostSpec:
    fields: dict[str, object] = {"tag": NEEDLE, "start": 19_800, "files": 4, "segments": 10}
    fields.update(overrides)
    return PostSpec(**fields)  # type: ignore[arg-type]


@cache
def default_group():  # type: ignore[no-untyped-def]
    return build_group(GROUP, SIZE, [post()])


def runner(**overrides: object) -> NativeSearchRunner:
    options: dict[str, object] = {"timeout_seconds": 30.0, "retry_delay": 0.0, "tuning": SMALL}
    options.update(overrides)
    return NativeSearchRunner(SearchConfig(**options))  # type: ignore[arg-type]


async def search(
    server: FakeNews,
    spec: RunSpec | None = None,
    *,
    engine: NativeSearchRunner | None = None,
    on_line: Callable[[EventLevel, str], None] | None = None,
) -> tuple[RunOutcome, Lines]:
    lines: Lines = []
    if not server.article_delay:
        # A slow link by default: the compressed commands win the races (R24.5), so the tests
        # about what is read do not depend on the timing noise of an in-process server.
        server.article_delay = dict(PLAIN_ARTICLE_DELAY)

    def sink(level: EventLevel, message: str) -> None:
        lines.append((level, message))
        if on_line is not None:
            on_line(level, message)

    spec = spec or run_spec(server.port, NEEDLE, [GROUP])
    outcome = await (engine or runner()).run(spec, sink)
    return outcome, lines


def nzb_of(outcome: RunOutcome) -> RetrievedNzb:
    assert outcome.status == "succeeded", outcome
    assert outcome.nzb is not None
    return outcome.nzb


def messages(lines: Lines) -> str:
    return "\n".join(message for _, message in lines)


def requested_spans(server: FakeNews, verb: str = "XZHDR") -> list[tuple[int, int]]:
    """Ranges read with the subject command `verb` and with the overview command."""
    spans: list[tuple[int, int]] = []
    for command in server.commands:
        found = re.fullmatch(rf"(?:{verb} Subject|XZVER) (\d+)-(\d+)", command)
        if found:
            spans.append((int(found.group(1)), int(found.group(2))))
    return spans


def covers(spans: list[tuple[int, int]], number: int) -> bool:
    return any(first <= number <= last for first, last in spans)


# --- finding the post --------------------------------------------------------------------------


async def test_a_complete_post_is_found_among_interleaved_articles() -> None:
    async with fake_server_for(default_group()) as server:
        outcome, lines = await search(server)
    summary = summarize_nzb(nzb_of(outcome).content)
    assert (summary.file_count, summary.segment_count) == (4, 40)
    assert summary.groups == (GROUP,)
    assert "Post complete: 4 file(s), 40 segment(s)" in messages(lines)


async def test_the_nzb_carries_the_release_and_the_reference_password() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(
            server.port, NEEDLE, [GROUP], title="My.Release.1080p", password="pw-fictif"
        )
        outcome, lines = await search(server, spec)
    head = read_head(nzb_of(outcome).content)
    assert (head.name, head.password) == ("My.Release.1080p", "pw-fictif")
    assert nzb_of(outcome).file_name == "My.Release.1080p.nzb"
    assert "pw-fictif" not in messages(lines)


@pytest.mark.parametrize(
    "works",
    [
        set(ALL_COMMANDS),
        set(ALL_COMMANDS) - {"XZHDR", "XZVER"},
        {"XHDR", "XOVER"},
        {"HDR", "OVER"},
        {"XOVER"},
    ],
    ids=["zlib", "gzip-feature", "plain-x", "plain-rfc", "overview-only"],
)
async def test_the_same_post_is_found_whatever_commands_the_server_has(works: set[str]) -> None:
    async with fake_server_for(default_group(), works=works, advertise=["HDR", "OVER"]) as server:
        outcome, _ = await search(server)
    assert summarize_nzb(nzb_of(outcome).content).segment_count == 40


async def test_a_short_post_between_the_probes_is_found_by_refinement() -> None:
    group = build_group(GROUP, SIZE, [post(start=22_333, files=1, segments=3, spread=6)])
    async with fake_server_for(group) as server:
        outcome, _ = await search(server)
        assert summarize_nzb(nzb_of(outcome).content).segment_count == 3
        assert covers(requested_spans(server), 22_333)


async def test_a_post_is_found_though_dates_of_other_articles_are_forged() -> None:
    group = build_group(GROUP, SIZE, [post()], forged=0.05)
    async with fake_server_for(group) as server:
        outcome, _ = await search(server)
    assert summarize_nzb(nzb_of(outcome).content).segment_count == 40


async def test_a_day_window_is_searched_around_the_middle_of_the_day() -> None:
    group = build_group(GROUP, 140_000, [post(start=43_000)])
    async with fake_server_for(group) as server:
        spec = run_spec(
            server.port, NEEDLE, [GROUP], day=date(2026, 12, 25), hours_back=6, hours_forward=6
        )
        outcome, lines = await search(server, spec)
        assert summarize_nzb(nzb_of(outcome).content).segment_count == 40
        read = sum(last - first + 1 for first, last in requested_spans(server))
        assert read < 30_000  # never the 130 000 articles of the window
    assert "Window: articles" in messages(lines)


async def test_the_post_is_found_without_reading_the_whole_window() -> None:
    async with fake_server_for(default_group()) as server:
        outcome, _ = await search(server)
        assert outcome.status == "succeeded"
        read = sum(last - first + 1 for first, last in requested_spans(server))
        assert read < 3_600  # the window has 7 200 articles: less than half is read


async def test_the_search_reads_one_clean_chunk_on_each_side_of_the_post() -> None:
    async with fake_server_for(default_group()) as server:
        await search(server)
        spans = requested_spans(server)
    first, last = 19_800, 20_100 + 300  # the post spreads over 19 800 .. 20 099
    assert covers(spans, first - SMALL.chunk_size)
    assert covers(spans, last)


async def test_the_search_stops_at_the_first_complete_post() -> None:
    group = build_group(
        GROUP,
        SIZE,
        [post(), post(tag=NEEDLE + ".other", start=23_000, header="later", seed=2)],
    )
    async with fake_server_for(group) as server:
        outcome, _ = await search(server)
        assert summarize_nzb(nzb_of(outcome).content).segment_count == 40
        assert not covers(requested_spans(server), 23_100)


async def test_the_matching_is_case_insensitive() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(server.port, NEEDLE.upper(), [GROUP])
        outcome, _ = await search(server, spec)
    assert outcome.status == "succeeded"


@pytest.mark.parametrize("works", [set(ALL_COMMANDS), {"XOVER"}], ids=["headers", "overviews"])
async def test_only_the_subject_is_searched_not_the_poster(works: set[str]) -> None:
    async with fake_server_for(default_group(), works=works) as server:
        spec = run_spec(server.port, "filler@example", [GROUP])  # the filler poster, no subject
        outcome, lines = await search(server, spec)
    assert outcome.status == "failed"
    assert "No results found" in messages(lines)


# --- not found, tolerance -----------------------------------------------------------------------


async def test_a_post_outside_the_window_is_not_found() -> None:
    group = build_group(GROUP, SIZE, [post(start=30_000)])
    async with fake_server_for(group) as server:
        outcome, lines = await search(server)
        assert not covers(requested_spans(server), 30_100)
    assert outcome.status == "failed"
    seen = SearchLog()
    for _, message in lines:
        seen.see(message)
    assert search_error_code(outcome.status, seen) == "nzb_not_found"


async def test_a_name_that_matches_nothing_reads_the_whole_window_then_gives_up() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(server.port, "no-such-name", [GROUP])
        outcome, lines = await search(server, spec)
        read = sum(last - first + 1 for first, last in requested_spans(server))
    assert outcome.status == "failed"
    assert read >= 7_200  # never a silent gap: the whole window was read
    assert len(lines) < 30  # progress is aggregated, not one line per request


async def test_one_segment_missing_out_of_a_hundred_is_accepted() -> None:
    group = build_group(GROUP, SIZE, [post(files=4, segments=25, missing={(2, 7)})])
    async with fake_server_for(group) as server:
        outcome, lines = await search(server)
    assert summarize_nzb(nzb_of(outcome).content).segment_count == 99
    assert "within the tolerance" in messages(lines)


async def test_two_segments_missing_out_of_a_hundred_are_refused() -> None:
    group = build_group(GROUP, SIZE, [post(files=4, segments=25, missing={(2, 7), (3, 1)})])
    async with fake_server_for(group) as server:
        outcome, lines = await search(server)
    assert outcome.status == "failed"
    assert "No results found" in messages(lines)


async def test_one_missing_file_is_accepted_two_are_refused() -> None:
    one = build_group(
        GROUP, SIZE, [post(files=3, segments=20, missing={(3, s) for s in range(1, 21)})]
    )
    async with fake_server_for(one) as server:
        outcome, _ = await search(server)
    assert summarize_nzb(nzb_of(outcome).content).file_count == 2
    two = build_group(
        GROUP,
        SIZE,
        [post(files=4, segments=20, missing={(f, s) for f in (3, 4) for s in range(1, 21)})],
    )
    async with fake_server_for(two) as server:
        outcome, _ = await search(server)
    assert outcome.status == "failed"


# --- groups ---------------------------------------------------------------------------------------


async def test_groups_are_searched_in_order_until_one_has_the_post() -> None:
    empty_of_it = build_group("alt.binaries.first", SIZE, [])
    async with fake_server_for(empty_of_it, default_group()) as server:
        spec = run_spec(server.port, NEEDLE, ["alt.binaries.first", GROUP])
        outcome, lines = await search(server, spec)
    summary = summarize_nzb(nzb_of(outcome).content)
    assert summary.groups == (GROUP,)
    assert "Group alt.binaries.first: articles" in messages(lines)


async def test_the_first_group_with_an_acceptable_post_ends_the_search() -> None:
    second = build_group("alt.binaries.second", SIZE, [post()])
    async with fake_server_for(default_group(), second) as server:
        spec = run_spec(server.port, NEEDLE, [GROUP, "alt.binaries.second"])
        outcome, _ = await search(server, spec)
        assert outcome.status == "succeeded"
        assert server.group_commands().count("GROUP alt.binaries.second") == 0


async def test_a_group_the_server_does_not_have_is_skipped_with_a_warning() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(server.port, NEEDLE, ["alt.binaries.missing", GROUP])
        outcome, lines = await search(server, spec)
    assert outcome.status == "succeeded"
    assert ("warning", "Group alt.binaries.missing is not available on the server (411)") in lines


async def test_only_unknown_groups_end_with_no_result() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(server.port, NEEDLE, ["alt.binaries.missing"])
        outcome, lines = await search(server, spec)
    assert outcome.status == "failed"
    assert "No results found" in messages(lines)


# --- poster tie-break -------------------------------------------------------------------------------


def two_posters() -> tuple[PostSpec, PostSpec]:
    first = post(header=NEEDLE + ".1080p.WEB", poster="alice@example.invalid", start=19_800)
    second = post(
        header=NEEDLE + ".720p.HDTV", poster="bob@example.invalid", start=19_850, seed=2, tag="b"
    )
    return first, second


async def test_the_poster_breaks_a_tie_between_two_complete_posts() -> None:
    first, second = two_posters()
    group = build_group(GROUP, SIZE, [first, second])
    async with fake_server_for(group) as server:
        spec = run_spec(server.port, NEEDLE, [GROUP], poster="bob@example.invalid")
        outcome, _ = await search(server, spec)
    assert summarize_nzb(nzb_of(outcome).content).posters == ("bob@example.invalid",)


async def test_without_a_poster_the_first_post_seen_wins() -> None:
    first, second = two_posters()
    group = build_group(GROUP, SIZE, [first, second])
    async with fake_server_for(group) as server:
        outcome, _ = await search(server)
    assert summarize_nzb(nzb_of(outcome).content).posters == ("alice@example.invalid",)


async def test_a_poster_nobody_matches_never_refuses_the_post() -> None:
    first, second = two_posters()
    group = build_group(GROUP, SIZE, [first, second])
    async with fake_server_for(group) as server:
        spec = run_spec(server.port, NEEDLE, [GROUP], poster="nobody@example.invalid")
        outcome, _ = await search(server, spec)
    assert outcome.status == "succeeded"


async def test_a_known_poster_and_a_single_post_read_no_extra_overview() -> None:
    async with fake_server_for(default_group()) as server:
        await search(server)
        baseline = server.count("XZVER")
    async with fake_server_for(default_group()) as server:
        spec = run_spec(server.port, NEEDLE, [GROUP], poster="poster-a@example.invalid")
        outcome, _ = await search(server, spec)
        assert outcome.status == "succeeded"
        assert server.count("XZVER") == baseline


# --- reading around the hit: what is read, how much is logged --------------------------------------


def overview_spans(commands: list[str], verb: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for command in commands:
        found = re.fullmatch(rf"{verb} (\d+)-(\d+)", command)
        if found:
            spans.append((int(found.group(1)), int(found.group(2))))
    return spans


async def commands_before_the_end_of_the_search(
    server: FakeNews, spec: RunSpec | None = None
) -> tuple[list[str], list[str]]:
    """The commands received before the line "Search done" and the ones received after it."""
    seen: list[int] = []

    def hook(_: EventLevel, message: str) -> None:
        if message.startswith("Search done"):
            seen.append(len(server.commands))

    await search(server, spec, on_line=hook)
    return server.commands[: seen[0]], server.commands[seen[0] :]


async def test_the_overviews_around_the_hit_come_with_the_search_so_no_final_pass_is_needed() -> (
    None
):
    async with fake_server_for(default_group()) as server:
        _, after = await commands_before_the_end_of_the_search(server)
    late = overview_spans(after, "XZVER")
    # Only the headers of the first probe (which read subjects only) still need their overview.
    assert len(late) <= 1
    assert all(last - first + 1 <= SMALL.probe_size for first, last in late)


async def test_a_server_whose_overviews_are_not_compressed_reads_subjects_around_the_hit() -> None:
    async with fake_server_for(default_group(), works={"XHDR", "XOVER"}) as server:
        before, after = await commands_before_the_end_of_the_search(server)
    sized = [
        span
        for span in overview_spans(before, "XOVER")
        if span[1] - span[0] + 1 == SMALL.request_size
    ]
    assert sized == []  # a plain overview is ten times the bytes of a subject
    assert overview_spans(after, "XOVER")  # read at the end, for the post only


async def test_what_is_read_past_the_post_is_the_clean_chunk_and_the_requests_in_flight() -> None:
    async with fake_server_for(default_group()) as server:
        await search(server)
        around = [
            span
            for span in overview_spans(server.commands, "XZVER")
            if span[1] - span[0] + 1 == SMALL.request_size
        ]
    connections = 4
    slack = SMALL.chunk_size + 2 * connections * SMALL.request_size
    assert min(first for first, _ in around) >= 19_800 - slack
    assert max(last for _, last in around) <= 20_099 + slack


async def test_the_requests_around_the_hit_are_small_and_never_overlap() -> None:
    async with fake_server_for(default_group()) as server:
        await search(server)
        around = sorted(
            span
            for span in overview_spans(server.commands, "XZVER")
            if span[1] - span[0] + 1 == SMALL.request_size
        )
    assert len(around) > 2
    assert all(before[1] < after[0] for before, after in itertools.pairwise(around))


def progress_lines(lines: Lines) -> list[str]:
    return [message for _, message in lines if message.startswith("Reading around the hit")]


async def test_the_progress_log_does_not_grow_with_the_size_of_the_post() -> None:
    small = build_group(GROUP, 140_000, [post(start=60_000, spread=300)])
    large = build_group(GROUP, 140_000, [post(start=60_000, spread=30_000)])
    counts = []
    for group in (small, large):
        async with fake_server_for(group) as server:
            spec = run_spec(
                server.port, NEEDLE, [GROUP], day=date(2026, 12, 25), hours_back=6, hours_forward=6
            )
            outcome, lines = await search(server, spec)
            assert outcome.status == "succeeded"
            counts.append((len(lines), len(progress_lines(lines)), len(server.data_commands())))
    (_, small_progress, small_requests), (large_lines, large_progress, large_requests) = counts
    assert large_requests > 5 * small_requests  # many more articles read around the hit
    assert large_progress <= small_progress + 8  # a doubling each time: a logarithm
    assert large_lines <= 30


async def test_a_request_the_server_stalls_on_is_read_in_halves_and_the_search_goes_on() -> None:
    big_requests = dataclasses.replace(SMALL, request_size=600)
    async with fake_server_for(default_group(), stall_once_length=600) as server:
        spec = run_spec(server.port, NEEDLE, [GROUP], timeout=1)
        outcome, _ = await search(server, spec, engine=runner(tuning=big_requests))
        stalled = server.stall_once_length == 0  # the stall really happened
    assert stalled
    assert summarize_nzb(nzb_of(outcome).content).segment_count == 40


# --- connections and failures -------------------------------------------------------------------


async def test_the_number_of_connections_is_the_setting() -> None:
    async with fake_server_for(default_group(), delay=0.02) as server:
        spec = run_spec(server.port, NEEDLE, [GROUP], connections=3)
        await search(server, spec)
        assert server.max_open <= 3


async def test_every_connection_is_closed_at_the_end_of_the_run() -> None:
    async with fake_server_for(default_group()) as server:
        await search(server)
        await asyncio.sleep(0.2)
        assert server.connections_open == 0


async def test_a_server_limit_of_connections_is_accepted() -> None:
    async with fake_server_for(default_group(), max_connections=2) as server:
        spec = run_spec(server.port, NEEDLE, [GROUP], connections=6)
        outcome, _ = await search(server, spec)
        assert outcome.status == "succeeded"
        assert server.max_open <= 2


def break_after_negotiation(server: FakeNews, count: int) -> Callable[[EventLevel, str], None]:
    def hook(_: EventLevel, message: str) -> None:
        if message.startswith("Group ") and ": articles " in message:
            server.drop_next = count

    return hook


async def test_a_chunk_that_breaks_is_retried_and_the_search_goes_on() -> None:
    async with fake_server_for(default_group()) as server:
        outcome, _ = await search(server, on_line=break_after_negotiation(server, 3))
    assert summarize_nzb(nzb_of(outcome).content).segment_count == 40


async def test_a_chunk_that_keeps_failing_fails_the_search() -> None:
    async with fake_server_for(default_group()) as server:
        outcome, lines = await search(server, on_line=break_after_negotiation(server, 10_000))
    assert outcome.status == "failed"
    seen = SearchLog()
    for _, message in lines:
        seen.see(message)
    assert seen.failed
    assert search_error_code(outcome.status, seen) == "search_failed"


async def test_wrong_credentials_fail_the_search_without_echoing_them() -> None:
    async with fake_server_for(default_group(), password="another") as server:
        outcome, lines = await search(server)
    assert outcome.status == "failed"
    assert "Authentication failed" in messages(lines)
    assert PASSWORD not in messages(lines)
    assert USER not in messages(lines)


async def test_an_unreachable_server_fails_the_search() -> None:
    server = fake_server_for(default_group())
    async with server:
        spec = run_spec(server.port, NEEDLE, [GROUP], retries=1)
    outcome, lines = await search(server, spec)
    assert outcome.status == "failed"
    assert "cannot be reached" in messages(lines)


async def test_an_incomplete_provider_fails_the_search_at_once() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(server.port, NEEDLE, [GROUP])
        incomplete = spec.settings.usenet.model_copy(update={"host": None})
        spec = RunSpec(
            **{**spec.__dict__, "settings": spec.settings.model_copy(update={"usenet": incomplete})}
        )
        outcome, lines = await search(server, spec)
        assert server.connections_opened == 0
    assert outcome.status == "failed"
    assert "Usenet provider is incomplete" in messages(lines)


async def test_no_secret_reaches_the_log() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(server.port, NEEDLE, [GROUP], password="pw-fictif")
        _, lines = await search(server, spec)
    text = messages(lines)
    for forbidden in (PASSWORD, USER, "pw-fictif", "example.invalid"):
        assert forbidden not in text


async def test_the_log_tells_the_commands_the_window_and_the_result() -> None:
    async with fake_server_for(default_group()) as server:
        _, lines = await search(server)
    text = messages(lines)
    assert "Header commands: subjects XZHDR" in text
    assert "Window: articles" in text
    assert "Hit in articles" in text
    assert "Post complete" in text


async def test_an_nzb_over_the_size_cap_fails_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.usenet.engine.MAX_NZB_BYTES", 500)
    async with fake_server_for(default_group()) as server:
        outcome, lines = await search(server)
    assert outcome.status == "failed"
    assert "Search failed: The NZB is too large" in messages(lines)


# --- run control ------------------------------------------------------------------------------------


async def test_a_second_run_while_one_is_in_progress_is_refused() -> None:
    hold = asyncio.Event()
    async with fake_server_for(default_group(), hold=hold) as server:
        engine = runner()
        first = asyncio.create_task(search(server, engine=engine))
        await asyncio.sleep(0.2)
        assert engine.busy
        with pytest.raises(RunnerBusyError):
            await engine.run(run_spec(server.port, NEEDLE, [GROUP]), lambda *_: None)
        hold.set()
        outcome, _ = await first
        assert outcome.status == "succeeded"
        assert not engine.busy


async def test_cancelling_a_run_closes_every_connection_and_frees_the_runner() -> None:
    hold = asyncio.Event()
    async with fake_server_for(default_group()) as server:
        engine = runner()
        started = asyncio.Event()

        def on_line(_: EventLevel, message: str) -> None:
            if message.startswith("Header commands"):
                server.hold = hold
                started.set()

        task = asyncio.create_task(search(server, engine=engine, on_line=on_line))
        await asyncio.wait_for(started.wait(), 5)
        await asyncio.sleep(0.3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not engine.busy
        await asyncio.sleep(0.3)
        assert server.connections_open == 0
        hold.set()


async def test_a_run_over_the_time_limit_ends_timeout() -> None:
    hold = asyncio.Event()
    async with fake_server_for(default_group()) as server:

        def on_line(_: EventLevel, message: str) -> None:
            if message.startswith("Header commands"):
                server.hold = hold

        outcome, lines = await search(server, engine=runner(timeout_seconds=0.7), on_line=on_line)
        await asyncio.sleep(0.2)
        assert server.connections_open == 0
    assert outcome.status == "timeout"
    assert "time limit" in messages(lines)
    hold.set()
