"""Tests for `ci/versions.py`'s command line, which takes no arguments.

The module is imported, not run: `release_notes.py` reads `is_prerelease` from it.
Run as a script, it refuses every argument with exit 2, so a caller of its removed
`--image-tags` mode fails instead of exiting 0 with nothing printed.
"""

import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[2] / "ci" / "versions.py"


def run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 -- fixed interpreter and script, test-owned arguments
        [sys.executable, str(SCRIPT), *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_removed_mode_is_an_unknown_argument() -> None:
    result = run("--image-tags", "4.0.0")
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == "usage: versions.py takes no arguments, got: --image-tags 4.0.0\n"


@pytest.mark.parametrize(
    ("args", "stderr"),
    [
        pytest.param(
            ["1.2.0"], "usage: versions.py takes no arguments, got: 1.2.0\n", id="a version"
        ),
        pytest.param(
            ["--image-tags"],
            "usage: versions.py takes no arguments, got: --image-tags\n",
            id="the removed flag alone",
        ),
        pytest.param(["--help"], "usage: versions.py takes no arguments, got: --help\n", id="help"),
    ],
)
def test_any_argument_exits_2_with_usage(args: list[str], stderr: str) -> None:
    result = run(*args)
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == stderr


def test_no_argument_exits_0_with_nothing_printed() -> None:
    result = run()
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""
