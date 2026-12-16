"""The shared input checks and the target probe.

The checks: a non-empty text, a directory, and a file name on each platform's path flavour. The
probe: what a save finds at its target, a regular file's mode or a refusal, without blocking.
"""

import errno
import os
import re
import stat
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

import pytest

from greenrobin_stocks._documents._account_documents.files import pdf_file
from greenrobin_stocks._inputs import path_input
from greenrobin_stocks._inputs.path_input import check_directory, check_inside
from greenrobin_stocks._inputs.text_input import check_text
from greenrobin_stocks._order_export.files import csv_name
from tests.documents.fifos import call_within, fifos
from tests.support import posix_only

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("value", ["Tech", " My List ", "x"])
def test_the_text_check_passes_a_text_through_unchanged(value: str):
    assert check_text("name", value) is value


@pytest.mark.parametrize(
    "value", [None, 1, b"Tech", ["Tech"]], ids=["none", "int", "bytes", "list"]
)
def test_the_text_check_refuses_a_non_string(value: object):
    with pytest.raises(TypeError, match=rf"^new_name must be a str, not {type(value).__name__}$"):
        check_text("new_name", value)


def test_the_text_check_refuses_an_empty_text():
    with pytest.raises(ValueError, match=r"^name must not be empty$"):
        check_text("name", "")


@pytest.mark.parametrize(
    "name",
    [
        PurePosixPath("out.pdf"),
        PurePosixPath("2026/out.pdf"),
        PurePosixPath("..\\..\\out.pdf"),
        PurePosixPath("...pdf"),
        PureWindowsPath("out.pdf"),
        PureWindowsPath("2026\\out.pdf"),
    ],
    ids=[
        "posix-name",
        "posix-folder",
        "posix-backslashes",
        "posix-dots",
        "windows-name",
        "windows-folder",
    ],
)
def test_a_name_inside_the_directory_passes(name: PurePath):
    check_inside("name", name)


@pytest.mark.parametrize(
    "name",
    [
        PurePosixPath("/srv/out.pdf"),
        PurePosixPath("../out.pdf"),
        PurePosixPath("2026/../../out.pdf"),
        PureWindowsPath("..\\..\\out.pdf"),
        PureWindowsPath("C:out.pdf"),
        PureWindowsPath("C:\\out.pdf"),
        PureWindowsPath("\\out.pdf"),
        PureWindowsPath("\\\\server\\share\\out.pdf"),
    ],
    ids=[
        "posix-absolute",
        "posix-parent",
        "posix-climbs-back-out",
        "windows-backslash-parents",
        "windows-drive-relative",
        "windows-absolute",
        "windows-rooted",
        "windows-share",
    ],
)
def test_a_name_leaving_the_directory_raises_without_echoing_it(name: PurePath):
    with pytest.raises(ValueError, match=r"^name must name a file inside the directory") as raised:
        check_inside("name", name)

    assert "out.pdf" not in str(raised.value)


