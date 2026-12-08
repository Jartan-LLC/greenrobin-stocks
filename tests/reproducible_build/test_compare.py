"""The comparator on made-up build outputs: every difference named, in a stable order.

Each test writes two output directories under ``tmp_path`` with the factories in this
package's conftest, differing in one known way, and reads ``compare_builds``'s lines.
"""

import dataclasses
from pathlib import Path

import pytest

from tests.reproducible_build.compare import compare_builds
from tests.reproducible_build.conftest import (
    DEFAULT_MEMBERS,
    EPOCH_1980,
    SDIST,
    WHEEL,
    Member,
    write_build,
    write_sdist,
    write_wheel,
)

pytestmark = pytest.mark.unit

CORE = "demo/core.py"
CHANGED = (DEFAULT_MEMBERS[0], dataclasses.replace(DEFAULT_MEMBERS[1], data=b"VALUE = 2\n"))
SHIFTED = (DEFAULT_MEMBERS[0], dataclasses.replace(DEFAULT_MEMBERS[1], mtime=EPOCH_1980 + 86400))
WIDER = (DEFAULT_MEMBERS[0], dataclasses.replace(DEFAULT_MEMBERS[1], mode=0o664))
EXTRA = (*DEFAULT_MEMBERS, Member("demo/extra.py"))


def dirs(tmp_path: Path) -> tuple[Path, Path]:
    return tmp_path / "first", tmp_path / "second"


def test_identical_builds_give_no_line(tmp_path: Path) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    write_build(second)

    assert compare_builds(first, second) == []


def test_uv_gitignore_marker_is_not_an_artifact(tmp_path: Path) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    write_build(second)
    (first / ".gitignore").write_text("*")

    assert compare_builds(first, second) == []


@pytest.mark.parametrize(
    ("artifact", "wheel", "sdist"),
    [(WHEEL, CHANGED, DEFAULT_MEMBERS), (SDIST, DEFAULT_MEMBERS, CHANGED)],
)
def test_different_contents_name_the_artifact_and_the_path(
    tmp_path: Path, artifact: str, wheel: tuple[Member, ...], sdist: tuple[Member, ...]
) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    write_build(second, wheel=wheel, sdist=sdist)

    assert compare_builds(first, second) == [f"{artifact}: {CORE} has different contents"]


@pytest.mark.parametrize(
    ("first_members", "second_members", "build"),
    [(EXTRA, DEFAULT_MEMBERS, "first build"), (DEFAULT_MEMBERS, EXTRA, "second build")],
)
def test_a_lone_path_names_the_build_that_has_it(
    tmp_path: Path,
    first_members: tuple[Member, ...],
    second_members: tuple[Member, ...],
    build: str,
) -> None:
    first, second = dirs(tmp_path)
    write_build(first, sdist=first_members)
    write_build(second, sdist=second_members)

    assert compare_builds(first, second) == [f"{SDIST}: demo/extra.py is only in the {build}"]


def test_zip_time_and_permissions_name_the_field_and_both_values(tmp_path: Path) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    write_build(second, wheel=(DEFAULT_MEMBERS[0], dataclasses.replace(SHIFTED[1], mode=0o664)))

    assert compare_builds(first, second) == [
        f"{WHEEL}: {CORE} date_time differs: first build (1980, 1, 1, 0, 0, 0), "
        "second build (1980, 1, 2, 0, 0, 0)",
        f"{WHEEL}: {CORE} external_attr differs: first build {0o100644 << 16!r}, "
        f"second build {0o100664 << 16!r}",
    ]


@pytest.mark.parametrize(
    ("members", "field", "first_value", "second_value"),
    [(SHIFTED, "mtime", EPOCH_1980, EPOCH_1980 + 86400), (WIDER, "mode", 0o644, 0o664)],
)
def test_tar_time_and_permissions_name_the_field_and_both_values(
    tmp_path: Path,
    members: tuple[Member, ...],
    field: str,
    first_value: int,
    second_value: int,
) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    write_build(second, sdist=members)

    assert compare_builds(first, second) == [
        f"{SDIST}: {CORE} {field} differs: first build {first_value!r}, "
        f"second build {second_value!r}"
    ]


ARCHIVE_LINE = (
    ": the archives differ but no file in them does; the difference is in the archive "
    "itself (member order, the gzip or archive header)"
)


