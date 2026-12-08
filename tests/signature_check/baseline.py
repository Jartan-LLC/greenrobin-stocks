"""Find the last release tag, and read its surface and the current one through the child.

The last release is the highest final ``v*`` tag from 4.0.0 on reachable from ``HEAD``
(``tests.signature_check.versions.last_release`` says why 3.x tags don't count).

Git is read only: the checkout's state, its tag list, and ``git archive`` of the tag's
``src/`` into a temporary directory outside the checkout. Nothing is fetched, no tag is made
and no checkout, worktree or index changes. Both surfaces are read by the surface child in a
child interpreter, the release's from that directory and the current one from the installed
package. The git runner and the child launcher are parameters, so tests replace them.
"""

import io
import os
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from tests.signature_check.records import Surface, blocking_problems, surface_from_json
from tests.signature_check.rule import Release
from tests.signature_check.versions import FIRST_MAJOR, last_release

CHILD = "tests.signature_check.child"
FULL_CLONE = "a full clone with its tags (git fetch --unshallow --tags) gives one"


@dataclass(frozen=True)
class GitResult:
    """One git command's exit status, output and error output."""

    returncode: int
    stdout: bytes
    stderr: str


GitRunner = Callable[[Sequence[str]], GitResult]
Launcher = Callable[[Path | None], Surface]


class ReadFailure(Exception):  # noqa: N818 -- names the outcome the check reports
    """A surface couldn't be read; the message says why."""


class BaselineError(Exception):
    """In CI, the release baseline couldn't be looked for; the message says why."""


@dataclass(frozen=True)
class NoBaseline:
    """No release to compare against, and why: no final tag, or tags that can't be listed."""

    reason: str


def git_runner(root: Path) -> GitRunner:
    """A runner of ``git`` in ``root``, raising ``FileNotFoundError`` when there is no git."""

    def run_git(args: Sequence[str]) -> GitResult:
        result = subprocess.run(  # noqa: S603 -- a fixed read-only git command
            ["git", *args],  # noqa: S607 -- git as on PATH
            cwd=root,
            capture_output=True,
            check=False,
        )
        return GitResult(result.returncode, result.stdout, os.fsdecode(result.stderr).strip())

    return run_git


def launch_child(source: Path | None) -> Surface:
    """Read a surface in a child interpreter: from ``source``, or the installed package.

    Raises:
        ReadFailure: The child failed, wrote something that isn't a surface, or read a
            surface with a value that has no stable text.
    """
    # The directory holding the tests package, wherever the command was started from.
    tests_root = Path(__file__).resolve().parents[2]
    result = subprocess.run(  # noqa: S603 -- this interpreter on the package's own child
        [sys.executable, "-m", CHILD, *([str(source)] if source is not None else [])],
        cwd=tests_root,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise ReadFailure(
            f"the surface child exited with status {result.returncode}: {result.stderr.strip()}"
        )
    try:
        surface = surface_from_json(result.stdout)
    except ValueError as error:
        raise ReadFailure(f"the surface child wrote no surface: {error}") from error
    if blocking := blocking_problems(surface.problems):
        raise ReadFailure(
            "values with no stable text, which would compare equal whatever they are: "
            + "; ".join(blocking)
        )
    return surface


def read_current(launch: Launcher = launch_child) -> Surface:
    """The installed package's surface.

    Raises:
        ReadFailure: It couldn't be read.
    """
    try:
        return launch(None)
    except ReadFailure as error:
        raise ReadFailure(f"can't read the current surface: {error}") from error


def find_and_read_release(
    git: GitRunner, launch: Launcher = launch_child, *, ci: bool
) -> Release | NoBaseline:
    """The last final release reachable from ``HEAD``, read from its tagged source.

    Args:
        git: Runs one git command in the checkout.
        launch: Reads a surface from a source directory.
        ci: Whether a baseline that can't be looked for fails rather than passes.

    Returns:
        The release; why there is none to compare against: the full history holds no final
        ``v*`` tag from ``FIRST_MAJOR`` on, or, outside CI, the tags couldn't be listed (no
        git, no checkout, a shallow clone, a failed listing).

    Raises:
        BaselineError: In CI, the tags couldn't be listed.
        ReadFailure: The tag was found but its surface couldn't be read.
    """
    reason, tags = _list_tags(git)
    if reason is not None:
        if ci:
            raise BaselineError(
                f"{reason}; CI needs the full history with every tag (fetch-depth: 0)"
            )
        return NoBaseline(f"{reason}; {FULL_CLONE}")
    found = last_release(tags)
    if found is None:
        return NoBaseline(f"no final v* tag of {FIRST_MAJOR}.0.0 or later is reachable from HEAD")
    tag, version = found
    try:
        surface = _read_tag(git, launch, tag)
    except ReadFailure as error:
        raise ReadFailure(f"can't read the release {tag}: {error}") from error
    return Release(tag, version, surface)


def _list_tags(git: GitRunner) -> tuple[str | None, list[str]]:
    """Why the tags can't be listed, or None and the ``v*`` tags reachable from ``HEAD``."""
    try:
        inside = git(["rev-parse", "--is-inside-work-tree"])
        if inside.returncode != 0 or inside.stdout.strip() != b"true":
            return f"not a git checkout ({inside.stderr or 'outside the work tree'})", []
        shallow = git(["rev-parse", "--is-shallow-repository"])
        if shallow.returncode != 0:
            return f"can't tell whether the clone is shallow: {shallow.stderr}", []
        if shallow.stdout.strip() == b"true":
            return "the checkout is a shallow clone, which may lack tags", []
        listed = git(["tag", "--merged", "HEAD", "--list", "v*"])
        if listed.returncode != 0:
            return f"can't list the tags: {listed.stderr}", []
    except FileNotFoundError as error:
        return f"git was not found ({error})", []
    return None, os.fsdecode(listed.stdout).split()


def _read_tag(git: GitRunner, launch: Launcher, tag: str) -> Surface:
    try:
        archive = git(["archive", "--format=tar", f"refs/tags/{tag}", "--", "src"])
    except FileNotFoundError as error:
        raise ReadFailure(f"git was not found ({error})") from error
    if archive.returncode != 0:
        raise ReadFailure(f"git archive exited with status {archive.returncode}: {archive.stderr}")
    if not hasattr(tarfile, "data_filter"):
        raise ReadFailure(
            "can't extract its src/: this Python's tarfile has no extraction filters"
            " (PEP 706); Python 3.11.4 or later has them"
        )
    with tempfile.TemporaryDirectory(prefix="signature-check-") as temporary:
        try:
            with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
                tar.extractall(temporary, filter="data")
        except (tarfile.TarError, OSError) as error:
            raise ReadFailure(f"can't extract its src/: {type(error).__name__}: {error}") from error
        source = Path(temporary) / "src"
        if not (source / "greenrobin_stocks").is_dir():
            raise ReadFailure("its tree holds no src/greenrobin_stocks")
        return launch(source)
