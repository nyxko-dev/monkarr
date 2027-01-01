"""Redaction of the nzb-monkey-go output."""

from urllib.parse import quote, quote_plus

import pytest

from app.redaction import MASK, MAX_LINE_LENGTH, RAW_LINE_LIMIT, LineAssembler, Redactor

SECRET = "MDP-FICTIF"


def _lines(redactor: Redactor, text: str) -> list[tuple[str, str]]:
    assembler = LineAssembler(guard=redactor.max_secret_length)
    raw = assembler.feed(text) + assembler.flush()
    out: list[tuple[str, str]] = []
    for line in raw:
        sanitized = redactor.sanitize(line)
        if sanitized is not None:
            out.append(sanitized)
    return out


def test_known_secret_is_masked_anywhere_in_a_line() -> None:
    redactor = Redactor([SECRET])
    assert redactor.sanitize(f"INFO: value={SECRET}!") == ("info", f"value={MASK}!")


def test_every_secret_is_masked() -> None:
    redactor = Redactor(["alpha-fictif", "beta-fictif", "gamma-fictif"])
    result = redactor.sanitize("alpha-fictif beta-fictif gamma-fictif")
    assert result == ("info", f"{MASK} {MASK} {MASK}")


def test_url_encoded_variants_are_masked() -> None:
    secret = "p@ss w/rd:fictif&x"
    redactor = Redactor([secret])
    for variant in (quote(secret, safe=""), quote(secret, safe="/"), quote_plus(secret)):
        result = redactor.sanitize(f"url?x={variant}&y=1")
        assert result is not None
        assert variant not in result[1]
        assert MASK in result[1]


def test_lowercase_percent_encoding_is_masked() -> None:
    secret = "a/b@c"
    redactor = Redactor([secret])
    result = redactor.sanitize("x=" + quote(secret, safe="").lower())
    assert result is not None
    assert "a%2fb%40c" not in result[1]


def test_password_line_is_masked_even_if_the_value_is_unknown() -> None:
    redactor = Redactor([])
    assert redactor.sanitize("Password: totally-unknown") == ("info", f"Password: {MASK}")


def test_password_line_is_masked_case_insensitively_and_with_equals() -> None:
    redactor = Redactor([])
    assert redactor.sanitize("PASSWORD = x y z") == ("info", f"PASSWORD = {MASK}")


def test_ansi_sequences_are_stripped() -> None:
    redactor = Redactor([])
    assert redactor.sanitize("\x1b[31mERROR:\x1b[0m boom") == ("error", "boom")


def test_secret_split_by_ansi_codes_is_still_masked() -> None:
    redactor = Redactor([SECRET])
    result = redactor.sanitize("MDP-\x1b[1mFICTIF\x1b[0m")
    assert result == ("info", MASK)


def test_control_characters_are_removed() -> None:
    redactor = Redactor([])
    assert redactor.sanitize("a\x00b\x07c\x7fd‮e") == ("info", "abcde")


def test_countdown_lines_are_dropped() -> None:
    redactor = Redactor([])
    assert redactor.sanitize("   Ending program in 1 seconds ") is None


def test_real_countdown_with_cursor_resets_yields_no_events() -> None:
    redactor = Redactor([])
    text = "\x1b[G\x1b[K   Ending program in 1 seconds \x1b[G\x1b[K   Ending program in 0 seconds ."
    assert _lines(redactor, text) == []


def test_empty_lines_are_dropped() -> None:
    assert Redactor([]).sanitize("  \x1b[0m  ") is None


@pytest.mark.parametrize(
    ("line", "level", "message"),
    [
        ("WARNING:  unable to connect", "warning", "unable to connect"),
        ("ERROR:    No results found", "error", "No results found"),
        ("INFO: hello", "info", "hello"),
        ("Searching on NZB direct search ...", "info", "Searching on NZB direct search ..."),
    ],
)
def test_lines_are_classified(line: str, level: str, message: str) -> None:
    assert Redactor([]).sanitize(line) == (level, message)


def test_long_lines_are_capped_after_redaction() -> None:
    redactor = Redactor([SECRET])
    line = "x" * (MAX_LINE_LENGTH - 3) + SECRET
    result = redactor.sanitize(line)
    assert result is not None
    assert len(result[1]) <= MAX_LINE_LENGTH
    assert "MDP" not in result[1]
    assert "FICTIF" not in result[1]


def test_empty_secrets_are_ignored() -> None:
    assert Redactor(["", ""]).sanitize("plain text") == ("info", "plain text")


def test_overlapping_secrets_leave_no_leftover() -> None:
    redactor = Redactor(["user", "user-password-fictif"])
    assert redactor.sanitize("x user-password-fictif y") == ("info", f"x {MASK} y")


def test_assembler_handles_chunks_split_mid_line() -> None:
    redactor = Redactor([SECRET])
    assembler = LineAssembler(guard=redactor.max_secret_length)
    raw = assembler.feed("Header: MDP-FI") + assembler.feed("CTIF and more\nnext")
    raw += assembler.flush()
    assert raw == ["Header: MDP-FICTIF and more", "next"]


def test_overlong_line_is_cut_without_exposing_a_partial_secret() -> None:
    secret = "S3CRET-" + "z" * 40
    redactor = Redactor([secret])
    guard = redactor.max_secret_length
    # The secret straddles the forced cut of the raw line.
    text = "a" * (RAW_LINE_LIMIT - 10) + secret + "b" * 100 + "\nnext line\n"
    lines = _lines(redactor, text)
    joined = "\n".join(message for _, message in lines)
    assert "S3CRET" not in joined
    assert "zzzz" not in joined
    assert lines[-1] == ("info", "next line")
    assert guard >= len(secret)


def test_overlong_line_arriving_in_chunks_is_bounded_and_resumes() -> None:
    redactor = Redactor([SECRET])
    assembler = LineAssembler(guard=redactor.max_secret_length)
    out: list[str] = []
    for _ in range(50):
        out += assembler.feed("y" * 1000)
    out += assembler.feed("\nafter\n")
    out += assembler.flush()
    assert out[-1] == "after"
    assert all(len(line) <= RAW_LINE_LIMIT + 1 for line in out)


def test_an_empty_secret_is_never_masked() -> None:
    redactor = Redactor(["", SECRET])
    assert redactor.sanitize("INFO: plain text") == ("info", "plain text")


def test_a_redactor_without_any_secret_changes_nothing() -> None:
    redactor = Redactor([""])
    assert redactor.max_secret_length == 0
    assert redactor.sanitize("INFO: plain text") == ("info", "plain text")
