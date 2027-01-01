"""Unit tests of the NZB files provided by the user (ADR 0018, R22). All data is fictional."""

import base64
import zlib

import pytest

from app.nzb_upload import (
    MAX_UPLOAD_NZB_BYTES,
    NzbUploadError,
    clean_filename,
    decode_nzb,
    guess_target,
    inspect_nzb,
    pack_nzb,
    split_filename,
    unpack_nzb,
)
from app.settings_models import AppSettings
from tests.conftest import sample_nzb

SETTINGS = AppSettings()


def nzb(meta: str = "") -> bytes:
    return sample_nzb(meta=meta).encode()


def code_of(call: object) -> str:
    assert callable(call)
    with pytest.raises(NzbUploadError) as caught:
        call()
    return caught.value.code


# --- decoding --------------------------------------------------------------------------------


def test_a_base64_nzb_is_decoded() -> None:
    assert decode_nzb(base64.b64encode(b"<nzb/>").decode()) == b"<nzb/>"


def test_a_malformed_base64_value_is_refused() -> None:
    assert code_of(lambda: decode_nzb("not base64 !")) == "nzb_invalid"


def test_an_empty_file_is_refused() -> None:
    assert code_of(lambda: decode_nzb("")) == "nzb_invalid"


def test_a_file_over_16_mib_is_refused() -> None:
    encoded = base64.b64encode(b"a" * (MAX_UPLOAD_NZB_BYTES + 1)).decode()
    assert code_of(lambda: decode_nzb(encoded)) == "nzb_too_large"


# --- file name -------------------------------------------------------------------------------


def test_the_file_name_loses_its_folders_and_control_characters() -> None:
    assert clean_filename("C:\\dl\\Serie\tFictive.nzb") == "Serie Fictive.nzb"


def test_the_nzb_suffix_is_dropped_from_the_release() -> None:
    assert split_filename("Film.Fictif.2024.NZB") == ("Film.Fictif.2024", None)


def test_a_password_between_double_braces_is_read_from_the_file_name() -> None:
    assert split_filename("Film.Fictif.2024{{mdp-fictif}}.nzb") == (
        "Film.Fictif.2024",
        "mdp-fictif",
    )


def test_no_file_name_gives_nothing() -> None:
    assert split_filename(None) == (None, None)


# --- category guess --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "release", ["Serie.Fictive.S01E02.1080p", "Serie.Fictive.S02.FRENCH", "Serie Fictive 1x02"]
)
def test_a_season_or_episode_marker_guesses_sonarr(release: str) -> None:
    assert guess_target(release) == "sonarr"


def test_a_year_guesses_radarr() -> None:
    assert guess_target("Film.Fictif.2024.MULTi.1080p") == "radarr"


def test_a_series_marker_wins_over_a_year() -> None:
    assert guess_target("Serie.Fictive.2024.S01E01") == "sonarr"


def test_a_name_without_marker_guesses_nothing() -> None:
    assert guess_target("Archive.Fictive") == "none"


# --- prefill ---------------------------------------------------------------------------------


def test_the_release_is_the_nzb_name_first() -> None:
    found = inspect_nzb(nzb('<meta type="name">Nom.Fictif</meta>'), "Autre.nzb", SETTINGS)
    assert found.release == "Nom.Fictif"


def test_the_nzb_title_is_a_name_too() -> None:
    assert (
        inspect_nzb(nzb('<meta type="title">T.Fictif</meta>'), None, SETTINGS).release == "T.Fictif"
    )


def test_without_name_the_release_is_the_file_name() -> None:
    assert inspect_nzb(nzb(), "Film.Fictif.2024.nzb", SETTINGS).release == "Film.Fictif.2024"


def test_without_name_nor_file_name_the_release_is_the_largest_file_subject() -> None:
    assert inspect_nzb(nzb(), None, SETTINGS).release == '[1/2] - "video.mkv" yEnc (1/2)'


