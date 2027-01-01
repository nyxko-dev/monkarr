"""Safe retrieval of the single NZB saved by the binary."""

import os
from pathlib import Path

import pytest

from app import nzb_file
from app.nzb_file import MAX_NZB_BYTES, NzbFileError, read_single_nzb


def test_the_single_nzb_is_returned_and_deleted(tmp_path: Path) -> None:
    (tmp_path / "Release.nzb").write_bytes(b"<nzb/>")
    result = read_single_nzb(tmp_path)
    assert (result.file_name, result.content) == ("Release.nzb", b"<nzb/>")
    assert list(tmp_path.iterdir()) == []


def test_the_extension_is_matched_case_insensitively(tmp_path: Path) -> None:
    (tmp_path / "Release.NZB").write_bytes(b"x")
    assert read_single_nzb(tmp_path).file_name == "Release.NZB"


def test_no_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(NzbFileError) as error:
        read_single_nzb(tmp_path)
    assert error.value.code == "nzb_missing"


def test_other_files_are_not_nzbs(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_bytes(b"x")
    with pytest.raises(NzbFileError) as error:
        read_single_nzb(tmp_path)
    assert error.value.code == "nzb_missing"


def test_a_missing_directory_is_a_missing_nzb(tmp_path: Path) -> None:
    with pytest.raises(NzbFileError) as error:
        read_single_nzb(tmp_path / "absent")
    assert error.value.code == "nzb_missing"


def test_two_files_are_refused(tmp_path: Path) -> None:
    (tmp_path / "a.nzb").write_bytes(b"x")
    (tmp_path / "b.nzb").write_bytes(b"x")
    with pytest.raises(NzbFileError) as error:
        read_single_nzb(tmp_path)
    assert error.value.code == "nzb_multiple"


def test_a_symlink_is_refused_and_its_target_is_left_alone(tmp_path: Path) -> None:
    target = tmp_path / "outside.txt"
    target.write_bytes(b"secret")
    folder = tmp_path / "nzb"
    folder.mkdir()
    os.symlink(target, folder / "x.nzb")
    with pytest.raises(NzbFileError) as error:
        read_single_nzb(folder)
    assert error.value.code == "nzb_unsafe"
    assert target.read_bytes() == b"secret"
    assert list(folder.iterdir()) == []


def test_a_directory_named_like_an_nzb_is_refused(tmp_path: Path) -> None:
    (tmp_path / "x.nzb").mkdir()
    with pytest.raises(NzbFileError) as error:
        read_single_nzb(tmp_path)
    assert error.value.code == "nzb_unsafe"


def test_a_fifo_is_refused_without_blocking(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "x.nzb")
    with pytest.raises(NzbFileError) as error:
        read_single_nzb(tmp_path)
    assert error.value.code == "nzb_unsafe"


def test_an_oversized_file_is_refused_and_deleted(tmp_path: Path) -> None:
    with open(tmp_path / "x.nzb", "wb") as big:
        big.truncate(MAX_NZB_BYTES + 1)  # sparse
    with pytest.raises(NzbFileError) as error:
        read_single_nzb(tmp_path)
    assert error.value.code == "nzb_too_large"
    assert list(tmp_path.iterdir()) == []


def test_the_size_is_also_enforced_while_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file that grows between the stat and the read cannot exceed the cap."""
    monkeypatch.setattr(nzb_file, "MAX_NZB_BYTES", 10)
    (tmp_path / "x.nzb").write_bytes(b"x" * 11)
    monkeypatch.setattr(Path, "lstat", lambda self: os.stat_result((0o100644, *[0] * 9)))
    with pytest.raises(NzbFileError) as error:
        read_single_nzb(tmp_path)
    assert error.value.code == "nzb_too_large"


def test_error_messages_never_contain_the_file_name(tmp_path: Path) -> None:
    (tmp_path / "SECRET-NAME-a.nzb").write_bytes(b"x")
    (tmp_path / "SECRET-NAME-b.nzb").write_bytes(b"x")
    with pytest.raises(NzbFileError) as error:
        read_single_nzb(tmp_path)
    assert "SECRET-NAME" not in error.value.message


def test_repr_hides_the_content(tmp_path: Path) -> None:
    (tmp_path / "x.nzb").write_bytes(b"CONTENT-FICTIF")
    assert "CONTENT-FICTIF" not in repr(read_single_nzb(tmp_path))
