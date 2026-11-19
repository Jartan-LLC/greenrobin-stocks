"""Check that no public signature breaks against the last release outside a new major.

From the checkout root, run::

    python -m tests.signature_check.check [--ci]

It reads the installed package's surface and its declared ``__version__``, finds the highest
final ``v*`` tag reachable from ``HEAD``, reads that tag's surface from its source, and fails
naming every breaking change unless the declared version is a new major. With no final tag
it passes saying there is no release to compare against. When the tags can't be listed (no
git, no checkout, a shallow clone) it passes saying why, or fails with ``--ci``, which only
CI passes. A pass goes to stdout with exit 0, a failure to stderr with exit 1. Importing this
module only defines names.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from tests.signature_check.baseline import (
    BaselineError,
    GitRunner,
    Launcher,
    NoBaseline,
    ReadFailure,
    find_and_read_release,
    git_runner,
    launch_child,
    read_current,
)
from tests.signature_check.rule import invalid_version, judge
from tests.signature_check.versions import read_version

FAILED = "signature check failed: "


def run(  # noqa: PLR0913 -- each seam is a keyword the tests replace
    root: Path,
    *,
    ci: bool,
    git: GitRunner | None = None,
    launch: Launcher = launch_child,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Run the check on the checkout at ``root`` and print its outcome.

    Args:
        root: The checkout root, where git runs.
        ci: Whether a baseline that can't be looked for fails rather than passes.
        git: Runs one git command; ``git`` in ``root`` when None.
        launch: Reads a surface from a source directory, or the installed one for None.
        out: Where a pass is written; stdout when None.
        err: Where a failure is written; stderr when None.

    Returns:
        0 on a pass, 1 on a failure.
    """
    stdout = sys.stdout if out is None else out
    stderr = sys.stderr if err is None else err
    try:
        current = read_current(launch)
    except ReadFailure as error:
        stderr.write(f"{FAILED}{error}\n")
        return 1
    if read_version(current.version) is None:
        stderr.write(f"{invalid_version(current.version)}\n")
        return 1
    try:
        release = find_and_read_release(git or git_runner(root), launch, ci=ci)
    except (BaselineError, ReadFailure) as error:
        stderr.write(f"{FAILED}{error}\n")
        return 1
    if isinstance(release, NoBaseline):
        stdout.write(f"signature check: no baseline, nothing compared: {release.reason}\n")
        return 0
    verdict = judge(release, current)
    (stdout if verdict.passed else stderr).writelines(f"{line}\n" for line in verdict.lines)
    return 0 if verdict.passed else 1


def main(argv: Sequence[str] | None = None) -> int:
    """Run the check on the current directory, with ``--ci`` the only option.

    Returns:
        The exit status.
    """
    parser = argparse.ArgumentParser(
        prog="python -m tests.signature_check.check",
        description="Fail on a breaking public signature change outside a new major.",
    )
    parser.add_argument(
        "--ci", action="store_true", help="fail, rather than pass, when the tags can't be listed"
    )
    args = parser.parse_args(argv)
    return run(Path.cwd(), ci=bool(args.ci))


if __name__ == "__main__":
    sys.exit(main())
