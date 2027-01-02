"""The NZB written for a found post (R26.10): valid for Monkarr's own NZB checks."""

import xml.etree.ElementTree as ET

from app.nzb_summary import NZB_NAMESPACE, read_head, summarize_nzb
from app.usenet.nzb_writer import build_nzb, nzb_file_name
from app.usenet.post_assembly import Overview, PostAssembler


def post_with_overviews(files: int = 2, segments: int = 3, poster: str = "who@x"):  # type: ignore[no-untyped-def]
    assembler = PostAssembler()
    number = 100
    for file in range(1, files + 1):
        for segment in range(segments, 0, -1):  # out of order
            hit = assembler.add(
                number,
                f'Head [{file}/{files}] - "f{file}.rar" yEnc ({segment}/{segments})',
            )
            assert hit is not None
            hit.overview = Overview(
                f"id-{file}-{segment}@x", poster, 1_800_000_000 + number, 1000 + segment
            )
            number += 1
    return assembler.posts()[0]


def parse(content: bytes) -> ET.Element:
    return ET.fromstring(content.split(b"\n", 2)[2])  # noqa: S314 - our own document, DOCTYPE cut


def test_the_nzb_passes_the_summary_and_reports_its_counters() -> None:
    content = build_nzb(post_with_overviews(), group="alt.test", title="Release", password=None)
    summary = summarize_nzb(content)
    assert (summary.file_count, summary.segment_count) == (2, 6)
    assert summary.groups == ("alt.test",)
    assert summary.posters == ("who@x",)
    assert summary.total_bytes == 2 * (1001 + 1002 + 1003)


def test_the_head_carries_the_release_as_title_and_the_password_only_when_given() -> None:
    post = post_with_overviews()
    with_password = read_head(build_nzb(post, group="g", title="My.Release", password="s3cret"))
    assert (with_password.name, with_password.password) == ("My.Release", "s3cret")
    without = read_head(build_nzb(post, group="g", title="My.Release", password=None))
    assert without.password is None


def test_segments_are_sorted_by_number_and_files_by_file_number() -> None:
    root = parse(build_nzb(post_with_overviews(), group="g", title="T", password=None))
    files = root.findall(f"{{{NZB_NAMESPACE}}}file")
    assert [file.get("subject", "").split('"')[1] for file in files] == ["f1.rar", "f2.rar"]
    numbers = [
        int(segment.get("number", "0")) for segment in files[0].iter(f"{{{NZB_NAMESPACE}}}segment")
    ]
    assert numbers == [1, 2, 3]


def test_a_file_has_the_poster_the_newest_date_and_the_subject_of_its_first_segment() -> None:
    root = parse(build_nzb(post_with_overviews(), group="g", title="T", password=None))
    first = root.findall(f"{{{NZB_NAMESPACE}}}file")[0]
    assert first.get("poster") == "who@x"
    assert first.get("date") == str(1_800_000_000 + 102)  # newest of articles 100..102
    assert "(1/3)" in first.get("subject", "")


def test_message_ids_are_written_without_angle_brackets() -> None:
    root = parse(build_nzb(post_with_overviews(), group="g", title="T", password=None))
    segment = next(root.iter(f"{{{NZB_NAMESPACE}}}segment"))
    assert segment.text is not None
    assert "<" not in segment.text


def test_untrusted_text_is_escaped_and_forbidden_characters_are_dropped() -> None:
    post = post_with_overviews(files=1, segments=1, poster='Bad <b>&"x\x00y@x')
    content = build_nzb(post, group="g", title='T & "quote" <tag>', password="p&<>")
    summarize_nzb(content)  # still a valid document
    head = read_head(content)
    assert head.name == 'T & "quote" <tag>'
    assert head.password == "p&<>"
    assert b"\x00" not in content


def test_a_segment_without_overview_is_left_out() -> None:
    post = post_with_overviews(files=1, segments=3)
    post.files["f1.rar"].segments[2].overview = None
    summary = summarize_nzb(build_nzb(post, group="g", title="T", password=None))
    assert summary.segment_count == 2


def test_the_file_name_keeps_only_safe_characters() -> None:
    assert nzb_file_name("My.Release (2026) [x]") == "My.Release (2026) [x].nzb"
    assert nzb_file_name("../../etc/passwd") == "_.._etc_passwd.nzb"
    assert nzb_file_name(" .. ") == "release.nzb"