# Windows's separators, patched in so that the refusal of a name ending in a backslash runs
# on every platform.
def test_a_name_ending_in_a_windows_separator_raises(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(path_input, "_SEPARATORS", ("\\", "/"))

    with pytest.raises(ValueError, match=r"^name must end in a file name, not a separator$"):
        pdf_file("name", "2026\\")
    with pytest.raises(ValueError, match=r"^file_name must end in a file name, not a separator$"):
        csv_name("stock", "reports\\", 0.0)


# The same separators: a name whose last part, after a backslash, is "." names no file.
def test_a_name_ending_in_a_windows_dot_part_raises(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(path_input, "_SEPARATORS", ("\\", "/"))

    with pytest.raises(ValueError, match=r"^file_name must end in a file name: "):
        pdf_file("file_name", "x\\.")
    with pytest.raises(ValueError, match=r"^file_name must end in a file name: "):
        csv_name("stock", "x\\.", 0.0)


# A NUL character can't be in a path: refused by the check, naming the parameter, not the value


def test_a_directory_holding_a_nul_raises_without_echoing_it():
    with pytest.raises(ValueError, match=r"^dir_path must not hold a NUL character$") as raised:
        check_directory("dir_path", "a\0b")

    assert "a\0b" not in str(raised.value)


@pytest.mark.parametrize("form", [str, Path], ids=["str", "Path"])
def test_a_directory_path_holding_a_nul_raises(form: type):
    with pytest.raises(ValueError, match=r"^dir_path must not hold a NUL character$"):
        check_directory("dir_path", form("a\0b"))


def test_a_pdf_name_holding_a_nul_raises_without_echoing_it():
    with pytest.raises(ValueError, match=r"^file_name must not hold a NUL character$") as raised:
        pdf_file("file_name", "x\0y")

    assert "x\0y" not in str(raised.value)


def test_a_csv_name_holding_a_nul_raises_without_echoing_it():
    with pytest.raises(ValueError, match=r"^file_name must not hold a NUL character$") as raised:
        csv_name("stock", "x\0y", 0.0)

    assert "x\0y" not in str(raised.value)


# A name whose last part is empty, "." or ".." names no file


class TextPath:
    """An ``os.PathLike`` whose path is the text it is given."""

    def __init__(self, path: str) -> None:
        self._path = path

    def __fspath__(self) -> str:
        return self._path


NO_FILE_NAMES = [
    pytest.param(".", id="dot"),
    pytest.param("..", id="dot-dot"),
    pytest.param("a/..", id="folder-then-dot-dot"),
    pytest.param("x/.", id="folder-then-dot"),
    pytest.param("./x/.", id="dot-folder-then-dot"),
]


@pytest.mark.parametrize("name", NO_FILE_NAMES)
def test_a_pdf_name_ending_in_no_file_name_raises(name: str):
    with pytest.raises(ValueError, match=r"^file_name must end in a file name: "):
        pdf_file("file_name", name)


@pytest.mark.parametrize("name", [*NO_FILE_NAMES, pytest.param(TextPath(""), id="empty-path")])
def test_a_csv_name_ending_in_no_file_name_raises(name: str | os.PathLike[str]):
    with pytest.raises(ValueError, match=r"^file_name must end in a file name: "):
        csv_name("stock", name, 0.0)


@pytest.mark.parametrize("name", ["...", "a..b", "x."], ids=["dots", "inner-dots", "dot-end"])
def test_a_name_with_dots_in_its_last_part_passes(name: str):
    assert pdf_file("file_name", name) == Path(f"{name}.pdf")


# The target probe: a regular file's mode, None for no file, a refusal for anything else


def test_the_probe_returns_a_regular_files_mode(tmp_path: Path):
    target = tmp_path / "out.csv"
    target.write_bytes(b"kept")
    target.chmod(0o640)

    found = path_input.existing_file_mode(target)

    assert found == stat.S_IMODE(target.stat().st_mode)
    assert target.read_bytes() == b"kept"


def test_the_probe_returns_none_for_a_missing_file_in_a_folder(tmp_path: Path):
    assert path_input.existing_file_mode(tmp_path / "out.csv") is None
    assert list(tmp_path.iterdir()) == []


def test_the_probe_raises_for_a_missing_folder(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        path_input.existing_file_mode(tmp_path / "gone" / "out.csv")


@posix_only("POSIX symlinks")
def test_the_probe_returns_none_for_a_dangling_symlink(tmp_path: Path):
    link = tmp_path / "out.csv"
    link.symlink_to(tmp_path / "real.csv")

    assert path_input.existing_file_mode(link) is None
    assert link.is_symlink()


def test_the_probe_raises_is_a_directory_for_a_directory(tmp_path: Path):
    target = tmp_path / "out.csv"
    target.mkdir()

    with pytest.raises(IsADirectoryError) as raised:
        path_input.existing_file_mode(target)

    assert raised.value.filename == str(target)


@fifos
def test_the_probe_refuses_a_fifo_without_blocking_or_naming_it(tmp_path: Path):
    target = tmp_path / "out.csv"
    os.mkfifo(target)

    with pytest.raises(OSError, match=r"^the file to replace isn't a regular file") as raised:
        call_within(target, lambda: path_input.existing_file_mode(target))

    assert str(tmp_path) not in str(raised.value)
    assert stat.S_ISFIFO(target.stat().st_mode)


def regular_stat_for(monkeypatch: pytest.MonkeyPatch, target: Path, regular: Path) -> None:
    """Make ``os.stat`` of ``target`` answer as ``regular``: a FIFO swapped in after the stat."""
    real_stat = os.stat

    def swapped(path: str | os.PathLike[str], *args: object, **kwargs: object) -> os.stat_result:
        if os.fspath(path) == os.fspath(target):
            return real_stat(regular)
        return real_stat(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "stat", swapped)


@fifos
def test_the_probe_doesnt_block_on_a_fifo_swapped_in_after_its_stat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target, regular = tmp_path / "out.csv", tmp_path / "regular.csv"
    regular.write_bytes(b"")
    os.mkfifo(target)
    regular_stat_for(monkeypatch, target, regular)

    # With no reader, a non-blocking open of a FIFO for writing raises at once.
    with pytest.raises(OSError, match=re.escape(os.strerror(errno.ENXIO))) as raised:
        call_within(target, lambda: path_input.existing_file_mode(target))

    assert raised.value.errno == errno.ENXIO


@fifos
def test_the_probe_refuses_a_fifo_with_a_reader_swapped_in_after_its_stat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    target, regular = tmp_path / "out.csv", tmp_path / "regular.csv"
    regular.write_bytes(b"")
    os.mkfifo(target)
    reader = os.open(target, os.O_RDONLY | os.O_NONBLOCK)
    regular_stat_for(monkeypatch, target, regular)

    try:
        with pytest.raises(OSError, match=r"^the file to replace isn't a regular file"):
            call_within(target, lambda: path_input.existing_file_mode(target))
    finally:
        os.close(reader)
