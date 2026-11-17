"""Tests for which full release `release.yml` marks Latest, which the Pages workflow serves.

The release job runs no repository code, so the rule lives in its Create GitHub
Release step. Each test runs that step's script as the runner does, with
``bash -e``, and a stub ``gh`` first on ``PATH`` that lists the given releases
and records the arguments ``gh release create`` gets.
"""

import os
import subprocess
from pathlib import Path

import pytest
from workflow_text import step_script

pytestmark = pytest.mark.unit

# The step first waits for the tag's publish run and downloads its files: the
# stub reports one successful run and writes a wheel and an sdist.
GH = """\
#!/usr/bin/env bash
case "$1 $2" in
    "release view") exit 1 ;;
    "run list") echo "1 completed success" ;;
    "run download")
        while [ $# -gt 0 ]; do
            if [ "$1" = --dir ]; then dir=$2; fi
            shift
        done
        mkdir -p "$dir"
        touch "$dir/greenrobin_stocks-1.0.0-py3-none-any.whl" "$dir/greenrobin_stocks-1.0.0.tar.gz"
        ;;
    "release list") printf '%s' "$TAGS" ;;
    "release create") shift 2; printf '%s\\n' "$@" >"$CREATED" ;;
    *) echo "unexpected: gh $*" >&2; exit 2 ;;
esac
"""


def run_step(tmp_path: Path, tag: str, releases: list[str]) -> tuple[list[str], str]:
    """Returns the arguments ``gh release create`` got, and the step's output."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(GH, encoding="utf-8")
    gh.chmod(0o755)
    script = tmp_path / "step.sh"
    script.write_text(step_script("release.yml", "Create GitHub Release"), encoding="utf-8")
    created = tmp_path / "created"
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "TAGS": "".join(f"{r}\n" for r in releases),
        "CREATED": str(created),
        "GITHUB_REF_NAME": tag,
        "GITHUB_SHA": "0123456789abcdef0123456789abcdef01234567",
        "WAIT_SECONDS": "5",
        "POLL_SECONDS": "1",
        "NOTES_SOURCE": "generated",
        "PRERELEASE": "false",
        "RUNNER_TEMP": str(tmp_path),
    }
    result = subprocess.run(  # noqa: S603 -- fixed interpreter, test-owned script
        ["bash", "-e", str(script)],  # noqa: S607 -- the runner's bash, as the step uses
        capture_output=True,
        text=True,
        check=False,
        env=env,
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    return created.read_text(encoding="utf-8").splitlines(), result.stdout


@pytest.mark.parametrize(
    ("tag", "releases", "latest"),
    [
        pytest.param("v1.0.0", [], "--latest", id="first release"),
        pytest.param("v1.10.0", ["v1.9.0"], "--latest", id="1.10 above 1.9"),
        pytest.param("v1.9.1", ["v1.10.0", "v1.9.0"], "--latest=false", id="lower after higher"),
        pytest.param("v1.10.0", ["v1.10.0", "v1.9.0"], "--latest", id="re-run of the highest"),
        pytest.param("v2.0.0", ["weekly", "v1.0.0"], "--latest", id="non-version tag"),
        pytest.param("v2.0.0", ["vnext", "v1.0.0"], "--latest", id="v and no digit"),
        pytest.param("vnext", ["v1.0.0"], "--latest=false", id="non-version tag released"),
        pytest.param("vnext", [], "--latest=false", id="non-version tag, no version releases"),
    ],
)
def test_latest_goes_to_the_highest_full_release(
    tmp_path: Path, tag: str, releases: list[str], latest: str
) -> None:
    args, _ = run_step(tmp_path, tag, releases)
    assert [arg for arg in args if arg.startswith("--latest")] == [latest]


NOT_A_VERSION = "::notice::vnext doesn't start with v and a digit, so it is not marked Latest"


@pytest.mark.parametrize(
    ("tag", "releases", "notice"),
    [
        pytest.param(
            "v1.9.1",
            ["v1.10.0"],
            "::notice::v1.10.0 is a higher full release, so v1.9.1 is not marked Latest",
            id="lower after higher",
        ),
        pytest.param("vnext", ["v1.0.0"], NOT_A_VERSION, id="non-version tag released"),
        pytest.param("vnext", [], NOT_A_VERSION, id="non-version tag, no version releases"),
    ],
)
def test_the_notice_says_why_a_release_is_not_latest(
    tmp_path: Path, tag: str, releases: list[str], notice: str
) -> None:
    _, output = run_step(tmp_path, tag, releases)
    assert notice in output.splitlines()
