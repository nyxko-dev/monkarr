"""Choice of the header commands per server (R26.3): verified with real commands."""

import asyncio

import pytest
from pydantic import SecretStr

from app.settings_models import UsenetSettings
from app.usenet.capabilities import negotiate
from app.usenet.errors import NntpCommandError, SearchFailedError
from app.usenet.nntp_client import NntpConnection
from tests.usenet.corpus import PASSWORD, USER
from tests.usenet.fake_news import ALL_COMMANDS, FakeArticle, FakeGroup, FakeNews, fake_server_for


def group(count: int = 300) -> FakeGroup:
    return FakeGroup(
        "alt.test",
        [
            FakeArticle(n, f'head [1/1] "f{n}.bin" yEnc (1/1)', "p@x", 1_800_000_000 + n, f"i{n}@x")
            for n in range(1000, 1000 + count)
        ],
    )


def opener(server: FakeNews, timeout: float = 0.5):  # type: ignore[no-untyped-def]
    settings = UsenetSettings(
        host="127.0.0.1", port=server.port, ssl=False, username=USER, password=SecretStr(PASSWORD)
    )

    async def open_connection() -> NntpConnection:
        return await NntpConnection.open(settings, timeout=timeout, connect_timeout=2.0)

    return open_connection


async def test_the_zlib_commands_come_first() -> None:
    async with fake_server_for(group()) as server:
        result = await negotiate(opener(server), "alt.test")
        profile = result.profile
        assert (profile.subject_command, profile.date_command, profile.overview_command) == (
            "XZHDR",
            "XZHDR",
            "XZVER",
        )
        assert not profile.xfeature
        assert server.count("XFEATURE") == 0


async def test_without_xzhdr_the_gzip_feature_and_xhdr_come_second() -> None:
    works = set(ALL_COMMANDS) - {"XZHDR", "XZVER"}
    async with fake_server_for(group(), works=works) as server:
        result = await negotiate(opener(server), "alt.test")
        assert result.profile.xfeature
        assert (result.profile.subject_command, result.profile.overview_command) == (
            "XHDR",
            "XOVER",
        )
        # The returned connection already is in the compressed mode: it can join the pool.
        assert result.connection.compressed_replies
        block = await result.connection.fetch("XHDR Subject 1000-1004", compressed=True)
        assert block.count(b"\r\n") == 5


async def test_without_any_compression_plain_commands_are_used() -> None:
    works = {"XHDR", "XOVER"}
    async with fake_server_for(group(), works=works) as server:
        profile = (await negotiate(opener(server), "alt.test")).profile
        assert not profile.xfeature
        assert (profile.subject_command, profile.overview_command) == ("XHDR", "XOVER")


async def test_a_command_the_server_refuses_is_skipped_even_when_advertised() -> None:
    works = {"XHDR", "XOVER"}  # HDR and OVER answer 400, like on some providers
    async with fake_server_for(group(), works=works, advertise=["HDR", "OVER"]) as server:
        profile = (await negotiate(opener(server), "alt.test")).profile
        assert (profile.subject_command, profile.overview_command) == ("XHDR", "XOVER")


async def test_the_rfc_commands_are_used_when_the_server_has_them() -> None:
    works = {"HDR", "OVER"}
    async with fake_server_for(group(), works=works, advertise=["HDR", "OVER"]) as server:
        profile = (await negotiate(opener(server), "alt.test")).profile
        assert (profile.subject_command, profile.overview_command) == ("HDR", "OVER")


async def test_a_command_accepted_but_never_answered_is_skipped_after_its_timeout() -> None:
    async with fake_server_for(group(), silent={"XZHDR"}) as server:
        result = await negotiate(opener(server, timeout=0.3), "alt.test")
        assert result.profile.subject_command == "XHDR"
        assert result.profile.xfeature


async def test_xpat_is_never_used() -> None:
    async with fake_server_for(group(), works={"XHDR", "XOVER"}) as server:
        await negotiate(opener(server), "alt.test")
        assert not any(command.startswith("XPAT") for command in server.commands)


async def test_the_dates_come_from_the_overview_when_the_header_command_has_none() -> None:
    async with fake_server_for(group(), hide_fields={"date"}) as server:
        profile = (await negotiate(opener(server), "alt.test")).profile
        assert profile.subject_command == "XZHDR"
        assert profile.date_command == "XZVER"


async def test_the_overview_command_scans_the_subjects_when_no_header_command_works() -> None:
    async with fake_server_for(group(), works={"XOVER"}) as server:
        profile = (await negotiate(opener(server), "alt.test")).profile
        assert profile.subject_command == "XOVER"
        assert profile.date_command == "XOVER"


async def test_a_server_without_any_overview_command_fails_the_search() -> None:
    async with fake_server_for(group(), works={"XHDR"}) as server:
        with pytest.raises(SearchFailedError):
            await negotiate(opener(server), "alt.test")


async def test_an_unknown_group_is_a_refusal_and_no_connection_leaks() -> None:
    async with fake_server_for(group()) as server:
        with pytest.raises(NntpCommandError) as refused:
            await negotiate(opener(server), "alt.missing")
        assert refused.value.code == 411
        await asyncio.sleep(0.1)
        assert server.connections_open == 0


async def test_an_empty_group_is_reported_without_testing_any_command() -> None:
    empty = FakeGroup("alt.empty", [])
    async with fake_server_for(empty) as server:
        result = await negotiate(opener(server), "alt.empty")
        assert result.info.count == 0
        assert server.data_commands() == []


async def test_the_plain_commands_that_work_are_kept_as_alternatives_of_the_compressed_ones() -> (
    None
):
    async with fake_server_for(group()) as server:
        profile = (await negotiate(opener(server), "alt.test")).profile
        assert (profile.plain_subject, profile.plain_overview) == ("XHDR", "XOVER")


async def test_a_plain_command_the_server_refuses_is_no_alternative() -> None:
    async with fake_server_for(group(), works={"XZHDR", "XZVER"}) as server:
        profile = (await negotiate(opener(server), "alt.test")).profile
        assert (profile.plain_subject, profile.plain_overview) == (None, None)
        assert profile.plain_overview_variant is None


async def test_the_plain_commands_are_tested_before_the_gzip_feature_is_enabled() -> None:
    works = set(ALL_COMMANDS) - {"XZHDR", "XZVER"}
    async with fake_server_for(group(), works=works) as server:
        result = await negotiate(opener(server), "alt.test")
    verbs = [command.split(" ")[0] for command in server.commands]
    feature = verbs.index("XFEATURE")
    assert "XHDR" in verbs[:feature] and "XOVER" in verbs[:feature]
    assert result.profile.plain_overview == "XOVER"
    assert result.connection.compressed_replies


async def test_a_server_with_plain_commands_only_has_no_alternative() -> None:
    async with fake_server_for(group(), works={"XHDR", "XOVER"}) as server:
        profile = (await negotiate(opener(server), "alt.test")).profile
        assert (profile.plain_subject_variant, profile.plain_overview_variant) == (None, None)