def test_the_password_comes_from_the_nzb_first() -> None:
    found = inspect_nzb(nzb('<meta type="password">mdp-meta</meta>'), "X{{mdp-nom}}.nzb", SETTINGS)
    assert (found.password, found.warnings) == ("mdp-meta", ("nzb_password_from_meta",))


def test_without_nzb_password_it_comes_from_the_file_name() -> None:
    found = inspect_nzb(nzb(), "Film.Fictif.2024{{mdp-nom}}.nzb", SETTINGS)
    assert (found.password, found.warnings[0]) == ("mdp-nom", "nzb_password_from_filename")


def test_an_unusable_nzb_password_falls_back_on_the_file_name_with_a_warning() -> None:
    long_password = "x" * 301
    found = inspect_nzb(
        nzb(f'<meta type="password">{long_password}</meta>'), "X{{mdp-nom}}.nzb", SETTINGS
    )
    assert found.password == "mdp-nom"
    assert found.warnings[:2] == ("nzb_password_invalid", "nzb_password_from_filename")


def test_no_password_gives_none() -> None:
    assert inspect_nzb(nzb(), "Archive.nzb", SETTINGS).password is None


def test_the_nzb_category_goes_through_the_category_rules() -> None:
    found = inspect_nzb(nzb('<meta type="category">Films HD</meta>'), "X.nzb", SETTINGS)
    assert (found.category_target, found.target_source, found.nzbget_category) == (
        "radarr",
        "meta",
        "movies",
    )


def test_an_unknown_nzb_category_falls_back_on_the_guess() -> None:
    found = inspect_nzb(nzb('<meta type="category">Divers</meta>'), "Serie.S01E02.nzb", SETTINGS)
    assert (found.category_target, found.target_source) == ("sonarr", "guess")
    assert found.category_label == "Divers"


def test_a_guessed_category_is_flagged() -> None:
    assert "nzb_category_guessed" in inspect_nzb(nzb(), "Serie.S01E02.nzb", SETTINGS).warnings


def test_without_category_nor_guess_the_target_is_none() -> None:
    found = inspect_nzb(nzb(), "Archive.nzb", SETTINGS)
    assert (found.category_target, found.target_source, found.nzbget_category) == (
        "none",
        "none",
        None,
    )


def test_the_summary_counts_the_files_and_groups() -> None:
    summary = inspect_nzb(nzb(), None, SETTINGS).summary
    assert (summary.file_count, summary.total_bytes) == (2, 751000)
    assert summary.groups == ("alt.binaries.example", "alt.binaries.example.series")


def test_the_fingerprint_is_the_sha256_of_the_file() -> None:
    content = nzb()
    assert len(inspect_nzb(content, None, SETTINGS).sha256) == 64
    assert inspect_nzb(content, None, SETTINGS).sha256 == inspect_nzb(content, "x", SETTINGS).sha256


def test_a_document_that_is_not_an_nzb_is_refused() -> None:
    assert code_of(lambda: inspect_nzb(b"<html></html>", None, SETTINGS)) == "nzb_invalid"


def test_a_doctype_with_an_entity_is_refused() -> None:
    hostile = b'<?xml version="1.0"?><!DOCTYPE nzb [<!ENTITY x "y">]><nzb>&x;</nzb>'
    assert code_of(lambda: inspect_nzb(hostile, None, SETTINGS)) == "nzb_forbidden_xml"


# --- storage form ----------------------------------------------------------------------------


def test_a_packed_nzb_unpacks_to_the_same_bytes() -> None:
    content = nzb()
    assert unpack_nzb(pack_nzb(content)) == content


def test_a_stored_nzb_that_expands_beyond_the_cap_is_refused() -> None:
    bomb = zlib.compress(b"a" * (MAX_UPLOAD_NZB_BYTES + 10))
    assert code_of(lambda: unpack_nzb(bomb)) == "nzb_invalid"
