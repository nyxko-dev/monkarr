"""The arguments block and the elapsed time of a run log (R24.13)."""

import asyncio
import re
from datetime import date

import pytest

from app.redaction import MASK, EventLevel
from app.usenet.engine import format_elapsed
from tests.usenet.corpus import PASSWORD, USER, run_spec
from tests.usenet.fake_news import fake_server_for
from tests.usenet.test_engine import (
    GROUP,
    NEEDLE,
    Lines,
    default_group,
    messages,
    runner,
    search,
)


def header_of(lines: Lines) -> list[str]:
    return [message for _, message in lines[:10]]


async def test_the_log_starts_with_the_arguments_of_the_run() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(
            server.port, NEEDLE, [GROUP], title="My.Release.1080p", password="pw-fictif",
            poster="poster-a@example.invalid",
        )  # fmt: skip
        _, lines = await search(server, spec)
    assert header_of(lines) == [
        "Arguments provided:",
        "Title:       My.Release.1080p",
        f"Header:      {NEEDLE}",
        "Poster:      poster-a@example.invalid",
        f"Password:    {MASK}",
        f"Groups:      {GROUP}",
        "Date:        25.12.2026 05:33:20 UTC",
        "Window:      25.12.2026 04:33 UTC to 25.12.2026 06:33 UTC",
        "Category:    none",
        "Connections: 4",
    ]


async def test_a_day_only_run_logs_the_day_without_time() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(server.port, NEEDLE, [GROUP], day=date(2026, 12, 25), hours_back=6)
        _, lines = await search(server, spec)
    assert "Date:        25.12.2026" in header_of(lines)


async def test_a_run_without_password_or_poster_writes_none() -> None:
    async with fake_server_for(default_group()) as server:
        _, lines = await search(server)
    assert "Password:    none" in header_of(lines)
    assert "Poster:      none" in header_of(lines)


async def test_the_reference_password_value_never_reaches_the_log() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(server.port, NEEDLE, [GROUP], password="pw-fictif")
        _, lines = await search(server, spec)
    assert "pw-fictif" not in messages(lines)


async def test_a_password_inside_the_release_name_is_masked_in_the_title_line() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(
            server.port, NEEDLE, [GROUP], title="Release.pw-fictif.1080p", password="pw-fictif"
        )
        _, lines = await search(server, spec)
    assert f"Title:       Release.{MASK}.1080p" in header_of(lines)
    assert "pw-fictif" not in messages(lines)


async def test_the_usenet_host_and_credentials_are_not_in_the_arguments() -> None:
    async with fake_server_for(default_group()) as server:
        _, lines = await search(server)
    text = "\n".join(header_of(lines))
    assert USER not in text
    assert PASSWORD not in text
    assert "127.0.0.1" not in text


async def test_each_group_is_announced_before_it_is_searched() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(server.port, NEEDLE, ["alt.binaries.absent", GROUP])
        _, lines = await search(server, spec)
    text = [message for _, message in lines]
    assert text.index("Searching in group 'alt.binaries.absent' ...") < text.index(
        f"Searching in group '{GROUP}' ..."
    )


def last_line(lines: Lines) -> str:
    return lines[-1][1]


async def test_the_log_ends_with_the_elapsed_time_of_a_found_post() -> None:
    async with fake_server_for(default_group()) as server:
        _, lines = await search(server)
    assert last_line(lines).startswith("Elapsed: ")
    assert lines[-1][0] == "info"


async def test_the_log_ends_with_the_elapsed_time_when_nothing_is_found() -> None:
    async with fake_server_for(default_group()) as server:
        spec = run_spec(server.port, "no-such-name", [GROUP])
        outcome, lines = await search(server, spec)
    assert outcome.status == "failed"
    assert "No results found" in lines[-2][1]
    assert last_line(lines).startswith("Elapsed: ")


async def test_the_log_ends_with_the_elapsed_time_when_the_search_fails() -> None:
    async with fake_server_for(default_group(), password="another") as server:
        outcome, lines = await search(server)
    assert outcome.status == "failed"
    assert last_line(lines).startswith("Elapsed: ")


async def test_the_log_ends_with_the_elapsed_time_on_a_timeout() -> None:
    hold = asyncio.Event()
    async with fake_server_for(default_group()) as server:

        def on_line(_: EventLevel, message: str) -> None:
            if message.startswith("Header commands"):
                server.hold = hold

        outcome, lines = await search(server, engine=runner(timeout_seconds=0.7), on_line=on_line)
    hold.set()
    assert outcome.status == "timeout"
    assert last_line(lines).startswith("Elapsed: ")


async def test_the_log_ends_with_the_elapsed_time_of_a_cancelled_run() -> None:
    hold = asyncio.Event()
    lines: Lines = []
    async with fake_server_for(default_group()) as server:
        started = asyncio.Event()

        def sink(level: EventLevel, message: str) -> None:
            lines.append((level, message))
            if message.startswith("Header commands"):
                server.hold = hold
                started.set()

        task = asyncio.create_task(runner().run(run_spec(server.port, NEEDLE, [GROUP]), sink))
        await asyncio.wait_for(started.wait(), 5)
        await asyncio.sleep(0.3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        hold.set()
    assert last_line(lines).startswith("Elapsed: ")


async def test_the_header_and_the_elapsed_line_keep_the_log_short() -> None:
    async with fake_server_for(default_group()) as server:
        _, lines = await search(server)
    assert len(lines) < 40


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (0.04, "0.0 s"),
        (8.44, "8.4 s"),
        (59.94, "59.9 s"),
        (72.2, "1 min 12 s"),
        (3723.0, "1 h 02 min 03 s"),
    ],
)
def test_the_elapsed_time_is_written_in_seconds_then_minutes_then_hours(
    seconds: float, text: str
) -> None:
    assert format_elapsed(seconds) == text


async def test_the_search_done_line_tells_the_reading_rate() -> None:
    async with fake_server_for(default_group()) as server:
        _, lines = await search(server)
    done = next(message for _, message in lines if message.startswith("Search done"))
    assert re.search(r", \d+ articles/s$", done)


async def test_each_group_search_ends_with_the_duration_of_its_phases_and_its_cpu_time() -> None:
    async with fake_server_for(default_group()) as server:
        _, lines = await search(server)
    timing = next(message for _, message in lines if message.startswith("Timing: "))
    duration = r"\d+(\.\d)? s|\d+ min \d{2} s"
    assert re.fullmatch(
        rf"Timing: connection ({duration}), window bounds ({duration}), "
        rf"sampling ({duration}), around the hit ({duration}), "
        rf"final overviews ({duration}); CPU ({duration}) of ({duration})",
        timing,
    )


async def test_the_timing_line_comes_after_the_result_of_the_group() -> None:
    async with fake_server_for(default_group()) as server:
        _, lines = await search(server)
    found = [message for _, message in lines]
    timing = next(i for i, message in enumerate(found) if message.startswith("Timing: "))
    complete = next(i for i, message in enumerate(found) if message.startswith("Post complete"))
    assert complete < timing < len(found) - 1