def test_member_order_is_an_archive_level_difference(tmp_path: Path) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    write_build(second, wheel=DEFAULT_MEMBERS[::-1])

    assert compare_builds(first, second) == [WHEEL + ARCHIVE_LINE]


def test_gzip_header_time_is_an_archive_level_difference(tmp_path: Path) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    write_build(second, gzip_mtime=1_700_000_000)

    assert compare_builds(first, second) == [SDIST + ARCHIVE_LINE]


def set_line(first: str, second: str) -> str:
    return (
        f"artifact set: the first build produced {first} and the second build produced "
        f"{second}; each must produce the same one wheel and one sdist"
    )


def test_an_extra_file_lists_each_builds_files(tmp_path: Path) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    write_build(second, wheel=CHANGED)
    (second / "notes.txt").write_text("extra")

    assert compare_builds(first, second) == [
        set_line(f"{WHEEL}, {SDIST}", f"{WHEEL}, {SDIST}, notes.txt")
    ]


def test_two_wheels_list_each_builds_files(tmp_path: Path) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    write_build(second)
    write_wheel(first / "demo-1.0-py3-none-win_amd64.whl")
    write_wheel(second / "demo-1.0-py3-none-win_amd64.whl")

    assert compare_builds(first, second) == [
        set_line(*[f"{WHEEL}, demo-1.0-py3-none-win_amd64.whl, {SDIST}"] * 2)
    ]


def test_a_renamed_artifact_lists_each_builds_files(tmp_path: Path) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    write_build(second)
    (second / SDIST).rename(second / "demo-1.1.tar.gz")

    assert compare_builds(first, second) == [
        set_line(f"{WHEEL}, {SDIST}", f"{WHEEL}, demo-1.1.tar.gz")
    ]


def test_a_missing_sdist_lists_each_builds_files(tmp_path: Path) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    write_build(second)
    (first / SDIST).unlink()
    (second / SDIST).unlink()

    assert compare_builds(first, second) == [set_line(WHEEL, WHEEL)]


def test_an_empty_build_says_no_file(tmp_path: Path) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    second.mkdir()

    assert compare_builds(first, second) == [set_line(f"{WHEEL}, {SDIST}", "no file")]


@pytest.mark.parametrize(("artifact", "build"), [(WHEEL, "second build"), (SDIST, "first build")])
def test_an_unreadable_artifact_names_it_the_build_and_the_reason(
    tmp_path: Path, artifact: str, build: str
) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    write_build(second)
    target = second if build == "second build" else first
    (target / artifact).write_bytes(b"not an archive")

    lines = compare_builds(first, second)

    assert len(lines) == 1
    assert lines[0].startswith(f"read: {artifact} from the {build} can't be read: ")
    assert len(lines[0]) > len(f"read: {artifact} from the {build} can't be read: ")


def test_an_artifact_that_can_t_be_opened_names_it_the_build_and_the_reason(
    tmp_path: Path,
) -> None:
    first, second = dirs(tmp_path)
    write_build(first)
    second.mkdir()
    (second / WHEEL).mkdir()
    write_sdist(second / SDIST)

    lines = compare_builds(first, second)

    assert len(lines) == 1
    assert lines[0].startswith(f"read: {WHEEL} from the second build can't be read: ")


def test_every_difference_of_both_artifacts_is_reported_in_a_stable_order(
    tmp_path: Path,
) -> None:
    first, second = dirs(tmp_path)
    write_build(first, sdist=EXTRA)
    write_build(
        second,
        wheel=(dataclasses.replace(DEFAULT_MEMBERS[0], data=b"x\n"), WIDER[1]),
        sdist=(SHIFTED[1], Member("demo/zz.py"), CHANGED[0]),
    )

    assert compare_builds(first, second) == [
        f"{WHEEL}: demo/__init__.py has different contents",
        f"{WHEEL}: {CORE} external_attr differs: first build {0o100644 << 16!r}, "
        f"second build {0o100664 << 16!r}",
        f"{SDIST}: {CORE} mtime differs: first build {EPOCH_1980!r}, "
        f"second build {EPOCH_1980 + 86400!r}",
        f"{SDIST}: demo/extra.py is only in the first build",
        f"{SDIST}: demo/zz.py is only in the second build",
    ]
