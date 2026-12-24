"""The check's run through its seams: no process starts, no time passes, no git is read.

A made-up checkout under ``tmp_path`` stands in for the repository, a fake lister lists its
files, a fake builder writes made-up archives (or raises) and records what each build saw,
and a fake clock records the waits. ``tempfile.tempdir`` points at an empty directory under
``tmp_path``, so each test can see that the run leaves nothing behind there.
"""

import os
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tests.reproducible_build import check
from tests.reproducible_build.check import CheckStepError, list_git_files, run, uv_build
from tests.reproducible_build.conftest import (
    DEFAULT_MEMBERS,
    SDIST,
    WHEEL,
    write_build,
    write_sdist,
    write_wheel,
)
from tests.support import posix_only

pytestmark = pytest.mark.unit

posix_links = posix_only("symbolic links")

DAY_NS = 24 * 60 * 60 * 1_000_000_000
FILES = {
    "pyproject.toml": "[project]\nname = 'demo'\n",
    "src/demo/__init__.py": '"""Demo."""\n',
    "src/demo/core.py": "VALUE = 1\n",
    "untracked.txt": "not committed yet\n",
}
FAILED = "reproducible build check failed:\n"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


Step = Callable[[Path, Path], None]


def write_default(copy: Path, out: Path) -> None:
    write_build(out)


@dataclass
class Call:
    copy: Path
    out: Path
    at: float
    out_entries: list[str]


@dataclass
class FakeBuilder:
    clock: FakeClock
    steps: list[Step] = field(default_factory=lambda: [write_default, write_default])
    duration: float = 1.0
    calls: list[Call] = field(default_factory=list[Call])

    def __call__(self, copy: Path, out: Path) -> None:
        self.calls.append(Call(copy, out, self.clock(), sorted(p.name for p in out.iterdir())))
        self.clock.now += self.duration
        self.steps[len(self.calls) - 1](copy, out)


@dataclass
class Checkout:
    root: Path
    temp: Path
    paths: list[str]
    clock: FakeClock
    builder: FakeBuilder

    def lister(self, root: Path) -> list[str]:
        assert root == self.root
        return self.paths

    def run(self) -> int:
        return run(
            self.root,
            list_files=self.lister,
            build=self.builder,
            clock=self.clock,
            sleep=self.clock.sleep,
        )


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Checkout:
    root = tmp_path / "checkout"
    for rel, text in FILES.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode())
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    clock = FakeClock()
    return Checkout(root, temp, [*FILES, "deleted.py"], clock, FakeBuilder(clock))


def tree(base: Path) -> dict[str, os.stat_result]:
    entries = {"": os.lstat(base)}
    for path in base.rglob("*"):
        entries[path.relative_to(base).as_posix()] = os.lstat(path)
    return entries


def contents(base: Path) -> dict[str, bytes]:
    return {
        path.relative_to(base).as_posix(): path.read_bytes()
        for path in base.rglob("*")
        if path.is_file()
    }


def assert_failed(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], status: int, line: str
) -> None:
    out, err = capsys.readouterr()
    assert status == 1
    assert out == ""
    assert err.startswith(FAILED)
    assert f"\n  {line}" in err
    assert not (checkout.root / "dist").exists()
    assert list(checkout.temp.iterdir()) == []


# Pass


