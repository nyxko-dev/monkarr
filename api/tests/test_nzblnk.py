"""Unit tests for NZBLNK URI parsing."""

from datetime import UTC, datetime

import pytest

from app.nzblnk import NzblnkError, find_nzblnk, parse_nzblnk

VALID = "t=La-Fable-Lunaire.S00E00.FICTIF&h=SUJET-FICTIF-EXEMPLE-000&g=a.b.example&g=alt.binaries.example.series&p=MDP-FICTIF&d=12.01.2026"


def test_find_spec_form() -> None:
    assert find_nzblnk(f"voir nzblnk:?{VALID} merci") == VALID


def test_find_double_slash_form() -> None:
    assert find_nzblnk(f"nzblnk://?{VALID}") == VALID


def test_find_returns_none_without_uri() -> None:
    assert find_nzblnk("https://example.invalid/?h=x") is None


def test_valid_uri_fields() -> None:
    link = parse_nzblnk(VALID)
    assert link.title == "La-Fable-Lunaire.S00E00.FICTIF"
    assert link.subject == "SUJET-FICTIF-EXEMPLE-000"
    assert link.groups == ["alt.binaries.example", "alt.binaries.example.series"]


def test_plus_is_decoded_as_space() -> None:
    assert parse_nzblnk("t=La+Fable&h=SUJET").title == "La Fable"


def test_password_parameter_is_never_exposed() -> None:
    link = parse_nzblnk(VALID)
    assert "MDP-FICTIF" not in repr(link)


def test_date_dmy_is_accepted() -> None:
    link = parse_nzblnk(VALID)
    assert link.post_date is not None and link.post_date.value == datetime(
        2026, 1, 12, 12, 0, tzinfo=UTC
    )


def test_date_unix_timestamp_is_accepted() -> None:
    link = parse_nzblnk("t=T&h=H&d=1768248000")
    assert link.post_date is not None and link.post_date.value == datetime.fromtimestamp(
        1768248000, tz=UTC
    )


@pytest.mark.parametrize(
    "query",
    [
        "h=SUJET",  # missing t
        "t=TITRE",  # missing h
        "t=&h=SUJET",  # empty t
        "t=A&t=B&h=SUJET",  # repeated t
        "t=T&h=H&g=not_a_group",  # invalid group
        "t=T&h=H&d=hier",  # invalid date
        "t=T&h=" + "x" * 301,  # too long
        "t=T&h=H%00X",  # control character
    ],
)
def test_malformed_uri_is_rejected(query: str) -> None:
    with pytest.raises(NzblnkError):
        parse_nzblnk(query)


def test_too_many_parameters_is_rejected() -> None:
    with pytest.raises(NzblnkError):
        parse_nzblnk("t=T&h=H&" + "&".join(f"g=alt.binaries.g{i}" for i in range(60)))


def test_unix_timestamp_date_is_exposed_exactly() -> None:
    link = parse_nzblnk(VALID.replace("d=12.01.2026", "d=1768046400"))
    assert link.post_timestamp == 1768046400


def test_day_date_has_no_timestamp() -> None:
    assert parse_nzblnk(VALID).post_timestamp is None
