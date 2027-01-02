"""Header parsing helpers and the header source (R26.3, R26.8)."""

import pytest
from pydantic import SecretStr

from app.settings_models import UsenetSettings
from app.usenet.errors import RequestFailedError, SearchFailedError
from app.usenet.headers import (
    HeaderProfile,
    HeaderScanner,
    HeaderSource,
    LineMatcher,
    matching_headers,
    overview_ranges,
    parse_date,
    parse_dates,
    parse_overview_line,
    range_command,
)
from app.usenet.nntp_client import MAX_LINE_BYTES, NntpConnection
from app.usenet.pool import ConnectionPool
from tests.usenet.corpus import PASSWORD, USER
from tests.usenet.fake_news import FakeArticle, FakeGroup, FakeNews, fake_server_for


def source_for(server: FakeNews, timeout: float = 2.0) -> tuple[ConnectionPool, HeaderSource]:
    settings = UsenetSettings(
        host="127.0.0.1", port=server.port, ssl=False, username=USER, password=SecretStr(PASSWORD)
    )

    async def factory() -> NntpConnection:
        return await NntpConnection.open(settings, timeout=timeout, connect_timeout=2.0)

    pool = ConnectionPool(factory, 2, retries=2, retry_delay=0)
    profile = HeaderProfile(False, "XHDR", "XHDR", "XOVER")
    return pool, HeaderSource(pool, profile, "alt.test")


def dated_group(numbers: range | list[int], forged: set[int] | None = None) -> FakeGroup:
    return FakeGroup(
        "alt.test",
        [
            FakeArticle(
                n,
                f"s{n}",
                "p",
                1_800_000_000 + (10**8 if n in (forged or set()) else n),
                f"i{n}@x",
            )
            for n in numbers
        ],
    )


def overview_line(number: int, subject: str, poster: str = "who@x") -> str:
    fields = [
        str(number),
        subject,
        poster,
        "Fri, 25 Dec 2026 10:39:29 GMT",
        f"<id{number}@x>",
        "",
        "12345",
        "90",
    ]
    return "\t".join(fields)


def block(*lines: str) -> bytes:
    return "".join(f"{line}\r\n" for line in lines).encode()


def test_a_block_without_the_name_is_never_split_into_lines() -> None:
    matcher = LineMatcher("needle")
    assert matcher.candidate_lines(block("1 a", "2 b", "3 c")) == []


def test_matching_is_case_insensitive() -> None:
    hits = matching_headers(
        block("1 a NEEDLE b", "2 other", "3 NeEdLe"), LineMatcher("needle"), overview=False
    )
    assert [number for number, _, _ in hits] == [1, 3]


def test_the_name_is_searched_in_the_subject_only_not_in_the_other_fields() -> None:
    lines = block(
        overview_line(1, "plain subject", poster="needle@x"),
        overview_line(2, "a needle here"),
    )
    hits = matching_headers(lines, LineMatcher("needle"), overview=True)
    assert [number for number, _, _ in hits] == [2]


def test_the_article_number_is_not_part_of_the_subject() -> None:
    assert matching_headers(block("12345 other"), LineMatcher("1234"), overview=False) == []


def test_a_name_with_accents_is_matched_case_insensitively() -> None:
    hits = matching_headers(block("1 un ÉTÉ chaud", "2 autre"), LineMatcher("été"), overview=False)
    assert [number for number, _, _ in hits] == [1]


def test_a_match_on_the_last_line_without_a_final_line_break_is_found() -> None:
    hits = matching_headers(b"1 x\r\n2 needle", LineMatcher("needle"), overview=False)
    assert [number for number, _, _ in hits] == [2]


def test_overview_hits_carry_the_message_id_poster_date_and_size() -> None:
    hits = matching_headers(block(overview_line(7, "needle")), LineMatcher("needle"), overview=True)
    overview = hits[0][2]
    assert overview is not None
    assert (overview.message_id, overview.poster, overview.size) == ("id7@x", "who@x", 12345)
    assert overview.date == 1_798_195_169


def test_an_overview_line_with_a_broken_shape_is_refused() -> None:
    assert parse_overview_line("12\tsubject only") is None
    assert parse_overview_line(overview_line(1, "s").replace("<id1@x>", "no-brackets")) is None
    assert parse_overview_line(overview_line(1, "s").replace("12345", "many")) is None


