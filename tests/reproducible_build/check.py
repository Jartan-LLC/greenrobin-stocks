"""Check that two builds of the checkout give a byte-identical wheel and sdist.

From the checkout root, run::

    python -m tests.reproducible_build.check

It copies the files ``git ls-files --cached --others --exclude-standard`` lists, as they are
on disk, into a fresh temporary directory outside the checkout, then writes a second copy
from the first with every time shifted by ``TIME_SHIFT_NS``. It builds the first copy with
``uv build``, from the hash-pinned build packages in the copy's ``BUILD_CONSTRAINTS``, as
``publish-pypi.yml`` builds, and the second at least ``BUILD_GAP_SECONDS`` after the first build
started, each into its own fresh output directory, with the environment as inherited. When both
builds hold the same one wheel and one sdist, byte for byte, it places the first build's pair
in ``dist/`` for ``twine check`` and exits 0. Otherwise it names every difference, or the
step that failed, on stderr and exits 1. It places the pair all or nothing: it copies both
files into ``dist/`` under ``.``-prefixed names of its own, then moves each into place,
keeping an earlier file of the same name aside until both moves succeed. A failure while
placing the pair leaves ``dist/`` as it was, neither new file there and an earlier file of
the same name kept. A failure undoing the placing is reported with the first and can leave a
name unrestored, its earlier file kept under a ``.``-prefixed name. Otherwise only a process
killed mid-step, or a failure removing the earlier files once both moves succeeded, can leave
a ``.``-prefixed file of this run there, which ``dist/*`` doesn't match. Importing this module
only defines names.
"""

import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator
from pathlib import Path

from tests.reproducible_build.compare import artifact_names, compare_builds

BUILD_GAP_SECONDS = 3.0
TIME_SHIFT_NS = 2 * 24 * 60 * 60 * 1_000_000_000
LIST_COMMAND = ("git", "ls-files", "-z", "--cached", "--others", "--exclude-standard")
BUILD_CONSTRAINTS = Path("ci", "build-requirements.txt")

Lister = Callable[[Path], list[str]]
Builder = Callable[[Path, Path], None]


class CheckStepError(Exception):
    """A step of the check couldn't finish; the message says why."""


class _CheckFailedError(Exception):
    def __init__(self, lines: list[str]) -> None:
        super().__init__(lines)
        self.lines = lines


def list_git_files(root: Path) -> list[str]:
    """List the files git tracks, or would track, under ``root``.

    Args:
        root: The checkout root.

    Returns:
        Each path relative to ``root``, ``/``-separated, once.

    Raises:
        CheckStepError: ``git`` is missing, exits non-zero, or lists no file.
    """
    try:
        result = subprocess.run(  # noqa: S603 -- a fixed git command, read-only
            LIST_COMMAND, cwd=root, capture_output=True, check=False
        )
    except FileNotFoundError as error:
        raise CheckStepError(f"git was not found: {error}") from error
    if result.returncode != 0:
        stderr = os.fsdecode(result.stderr).strip()
        raise CheckStepError(f"git ls-files exited with status {result.returncode}: {stderr}")
    paths = list(dict.fromkeys(os.fsdecode(path) for path in result.stdout.split(b"\0") if path))
    if not paths:
        raise CheckStepError("git ls-files listed no file")
    return paths


