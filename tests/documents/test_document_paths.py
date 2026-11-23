"""The shared input checks: a non-empty text, and a file name on each platform's path flavour."""

from pathlib import PurePath, PurePosixPath, PureWindowsPath

import pytest

from greenrobin_stocks._documents import _paths
from greenrobin_stocks._documents._account_documents.files import pdf_file
from greenrobin_stocks._documents._export.files import csv_name
from greenrobin_stocks._documents._paths import check_inside, check_text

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
    monkeypatch.setattr(_paths, "_SEPARATORS", ("\\", "/"))

    with pytest.raises(ValueError, match=r"^name must end in a file name, not a separator$"):
        pdf_file("name", "2026\\")
    with pytest.raises(ValueError, match=r"^file_name must end in a file name, not a separator$"):
        csv_name("stock", "reports\\", 0.0)
