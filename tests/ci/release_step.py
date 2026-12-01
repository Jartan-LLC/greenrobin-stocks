"""Run `release.yml`'s Create GitHub Release step against stubs, for the tests of `tests/ci/`.

The step runs as the runner runs it, with ``bash -e``, and stubs first on
``PATH``: a ``gh`` that logs every call, answers ``run list`` from a list of
responses, copies fixture files on ``run download`` and lists the given
Releases, and a ``sleep`` that logs and returns at once. Any other ``gh`` call
exits 2. Nothing reaches the network.
"""

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from workflow_text import step_script

# A test file that runs a workflow step under bash puts this marker in its pytestmark. On
# Windows a bare "bash" starts the WSL launcher, not Git Bash, and the steps run only on a
# Linux runner.
posix_shell = pytest.mark.skipif(
    sys.platform == "win32", reason="runs a Linux-runner workflow step under bash"
)

SHA = "0123456789abcdef0123456789abcdef01234567"
WHEEL = "greenrobin_stocks-4.0.0-py3-none-any.whl"
SDIST = "greenrobin_stocks-4.0.0.tar.gz"
# Builds that both copies of the dist-shape check, in publish-pypi.yml and release.yml,
# must refuse.
WRONG_FILES = [
    pytest.param((WHEEL, SDIST, "extra.txt"), id="an extra file"),
    pytest.param((WHEEL, "greenrobin_stocks-4.0.1-py3-none-any.whl", SDIST), id="two wheels"),
    pytest.param((WHEEL,), id="no sdist"),
    pytest.param(
        (SDIST, "greenrobin_stocks-4.0.0-cp313-cp313-linux_x86_64.whl"),
        id="no py3-none-any wheel",
    ),
]

# Calls are logged one per line, arguments separated by a tab.
GH = r"""#!/usr/bin/env bash
(IFS=$'\t'; printf '%s\n' "$*") >>"$CALLS"
case "$1 $2" in
    "release view") exit "$VIEW_STATUS" ;;
    "run list")
        [ -s "$RESPONSES" ] || exit 0
        line=$(head -n 1 "$RESPONSES")
        tail -n +2 "$RESPONSES" >"$RESPONSES.rest"
        mv "$RESPONSES.rest" "$RESPONSES"
        [ "$line" != fail ] || exit 1
        printf '%s\n' "$line"
        ;;
    "run download")
        while [ $# -gt 0 ]; do
            if [ "$1" = --dir ]; then dir=$2; fi
            shift
        done
        mkdir -p "$dir"
        cp "$ARTIFACT"/* "$dir"/
        ;;
    "release list") printf '%s' "$TAGS" ;;
    "release create") shift 2; printf '%s\n' "$@" >"$CREATED" ;;
    *) echo "unexpected: gh $*" >&2; exit 2 ;;
esac
"""

SLEEP = """#!/usr/bin/env bash
printf '%s\\n' "$*" >>"$SLEEPS"
"""


@dataclass
class Step:
    returncode: int
    output: list[str]
    calls: list[list[str]]
    sleeps: list[str]
    created: list[str] | None
    work: Path

    def commands(self) -> list[str]:
        return [" ".join(call[:2]) for call in self.calls]


def _write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def artifact(tmp_path: Path, *names: str) -> Path:
    """A ``dist`` artifact holding synthetic files under these names."""
    directory = tmp_path / "artifact"
    directory.mkdir(exist_ok=True)
    for name in names:
        (directory / name).write_bytes(f"synthetic {name}\n".encode())
    return directory


@dataclass(frozen=True)
class Given:
    """What the step finds: the tag, the notes job's outputs, the artifact and the Releases."""

    tag: str = "v4.0.0"
    files: tuple[str, ...] = (WHEEL, SDIST)
    released: bool = False
    releases: tuple[str, ...] = ()
    prerelease: str = "false"
    notes_source: str = "generated"
    notes: str = ""


def run_step(tmp_path: Path, responses: list[str], given: Given | None = None) -> Step:
    given = given or Given()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    _write_executable(bin_dir / "gh", GH)
    _write_executable(bin_dir / "sleep", SLEEP)
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    script = tmp_path / "step.sh"
    script.write_text(step_script("release.yml", "Create GitHub Release"), encoding="utf-8")
    log = {name: tmp_path / name for name in ("calls", "sleeps", "created", "responses")}
    for name in ("calls", "sleeps", "created"):
        log[name].unlink(missing_ok=True)
    log["responses"].write_text("".join(f"{r}\n" for r in responses), encoding="utf-8")
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "CALLS": str(log["calls"]),
        "SLEEPS": str(log["sleeps"]),
        "CREATED": str(log["created"]),
        "RESPONSES": str(log["responses"]),
        "ARTIFACT": str(artifact(tmp_path, *given.files)),
        "VIEW_STATUS": "0" if given.released else "1",
        "TAGS": "".join(f"{tag}\n" for tag in given.releases),
        "GITHUB_REF_NAME": given.tag,
        "GITHUB_SHA": SHA,
        "WAIT_SECONDS": "5",
        "POLL_SECONDS": "1",
        "NOTES_SOURCE": given.notes_source,
        "NOTES": given.notes,
        "PRERELEASE": given.prerelease,
        "RUNNER_TEMP": str(tmp_path),
    }
    result = subprocess.run(  # noqa: S603 -- fixed interpreter, test-owned script
        ["bash", "-e", str(script)],  # noqa: S607 -- the runner's bash, as the step uses
        capture_output=True,
        text=True,
        check=False,
        env=env,
        cwd=work,
    )
    assert "unexpected: gh" not in result.stderr

    def read(name: str) -> list[str]:
        return log[name].read_text(encoding="utf-8").splitlines() if log[name].exists() else []

    return Step(
        returncode=result.returncode,
        output=result.stdout.splitlines(),
        calls=[line.split("\t") for line in read("calls")],
        sleeps=read("sleeps"),
        created=read("created") if log["created"].exists() else None,
        work=work,
    )