def uv_build(copy: Path, out: Path) -> None:
    """Build ``copy``'s wheel and sdist into ``out`` with ``uv build``.

    The build installs only the packages ``copy``'s ``BUILD_CONSTRAINTS`` pins, with their
    hashes, so a build package it lacks fails the build.

    Args:
        copy: The source tree to build.
        out: The directory the artifacts go to.

    Raises:
        CheckStepError: ``uv`` is missing or exits non-zero.
    """
    try:
        result = subprocess.run(  # noqa: S603 -- a fixed uv command on the run's own copy
            [  # noqa: S607 -- uv as on PATH
                "uv",
                "build",
                str(copy),
                "--out-dir",
                str(out),
                "--build-constraints",
                str(copy / BUILD_CONSTRAINTS),
                "--require-hashes",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as error:
        raise CheckStepError(f"uv was not found: {error}") from error
    if result.returncode != 0:
        raise CheckStepError(
            f"uv build exited with status {result.returncode}: {result.stderr.strip()}"
        )


def run(
    root: Path,
    *,
    list_files: Lister = list_git_files,
    build: Builder = uv_build,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Build ``root`` twice, compare the builds and report the result.

    Args:
        root: The checkout root; ``dist/`` under it receives the first build's pair.
        list_files: Lists the files to copy, relative to ``root``.
        build: Builds a copy into an output directory, raising ``CheckStepError``.
        clock: Seconds on a monotonic clock.
        sleep: Waits the given seconds.

    Returns:
        0 when the two builds match, 1 otherwise.
    """
    try:
        names = _check(root, list_files, build, clock, sleep)
    except _CheckFailedError as failure:
        sys.stderr.write("reproducible build check failed:\n")
        sys.stderr.writelines(f"  {line}\n" for line in failure.lines)
        return 1
    sys.stdout.writelines(
        f"reproducible build: {name} is byte-identical in both builds\n" for name in names
    )
    sys.stdout.write("reproducible build: the two builds match; dist/ holds this run's pair\n")
    return 0


@contextlib.contextmanager
def _step(name: str) -> Generator[None]:
    try:
        yield
    except (CheckStepError, OSError) as error:
        raise _CheckFailedError([f"{name}: {error}"]) from error


def _check(
    root: Path,
    list_files: Lister,
    build: Builder,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
) -> list[str]:
    with _step("list"):
        paths = list_files(root)
    with tempfile.TemporaryDirectory(prefix="reproducible-build-") as temporary:
        workspace = Path(temporary)
        copies = (workspace / "first-copy", workspace / "second-copy")
        outputs = (workspace / "first-output", workspace / "second-output")
        with _step("copy"):
            _make_shifted_copies(root, workspace, paths, copies)
            for output in outputs:
                output.mkdir()
        started = clock()
        with _step("first build"):
            build(copies[0], outputs[0])
        remaining = BUILD_GAP_SECONDS - (clock() - started)
        if remaining > 0:
            sleep(remaining)
        with _step("second build"):
            build(copies[1], outputs[1])
        with _step("compare"):
            differences = compare_builds(*outputs)
            names = artifact_names(outputs[0])
        if differences:
            raise _CheckFailedError(differences)
        with _step("dist"):
            _place_pair(outputs[0], root / "dist", names)
        return names


def _place_pair(source: Path, dist: Path, names: list[str]) -> None:
    created = not dist.exists()
    dist.mkdir(exist_ok=True)
    # Each run-owned file in dist/ not yet under a final name, mapped to the name it serves.
    temporaries: dict[Path, str] = {}
    kept: dict[str, Path] = {}
    placed: list[str] = []

    def temporary(name: str) -> Path:
        handle, path = tempfile.mkstemp(dir=dist, prefix=f".{name}.")
        os.close(handle)
        temporaries[Path(path)] = name
        return Path(path)

    try:
        staged = {name: temporary(name) for name in names}
        for name in names:
            shutil.copy2(source / name, staged[name])
        for name in names:
            target = dist / name
            if os.path.lexists(target):
                aside = temporary(name)
                target.replace(aside)
                del temporaries[aside]
                kept[name] = aside
            staged[name].replace(target)
            del temporaries[staged[name]]
            placed.append(name)
    except OSError as error:
        undo_errors: list[str] = []

        def undo(name: str, action: Callable[..., object], *args: Path) -> None:
            try:
                action(*args)
            except OSError as undo_error:
                undo_errors.append(f"dist: could not restore {name}: {undo_error}")

        for name in reversed(names):
            if name in kept:
                undo(name, kept[name].replace, dist / name)
            elif name in placed:
                undo(name, (dist / name).unlink)
        for path, name in temporaries.items():
            undo(name, path.unlink)
        if created and not undo_errors:
            undo("dist/", dist.rmdir)
        if undo_errors:
            raise _CheckFailedError([f"dist: {error}", *undo_errors]) from error
        raise
    for aside in kept.values():
        aside.unlink()


def _make_shifted_copies(
    root: Path, workspace: Path, paths: list[str], copies: tuple[Path, Path]
) -> None:
    if workspace.resolve().is_relative_to(root.resolve()):
        raise CheckStepError(
            f"the temporary directory {workspace} is inside the checkout; point TMPDIR outside it"
        )
    copied = [rel for rel in paths if _copy_if_present(root, copies[0], rel)]
    for rel in copied:
        _copy_if_present(copies[0], copies[1], rel)
    links = {rel for rel in copied if _at(copies[1], rel).is_symlink()}
    if links and os.utime not in os.supports_follow_symlinks:
        raise CheckStepError(
            f"can't shift the time of a symbolic link on this platform: {min(links)}"
        )
    parts = [rel.split("/") for rel in copied]
    directories = {"/".join(part[:depth]) for part in parts for depth in range(len(part))}
    for rel in [*copied, *sorted(directories, key=_depth, reverse=True)]:
        first = os.lstat(_at(copies[0], rel))
        os.utime(
            _at(copies[1], rel),
            ns=(first.st_atime_ns + TIME_SHIFT_NS, first.st_mtime_ns + TIME_SHIFT_NS),
            # Windows refuses follow_symlinks=False for any path, so only a link asks for it.
            follow_symlinks=rel not in links,
        )


def _depth(rel: str) -> int:
    return rel.count("/") + 1 if rel else 0


def _at(base: Path, rel: str) -> Path:
    return base.joinpath(*rel.split("/")) if rel else base


def _copy_if_present(source_root: Path, target_root: Path, rel: str) -> bool:
    source = _at(source_root, rel)
    if not source.is_symlink() and not source.exists():
        return False
    if source.is_dir() and not source.is_symlink():
        raise CheckStepError(f"{rel} is a directory (a submodule?); the copy would drop it")
    target = _at(target_root, rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target, follow_symlinks=False)
    return True


def main() -> int:
    """Run the check on the current directory and return its exit status."""
    return run(Path.cwd())


if __name__ == "__main__":
    sys.exit(main())