def test_a_match_exits_0_names_both_artifacts_and_leaves_the_pair_in_dist(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    status = checkout.run()

    out, err = capsys.readouterr()
    assert status == 0
    assert err == ""
    assert out.splitlines() == [
        f"reproducible build: {WHEEL} is byte-identical in both builds",
        f"reproducible build: {SDIST} is byte-identical in both builds",
        "reproducible build: the two builds match; dist/ holds this run's pair",
    ]
    expected = write_build(tmp_path / "expected")
    dist = checkout.root / "dist"
    assert sorted(p.name for p in dist.iterdir()) == [WHEEL, SDIST]
    for name in (WHEEL, SDIST):
        assert (dist / name).read_bytes() == (expected / name).read_bytes()


def test_leftovers_in_dist_are_kept_and_never_compared(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    dist = checkout.root / "dist"
    dist.mkdir()
    (dist / "demo-0.9.tar.gz").write_bytes(b"not even an archive")
    write_wheel(dist / WHEEL, DEFAULT_MEMBERS[::-1])

    status = checkout.run()

    assert status == 0
    assert (dist / "demo-0.9.tar.gz").read_bytes() == b"not even an archive"
    assert sorted(p.name for p in dist.iterdir()) == sorted(["demo-0.9.tar.gz", WHEEL, SDIST])
    expected = write_build(tmp_path / "expected")
    assert (dist / WHEEL).read_bytes() == (expected / WHEEL).read_bytes()
    first, second = checkout.builder.calls
    assert first.out != second.out
    for call in (first, second):
        assert call.out_entries == []
        assert not call.out.is_relative_to(checkout.root)


# Copies and timing


def test_copy_b_s_every_time_is_at_least_a_day_from_copy_a_s(checkout: Checkout) -> None:
    seen: dict[str, dict[str, os.stat_result]] = {}

    def record_second(copy: Path, out: Path) -> None:
        seen["first"] = tree(checkout.builder.calls[0].copy)
        seen["second"] = tree(copy)
        write_build(out)

    checkout.builder.steps = [write_default, record_second]

    assert checkout.run() == 0
    first, second = seen["first"], seen["second"]
    assert first.keys() == second.keys()
    assert {"", "src", "src/demo", "src/demo/core.py", "untracked.txt"} <= first.keys()
    for rel, stat in first.items():
        assert second[rel].st_mtime_ns - stat.st_mtime_ns >= DAY_NS, rel
        assert second[rel].st_atime_ns - stat.st_atime_ns >= DAY_NS, rel


def test_times_shift_where_utime_can_t_skip_following_links(
    checkout: Checkout, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_utime = os.utime

    def windows_utime(path: Path, *, ns: tuple[int, int], follow_symlinks: bool = True) -> None:
        if not follow_symlinks:
            raise NotImplementedError("utime: follow_symlinks unavailable on this platform")
        real_utime(path, ns=ns)

    monkeypatch.setattr(os, "supports_follow_symlinks", os.supports_follow_symlinks - {real_utime})
    monkeypatch.setattr(os, "utime", windows_utime)
    seen: dict[str, dict[str, os.stat_result]] = {}

    def record_second(copy: Path, out: Path) -> None:
        seen["first"] = tree(checkout.builder.calls[0].copy)
        seen["second"] = tree(copy)
        write_build(out)

    checkout.builder.steps = [write_default, record_second]

    assert checkout.run() == 0
    for rel, stat in seen["first"].items():
        assert seen["second"][rel].st_mtime_ns - stat.st_mtime_ns >= DAY_NS, rel


@posix_links
def test_a_link_is_copied_as_a_link_and_its_own_time_shifted(checkout: Checkout) -> None:
    (checkout.root / "link.txt").symlink_to("pyproject.toml")
    checkout.paths.append("link.txt")
    seen: list[tuple[str, int, int]] = []

    def record_second(copy: Path, out: Path) -> None:
        first = checkout.builder.calls[0].copy / "link.txt"
        second = copy / "link.txt"
        assert first.is_symlink()
        assert second.is_symlink()
        seen.append(
            (str(second.readlink()), os.lstat(first).st_mtime_ns, os.lstat(second).st_mtime_ns)
        )
        write_build(out)

    checkout.builder.steps = [write_default, record_second]

    assert checkout.run() == 0
    [(target, first_mtime, second_mtime)] = seen
    assert target == "pyproject.toml"
    assert second_mtime - first_mtime >= DAY_NS


@posix_links
def test_a_link_where_link_times_can_t_be_set_fails_the_copy(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    (checkout.root / "link.txt").symlink_to("pyproject.toml")
    checkout.paths.append("link.txt")
    monkeypatch.setattr(os, "supports_follow_symlinks", os.supports_follow_symlinks - {os.utime})

    status = checkout.run()

    assert_failed(
        checkout,
        capsys,
        status,
        "copy: can't shift the time of a symbolic link on this platform: link.txt",
    )
    assert checkout.builder.calls == []


@pytest.mark.parametrize(("duration", "sleeps", "gap"), [(1.0, [2.0], 3.0), (5.0, [], 5.0)])
def test_build_b_starts_at_least_3_s_after_build_a_and_waits_only_the_rest(
    checkout: Checkout, duration: float, sleeps: list[float], gap: float
) -> None:
    checkout.builder.duration = duration

    assert checkout.run() == 0
    first, second = checkout.builder.calls
    assert checkout.clock.sleeps == sleeps
    assert second.at - first.at == gap


def test_copy_b_is_copy_a_even_when_the_first_build_edits_the_checkout(
    checkout: Checkout,
) -> None:
    seen: dict[str, dict[str, bytes]] = {}

    def edit_checkout(copy: Path, out: Path) -> None:
        (checkout.root / "src/demo/core.py").write_text("VALUE = 2\n")
        (checkout.root / "late.txt").write_text("written mid-run\n")
        write_build(out)

    def record_second(copy: Path, out: Path) -> None:
        seen["first"] = contents(checkout.builder.calls[0].copy)
        seen["second"] = contents(copy)
        write_build(out)

    checkout.builder.steps = [edit_checkout, record_second]

    assert checkout.run() == 0
    expected = {rel: text.encode() for rel, text in FILES.items()}
    assert seen["first"] == expected
    assert seen["second"] == expected


def test_copy_b_is_written_from_copy_a_not_from_the_checkout(
    checkout: Checkout, monkeypatch: pytest.MonkeyPatch
) -> None:
    copied: list[tuple[Path, Path]] = []
    real_copy2 = check.shutil.copy2

    def recording_copy2(source: Path, target: Path, *, follow_symlinks: bool = True) -> object:
        copied.append((source, target))
        return real_copy2(source, target, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(check.shutil, "copy2", recording_copy2)

    assert checkout.run() == 0
    first_copy, second_copy = (call.copy for call in checkout.builder.calls)
    into_second = [source for source, target in copied if target.is_relative_to(second_copy)]
    assert sorted(p.relative_to(first_copy).as_posix() for p in into_second) == sorted(FILES)


def test_copies_are_outside_the_checkout_and_a_listed_absent_path_is_skipped(
    checkout: Checkout,
) -> None:
    assert checkout.run() == 0
    for call in checkout.builder.calls:
        assert call.copy.is_relative_to(checkout.temp)
        assert not call.copy.is_relative_to(checkout.root)


# Failures


def test_a_list_failure_names_the_step_and_reason(
    checkout: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing(root: Path) -> list[str]:
        raise CheckStepError("git ls-files exited with status 128: not a git repository")

    status = run(
        checkout.root,
        list_files=failing,
        build=checkout.builder,
        clock=checkout.clock,
        sleep=checkout.clock.sleep,
    )

    assert_failed(
        checkout, capsys, status, "list: git ls-files exited with status 128: not a git repository"
    )
    assert checkout.builder.calls == []


def test_a_listed_directory_fails_the_copy(
    checkout: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    (checkout.root / "vendor").mkdir()
    checkout.paths.append("vendor")

    status = checkout.run()

    assert_failed(
        checkout,
        capsys,
        status,
        "copy: vendor is a directory (a submodule?); the copy would drop it",
    )
    assert checkout.builder.calls == []


def test_a_temporary_directory_inside_the_checkout_fails_the_copy(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    inside = checkout.root / "tmp"
    inside.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(inside))

    status = checkout.run()

    out, err = capsys.readouterr()
    assert status == 1
    assert out == ""
    assert "\n  copy: the temporary directory " in err
    assert "is inside the checkout; point TMPDIR outside it" in err
    assert list(inside.iterdir()) == []
    assert not (checkout.root / "dist").exists()
    assert checkout.builder.calls == []


def test_a_copy_os_error_names_the_step_and_path(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "Permission denied", "src/demo/core.py")

    monkeypatch.setattr(check.shutil, "copy2", refuse)

    status = checkout.run()

    assert_failed(
        checkout, capsys, status, "copy: [Errno 13] Permission denied: 'src/demo/core.py'"
    )


def raise_step(reason: str) -> Step:
    def step(copy: Path, out: Path) -> None:
        raise CheckStepError(reason)

    return step


@pytest.mark.parametrize("index", [0, 1])
def test_a_build_failure_names_the_build_status_and_error_output(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], index: int
) -> None:
    reason = "uv build exited with status 2: error: Failed to build"
    checkout.builder.steps[index] = raise_step(reason)

    status = checkout.run()

    build = ("first build", "second build")[index]
    assert_failed(checkout, capsys, status, f"{build}: {reason}")
    assert len(checkout.builder.calls) == index + 1


def test_a_difference_fails_naming_it_and_writes_nothing_to_dist(
    checkout: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    def write_changed(copy: Path, out: Path) -> None:
        write_build(out)
        write_sdist(out / SDIST, DEFAULT_MEMBERS[:1])

    checkout.builder.steps[1] = write_changed

    status = checkout.run()

    assert_failed(checkout, capsys, status, f"{SDIST}: demo/core.py is only in the first build")


def test_an_os_error_listing_a_build_names_the_compare_step(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(first: Path, second: Path) -> list[str]:
        raise PermissionError(13, "Permission denied", "first-output")

    monkeypatch.setattr(check, "compare_builds", refuse)

    status = checkout.run()

    assert_failed(checkout, capsys, status, "compare: [Errno 13] Permission denied: 'first-output'")


def test_a_dist_write_failure_exits_non_zero_naming_it(
    checkout: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    (checkout.root / "dist").write_text("a file where dist/ should be")

    status = checkout.run()

    out, err = capsys.readouterr()
    assert status == 1
    assert out == ""
    assert err.startswith(FAILED + "  dist: ")
    assert (checkout.root / "dist").read_text() == "a file where dist/ should be"
    assert list(checkout.temp.iterdir()) == []


def earlier_dist(checkout: Checkout) -> Path:
    dist = checkout.root / "dist"
    dist.mkdir()
    write_wheel(dist / WHEEL, DEFAULT_MEMBERS[::-1])
    write_sdist(dist / SDIST, DEFAULT_MEMBERS[:1])
    (dist / "demo-0.9.tar.gz").write_bytes(b"not even an archive")
    return dist


def first_move_into_place(source: Path, target: Path, dist: Path, refused: list[Path]) -> bool:
    """Tell whether this is the first move of a run's ``.``-prefixed file onto ``dist/<SDIST>``.

    The undo later moves the earlier sdist back onto the same name from a run-owned name too,
    so only the first such move is the move into place.
    """
    from_run = source.parent == dist and source.name.startswith(".")
    return target == dist / SDIST and from_run and not refused


def assert_dist_unchanged(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], status: int, before: dict[str, bytes]
) -> str:
    out, err = capsys.readouterr()
    assert status == 1
    assert out == ""
    assert err.startswith(FAILED + "  dist: ")
    dist = checkout.root / "dist"
    assert sorted(p.name for p in dist.iterdir()) == sorted(before)
    assert contents(dist) == before
    assert list(checkout.temp.iterdir()) == []
    return err


def test_a_failed_second_copy_into_dist_leaves_dist_as_it_was(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    dist = earlier_dist(checkout)
    before = contents(dist)
    real_copy2 = check.shutil.copy2
    into_dist: list[Path] = []

    def full_on_second(source: Path, target: Path, *, follow_symlinks: bool = True) -> object:
        if Path(target).parent == dist:
            into_dist.append(Path(target))
            if len(into_dist) == 2:
                raise OSError(28, "No space left on device", str(target))
        return real_copy2(source, target, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(check.shutil, "copy2", full_on_second)

    status = checkout.run()

    err = assert_dist_unchanged(checkout, capsys, status, before)
    assert f"dist: [Errno 28] No space left on device: '{into_dist[1]}'\n" in err
    assert len(into_dist) == 2


def test_a_failed_move_into_place_leaves_dist_as_it_was(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    dist = earlier_dist(checkout)
    before = contents(dist)
    real_replace = check.os.replace
    refused: list[Path] = []
    moved: list[Path] = []

    def refuse_sdist_into_place(source: Path, target: Path) -> None:
        if first_move_into_place(source, target, dist, refused):
            refused.append(target)
            raise PermissionError(13, "Permission denied", str(target))
        moved.append(target)
        real_replace(source, target)

    monkeypatch.setattr(check.os, "replace", refuse_sdist_into_place)

    status = checkout.run()

    err = assert_dist_unchanged(checkout, capsys, status, before)
    assert f"dist: [Errno 13] Permission denied: '{dist / SDIST}'\n" in err
    assert refused == [dist / SDIST]
    assert moved.count(dist / WHEEL) == 2


def test_a_failed_move_into_a_new_dist_removes_it(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    dist = checkout.root / "dist"
    real_replace = check.os.replace
    refused: list[Path] = []

    def refuse_sdist_into_place(source: Path, target: Path) -> None:
        if first_move_into_place(source, target, dist, refused):
            refused.append(target)
            raise PermissionError(13, "Permission denied", str(target))
        real_replace(source, target)

    monkeypatch.setattr(check.os, "replace", refuse_sdist_into_place)

    status = checkout.run()

    assert_failed(checkout, capsys, status, f"dist: [Errno 13] Permission denied: '{dist / SDIST}'")


def test_an_undo_failure_is_reported_with_the_first_error(
    checkout: Checkout, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    dist = earlier_dist(checkout)
    before = contents(dist)
    real_replace = check.os.replace
    refused: list[Path] = []

    def refuse_sdist_then_the_wheel_back(source: Path, target: Path) -> None:
        if first_move_into_place(source, target, dist, refused):
            refused.append(target)
            raise PermissionError(13, "Permission denied", str(target))
        if target == dist / WHEEL and refused:
            raise OSError(5, "Input/output error", str(target))
        real_replace(source, target)

    monkeypatch.setattr(check.os, "replace", refuse_sdist_then_the_wheel_back)

    status = checkout.run()

    out, err = capsys.readouterr()
    assert status == 1
    assert out == ""
    assert err == (
        FAILED
        + f"  dist: [Errno 13] Permission denied: '{dist / SDIST}'\n"
        + f"  dist: could not restore {WHEEL}: [Errno 5] Input/output error: '{dist / WHEEL}'\n"
    )
    after = contents(dist)
    [aside] = [name for name in after if name.startswith(f".{WHEEL}.")]
    earlier_wheel = before.pop(WHEEL)
    assert after.pop(aside) == earlier_wheel
    assert after.pop(WHEEL) != earlier_wheel
    assert after == before
    assert list(checkout.temp.iterdir()) == []


def test_a_run_leaves_the_environment_as_it_found_it(checkout: Checkout) -> None:
    before = dict(os.environ)

    assert checkout.run() == 0
    assert dict(os.environ) == before


def test_main_runs_on_the_current_directory(
    checkout: Checkout, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Path] = []

    def fake_run(root: Path) -> int:
        seen.append(root)
        return 7

    monkeypatch.chdir(checkout.root)
    monkeypatch.setattr(check, "run", fake_run)

    assert check.main() == 7
    assert seen == [checkout.root]


# The real lister and builder, with subprocess.run replaced


@dataclass
class FakeRun:
    result: subprocess.CompletedProcess[object] | Exception
    calls: list[tuple[list[str], dict[str, object]]] = field(
        default_factory=list[tuple[list[str], dict[str, object]]]
    )

    def __call__(self, args: list[str], **kwargs: object) -> subprocess.CompletedProcess[object]:
        self.calls.append((list(args), kwargs))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def patch_run(
    monkeypatch: pytest.MonkeyPatch, result: subprocess.CompletedProcess[object] | Exception
) -> FakeRun:
    fake = FakeRun(result)
    monkeypatch.setattr(check.subprocess, "run", fake)
    return fake


def test_the_lister_runs_git_ls_files_in_the_root_and_splits_on_nul(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = patch_run(
        monkeypatch, subprocess.CompletedProcess([], 0, b"a.txt\0src/b.py\0a.txt\0", b"")
    )

    assert list_git_files(tmp_path) == ["a.txt", "src/b.py"]
    [(args, kwargs)] = fake.calls
    assert args == ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    assert kwargs == {"cwd": tmp_path, "capture_output": True, "check": False}


@pytest.mark.parametrize(
    ("result", "message"),
    [
        (FileNotFoundError(2, "No such file", "git"), "git was not found: "),
        (
            subprocess.CompletedProcess([], 128, b"", b"fatal: not a git repository\n"),
            "git ls-files exited with status 128: fatal: not a git repository",
        ),
        (subprocess.CompletedProcess([], 0, b"", b""), "git ls-files listed no file"),
    ],
)
def test_the_lister_fails_naming_the_reason(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    result: subprocess.CompletedProcess[object] | Exception,
    message: str,
) -> None:
    patch_run(monkeypatch, result)

    with pytest.raises(CheckStepError, match=f"^{message}"):
        list_git_files(tmp_path)


def test_the_builder_runs_uv_build_on_the_copy_into_the_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = patch_run(monkeypatch, subprocess.CompletedProcess([], 0, "", ""))

    uv_build(tmp_path / "copy", tmp_path / "out")

    [(args, kwargs)] = fake.calls
    assert args == [
        "uv",
        "build",
        str(tmp_path / "copy"),
        "--out-dir",
        str(tmp_path / "out"),
        "--build-constraints",
        str(tmp_path / "copy" / "ci" / "build-requirements.txt"),
        "--require-hashes",
    ]
    assert kwargs == {"capture_output": True, "text": True, "check": False}


@pytest.mark.parametrize(
    ("result", "message"),
    [
        (FileNotFoundError(2, "No such file", "uv"), "uv was not found: "),
        (
            subprocess.CompletedProcess([], 2, "", "  error: Failed to build `demo`\n"),
            "uv build exited with status 2: error: Failed to build `demo`",
        ),
    ],
)
def test_the_builder_fails_naming_the_status_and_uv_s_error_output(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    result: subprocess.CompletedProcess[object] | Exception,
    message: str,
) -> None:
    patch_run(monkeypatch, result)

    with pytest.raises(CheckStepError, match=f"^{message}"):
        uv_build(tmp_path / "copy", tmp_path / "out")
