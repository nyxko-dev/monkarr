"""NZB parsing: summary values, hostile documents, meta password never exposed."""

from datetime import UTC, datetime

import pytest

from app.nzb_file import MAX_NZB_BYTES
from app.nzb_summary import CANONICAL_DOCTYPE, NzbParseError, summarize_nzb
from tests.conftest import sample_nzb

PASSWORD = "MDP-META-FICTIF"


def _summary(text: str):  # type: ignore[no-untyped-def]
    return summarize_nzb(text.replace("@@PASSWORD@@", PASSWORD).encode())


def _code(content: bytes) -> str:
    with pytest.raises(NzbParseError) as error:
        summarize_nzb(content)
    return error.value.code


def test_counters_are_summed() -> None:
    summary = _summary(sample_nzb())
    assert (summary.file_count, summary.segment_count, summary.total_bytes) == (2, 3, 751_000)


def test_groups_are_deduplicated_and_ordered() -> None:
    assert _summary(sample_nzb()).groups == ("alt.binaries.example", "alt.binaries.example.series")


def test_posters_are_deduplicated_in_order() -> None:
    summary = _summary(sample_nzb())
    assert summary.posters == ("poster-a@example.invalid", "poster-b@example.invalid")


def test_posters_are_capped_at_five() -> None:
    files = "".join(
        f'<file poster="p{i}@example.invalid" date="1" subject="s">'
        '<segments><segment bytes="1" number="1">m</segment></segments></file>'
        for i in range(8)
    )
    assert len(_summary(sample_nzb(files=files)).posters) == 5


def test_posted_at_is_the_oldest_file_date_in_utc() -> None:
    assert _summary(sample_nzb()).posted_at == datetime.fromtimestamp(1767990000, UTC)


def test_posted_at_is_none_without_dates() -> None:
    files = (
        '<file subject="s"><segments><segment bytes="1" number="1">m</segment></segments></file>'
    )
    assert _summary(sample_nzb(files=files)).posted_at is None


def test_largest_file_subject_is_the_one_with_the_most_bytes() -> None:
    assert _summary(sample_nzb()).largest_file_subject == '[1/2] - "video.mkv" yEnc (1/2)'


def test_largest_file_subject_is_truncated_to_300_characters() -> None:
    files = (
        f'<file poster="p" date="1" subject="{"x" * 500}">'
        '<segments><segment bytes="1" number="1">m</segment></segments></file>'
    )
    assert len(_summary(sample_nzb(files=files)).largest_file_subject or "") == 300


def test_control_characters_are_removed_from_text() -> None:
    files = (
        '<file poster="p" date="1" subject="a&#10;b&#9;c">'
        '<segments><segment bytes="1" number="1">m</segment></segments></file>'
    )
    assert _summary(sample_nzb(files=files)).largest_file_subject == "a b c"


def test_par2_is_detected_from_a_subject() -> None:
    assert _summary(sample_nzb()).has_par2 is True


def test_no_par2_when_no_subject_mentions_it() -> None:
    files = (
        '<file poster="p" date="1" subject="video.mkv">'
        '<segments><segment bytes="1" number="1">m</segment></segments></file>'
    )
    assert _summary(sample_nzb(files=files)).has_par2 is False


def test_the_meta_password_value_is_never_in_the_summary() -> None:
    assert PASSWORD not in repr(_summary(sample_nzb()))


def test_the_namespace_is_optional() -> None:
    assert _summary(sample_nzb(namespace=None)).file_count == 2


def test_the_standard_namespace_is_accepted() -> None:
    assert _summary(sample_nzb()).file_count == 2


def test_a_foreign_namespace_is_refused() -> None:
    assert _code(sample_nzb(namespace="http://other.invalid/ns").encode()) == "nzb_invalid"


def test_the_standard_nzb_doctype_written_by_the_binary_is_accepted() -> None:
    assert CANONICAL_DOCTYPE.decode() in sample_nzb()
    assert _summary(sample_nzb()).file_count == 2


def test_a_document_without_doctype_is_accepted() -> None:
    assert _summary(sample_nzb(doctype=None)).file_count == 2


def test_another_doctype_is_refused() -> None:
    doctype = '<!DOCTYPE nzb SYSTEM "http://attacker.invalid/x.dtd">'
    assert _code(sample_nzb(doctype=doctype).encode()) == "nzb_forbidden_xml"


def test_a_doctype_with_an_internal_subset_is_refused() -> None:
    doctype = '<!DOCTYPE nzb [<!ENTITY a "aaaa">]>'
    assert _code(sample_nzb(doctype=doctype).encode()) == "nzb_forbidden_xml"


def test_an_entity_declaration_is_refused_even_after_the_standard_doctype() -> None:
    text = sample_nzb().replace("<nzb", '<!ENTITY a "x"><nzb', 1)
    assert _code(text.encode()) == "nzb_forbidden_xml"


def test_a_second_doctype_is_refused_even_after_the_standard_one() -> None:
    text = sample_nzb().replace("<nzb", "<!DOCTYPE nzb><nzb", 1)
    assert _code(text.encode()) == "nzb_forbidden_xml"


def test_a_lowercase_doctype_is_refused() -> None:
    assert _code(sample_nzb(doctype="<!doctype nzb>").encode()) == "nzb_forbidden_xml"


def test_utf16_cannot_hide_a_doctype() -> None:
    text = sample_nzb(doctype='<!DOCTYPE nzb [<!ENTITY a "x">]>')
    assert _code(text.encode("utf-16")) == "nzb_invalid"


def test_billion_laughs_is_refused_before_any_expansion() -> None:
    bomb = (
        '<?xml version="1.0"?><!DOCTYPE nzb [<!ENTITY a "aaaaaaaaaa">'
        '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]><nzb>&b;&b;</nzb>'
    )
    assert _code(bomb.encode()) == "nzb_forbidden_xml"


def test_malformed_xml_is_refused() -> None:
    assert _code(b"<nzb><file></nzb>") == "nzb_invalid"


def test_empty_content_is_refused() -> None:
    assert _code(b"") == "nzb_invalid"


def test_a_non_nzb_root_is_refused() -> None:
    assert _code(b"<html><file/></html>") == "nzb_invalid"


def test_an_nzb_without_file_is_refused() -> None:
    assert _code(sample_nzb(files="").encode()) == "nzb_invalid"


def test_a_non_numeric_segment_size_is_refused() -> None:
    files = (
        '<file subject="s"><segments><segment bytes="abc" number="1">m</segment></segments></file>'
    )
    assert _code(sample_nzb(files=files).encode()) == "nzb_invalid"


def test_an_oversized_document_is_refused() -> None:
    assert _code(b" " * (MAX_NZB_BYTES + 1)) == "nzb_too_large"


def test_error_messages_do_not_echo_the_content() -> None:
    with pytest.raises(NzbParseError) as error:
        summarize_nzb(b"<nzb>SECRET-CONTENT")
    assert "SECRET-CONTENT" not in error.value.message