def test_dates_are_read_from_header_lines_and_overview_lines() -> None:
    assert parse_dates(
        block("1 Fri, 25 Dec 2026 10:39:29 GMT", "2 garbage", "x y"), overview=False
    ) == [1_798_195_169]
    assert parse_dates(block(overview_line(1, "s")), overview=True) == [1_798_195_169]


def test_an_unreadable_date_is_none() -> None:
    assert parse_date("not a date") is None
    assert parse_date("Fri, 25 Dec 2026 10:39:29 +0100") == 1_798_195_169 - 3600


def test_overview_ranges_read_through_small_gaps_and_split_big_ones() -> None:
    assert overview_ranges([10, 12, 15, 5000, 5001]) == [(10, 15), (5000, 5001)]
    assert overview_ranges([]) == []


def test_overview_ranges_are_capped_in_size() -> None:
    numbers = list(range(1, 20_000, 100))
    assert all(last - first < 5200 for first, last in overview_ranges(numbers))


def test_range_commands_name_the_field_only_for_header_commands() -> None:
    assert range_command("XZHDR", 1, 9, "Subject") == "XZHDR Subject 1-9"
    assert range_command("XOVER", 1, 9, None) == "XOVER 1-9"


async def test_the_date_of_a_position_is_the_median_of_the_articles_around_it() -> None:
    group = dated_group(range(1, 101), forged={50, 51, 52})  # three forged dates out of 21
    async with fake_server_for(group) as server:
        pool, source = source_for(server)
        await source.select()
        date = await source.date_at(50)
        await pool.close()
    assert date is not None
    assert abs(date - (1_800_000_000 + 50)) <= 11


async def test_a_position_without_a_dated_article_around_widens_its_window() -> None:
    group = dated_group(range(1, 2001, 100))  # one article every 100 numbers
    async with fake_server_for(group) as server:
        pool, source = source_for(server)
        await source.select()
        date = await source.date_at(1000)
        await pool.close()
    assert date is not None
    assert abs(date - (1_800_000_000 + 1000)) <= 200


async def test_a_position_outside_the_group_cannot_be_dated() -> None:
    async with fake_server_for(dated_group(range(1, 101))) as server:
        pool, source = source_for(server)
        await source.select()
        assert await source.date_at(10_000_000) is None
        await pool.close()


def test_two_matches_on_one_line_give_one_candidate_line() -> None:
    lines = LineMatcher("needle").candidate_lines(block("1 NEEDLE and needle", "2 b", "3 Needle"))
    assert lines == [b"1 NEEDLE and needle", b"3 Needle"]


def test_the_candidate_lines_of_a_block_are_found_without_altering_it() -> None:
    raw = block("1 a", "2 NeEdLe")
    LineMatcher("needle").candidate_lines(raw)
    assert raw == block("1 a", "2 NeEdLe")


def test_the_posters_of_many_overviews_share_one_string() -> None:
    first = parse_overview_line(overview_line(1, "s", poster="".join(["who", "@x"])))
    second = parse_overview_line(overview_line(2, "s", poster="".join(["who", "@x"])))
    assert first is not None and second is not None
    assert first[2].poster is second[2].poster


async def test_a_scan_with_overviews_reads_the_overview_command() -> None:
    group = dated_group(range(1, 201))
    group.articles[9].subject = "a needle here"
    async with fake_server_for(group) as server:
        pool, source = source_for(server)
        await source.select()
        hits = await source.scan(1, 200, LineMatcher("needle"), overviews=True)
        plain = await source.scan(1, 200, LineMatcher("needle"))
        await pool.close()
    assert server.count("XOVER") == 1  # the overview command of the profile
    assert [number for number, _, _ in hits] == [10]
    assert hits[0][2] is not None and hits[0][2].message_id == "i10@x"
    assert plain[0][2] is None  # the subject command gives no overview


def test_a_reply_fed_in_tiny_parts_gives_the_same_matches_as_the_whole_block() -> None:
    raw = block("1 a", "2 the NEEDLE", "3 c", "4 needle again", "5 e") + b"6 needle no break"
    matcher = LineMatcher("needle")
    scanner = HeaderScanner(matcher, overview=False)
    for offset in range(0, len(raw), 3):
        scanner.feed(raw[offset : offset + 3])
    assert scanner.finish() == matching_headers(raw, matcher, overview=False)
    assert [number for number, _, _ in scanner.hits] == [2, 4, 6]


