"""Masking of secrets in the lines of a search (R7.1)."""

from urllib.parse import quote, quote_plus

from app.redaction import MASK, MAX_LINE_LENGTH, Redactor

SECRET = "MDP-FICTIF"


def test_known_secret_is_masked_anywhere_in_a_line() -> None:
    assert Redactor([SECRET]).clean(f"value={SECRET}!") == f"value={MASK}!"


def test_every_secret_is_masked() -> None:
    redactor = Redactor(["alpha-fictif", "beta-fictif", "gamma-fictif"])
    assert redactor.clean("alpha-fictif beta-fictif gamma-fictif") == f"{MASK} {MASK} {MASK}"


def test_url_encoded_variants_are_masked() -> None:
    secret = "p@ss w/rd:fictif&x"
    redactor = Redactor([secret])
    for variant in (quote(secret, safe=""), quote(secret, safe="/"), quote_plus(secret)):
        result = redactor.clean(f"url?x={variant}&y=1")
        assert variant not in result
        assert MASK in result


def test_lowercase_percent_encoding_is_masked() -> None:
    secret = "a/b@c"
    result = Redactor([secret]).clean("x=" + quote(secret, safe="").lower())
    assert "a%2fb%40c" not in result


def test_ansi_sequences_are_stripped() -> None:
    assert Redactor([]).clean("\x1b[31mERROR:\x1b[0m boom") == "ERROR: boom"


def test_secret_split_by_ansi_codes_is_still_masked() -> None:
    assert Redactor([SECRET]).clean("MDP-\x1b[1mFICTIF\x1b[0m") == MASK


def test_control_characters_are_removed() -> None:
    assert Redactor([]).clean("a\x00b\x07c\x7fd‮e") == "abcde"


def test_long_lines_are_capped_after_redaction() -> None:
    line = "x" * (MAX_LINE_LENGTH - 3) + SECRET
    result = Redactor([SECRET]).clean(line)
    assert len(result) <= MAX_LINE_LENGTH
    assert "MDP" not in result
    assert "FICTIF" not in result


def test_overlapping_secrets_leave_no_leftover() -> None:
    redactor = Redactor(["user", "user-password-fictif"])
    assert redactor.clean("x user-password-fictif y") == f"x {MASK} y"


def test_an_empty_secret_is_never_masked() -> None:
    assert Redactor(["", SECRET]).clean("plain text") == "plain text"


def test_a_redactor_without_any_secret_changes_nothing() -> None:
    assert Redactor([""]).clean("plain text") == "plain text"
