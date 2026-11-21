"""The file-name check both disk writers run, on each platform's path flavour."""

from pathlib import PurePath, PurePosixPath, PureWindowsPath

import pytest

from greenrobin_stocks._documents._paths import check_inside

pytestmark = pytest.mark.unit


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