def test_a_scanner_keeps_only_the_unfinished_line_between_two_parts() -> None:
    scanner = HeaderScanner(LineMatcher("needle"), overview=False)
    scanner.feed(b"1 a\r\n2 b\r\n3 unfinished li")
    assert scanner._tail == b"3 unfinished li"
    assert scanner.hits == []


def test_a_line_longer_than_any_header_is_not_kept() -> None:
    scanner = HeaderScanner(LineMatcher("needle"), overview=False)
    scanner.feed(b"x" * (MAX_LINE_BYTES + 1))
    assert scanner._tail == b""


async def test_a_scan_after_a_broken_reply_returns_each_header_once() -> None:
    group = dated_group(range(1, 3001))
    for article in group.articles:
        article.subject = f"needle {article.number}"
    async with fake_server_for(group) as server:
        pool, source = source_for(server)
        await source.select()
        server.drop_next = 1
        hits = await source.scan(1, 3000, LineMatcher("needle"))
        await pool.close()
    assert server.connections_opened >= 2  # the reply was cut: the range was read again
    assert sorted(number for number, _, _ in hits) == list(range(1, 3001))


def needle_group(count: int) -> FakeGroup:
    group = dated_group(range(1, count + 1))
    for article in group.articles:
        article.subject = f"needle {article.number}"
    return group


async def test_a_range_that_stalls_is_read_as_two_halves() -> None:
    async with fake_server_for(needle_group(1000), stall_ranges={(1, 1000)}) as server:
        pool, source = source_for(server, timeout=0.3)
        await source.select()
        hits = await source.scan(1, 1000, LineMatcher("needle"))
        await pool.close()
    assert sorted(number for number, _, _ in hits) == list(range(1, 1001))
    assert "XHDR Subject 1-500" in server.commands
    assert "XHDR Subject 501-1000" in server.commands


async def test_a_range_is_tried_once_before_it_is_split() -> None:
    async with fake_server_for(needle_group(1000), stall_ranges={(1, 1000)}) as server:
        pool, source = source_for(server, timeout=0.3)
        await source.select()
        await source.scan(1, 1000, LineMatcher("needle"))
        await pool.close()
    assert server.commands.count("XHDR Subject 1-1000") == 1


async def test_a_small_range_is_never_split_and_gets_all_its_retries() -> None:
    async with fake_server_for(needle_group(300), stall_ranges={(1, 300)}) as server:
        pool, source = source_for(server, timeout=0.2)
        await source.select()
        with pytest.raises(RequestFailedError):
            await source.scan(1, 300, LineMatcher("needle"))
        await pool.close()
    assert server.commands.count("XHDR Subject 1-300") == 2  # the two retries of the pool
    assert not any(command.startswith("XHDR Subject 1-150") for command in server.commands)


async def test_a_range_that_stalls_in_every_piece_fails_after_the_retries_of_the_smallest() -> None:
    stalls = {(1, 1000), (1, 500), (501, 1000), (1, 250), (251, 500), (501, 750), (751, 1000)}
    async with fake_server_for(needle_group(1000), stall_ranges=stalls) as server:
        pool, source = source_for(server, timeout=0.2)
        await source.select()
        with pytest.raises(RequestFailedError):
            await source.scan(1, 1000, LineMatcher("needle"))
        await pool.close()


async def test_the_overviews_of_a_range_that_stalls_are_read_in_halves() -> None:
    numbers = list(range(1, 1001, 100))  # read as the one range 1-901
    async with fake_server_for(needle_group(1000), stall_ranges={(1, 901)}) as server:
        pool, source = source_for(server, timeout=0.3)
        await source.select()
        found = await source.overviews(numbers)
        await pool.close()
    assert sorted(found) == numbers


async def test_a_refused_command_is_never_split() -> None:
    async with fake_server_for(needle_group(1000), works={"XOVER"}) as server:
        pool, source = source_for(server)
        await source.select()
        with pytest.raises(SearchFailedError):
            await source.scan(1, 1000, LineMatcher("needle"))
        await pool.close()
    assert server.commands.count("XHDR Subject 1-1000") == 1
