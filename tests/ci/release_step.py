"""Run `release.yml`'s two release steps against stubs, for the tests of `tests/ci/`.

The assets job's Find the tag's published files step runs first, in its own
working directory holding only ``ci/dist_shape.py`` as its sparse checkout does;
if it succeeds, the release job's Create GitHub Release step runs in another,
given the outputs the first wrote to ``$GITHUB_OUTPUT``. Each runs as the runner
runs it, with ``bash -e``, and stubs first on ``PATH``: a ``gh`` that logs every
call, answers ``run list`` from a list of responses, copies fixture files on
``run download``, finds the tag's own Release in the given state, exits with the
given status on ``release delete`` and lists the given Releases, a ``sleep`` that
logs and returns at once, and a ``python3`` that runs the test's interpreter. Any
other ``gh`` call exits 2. Nothing reaches the network.
"""

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pytest
from workflow_text import step_script

from tests.support import posix_only

# A test file that runs a workflow step under bash puts this marker in its pytestmark. On
# Windows a bare "bash" starts the WSL launcher, not Git Bash, and the steps run only on a
# Linux runner.
posix_shell = posix_only("runs a Linux-runner workflow step under bash, or make")

SHA = "0123456789abcdef0123456789abcdef01234567"
WHEEL = "greenrobin_stocks-4.0.0-py3-none-any.whl"
SDIST = "greenrobin_stocks-4.0.0.tar.gz"
# Builds that the dist-shape check, ci/dist_shape.py, refuses.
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
    "release view")
        case "$RELEASE_STATE" in
            draft) echo true ;;
            published) echo false ;;
            *) echo "release not found" >&2; exit 1 ;;
        esac
        ;;
    "release delete") exit "$DELETE_STATUS" ;;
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

PYTHON3 = """#!/usr/bin/env bash
exec "$REAL_PYTHON" "$@"
"""

RELEASE = "release.yml"
ASSETS_STEP = "Find the tag's published files"
RELEASE_STEP = "Create GitHub Release"
SHAPE_CHECK = Path(__file__).resolve().parents[2] / "ci" / "dist_shape.py"
# The release step's environment variable for each assets job output, as its env: maps them.
_NEEDS = {"RUN_ID": "run", "WHEEL": "wheel", "SDIST": "sdist"}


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
    """What the step finds: the tag, the notes job's outputs, the artifact and the Releases.

    ``release_state`` is the state of the tag's own Release, and ``delete_status`` the exit
    status of ``gh release delete``.
    """

    tag: str = "v4.0.0"
    files: tuple[str, ...] = (WHEEL, SDIST)
    release_state: Literal["none", "draft", "published"] = "none"
    delete_status: int = 0
    releases: tuple[str, ...] = ()
    prerelease: str = "false"
    notes_source: str = "generated"
    notes: str = ""


def _environment(tmp_path: Path, responses: list[str], given: Given) -> dict[str, str]:
    """Write the stubs and fresh logs, and return the environment both steps run with."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name, text in (("gh", GH), ("sleep", SLEEP), ("python3", PYTHON3)):
        _write_executable(bin_dir / name, text)
    for name in ("calls", "sleeps", "created", "outputs"):
        (tmp_path / name).unlink(missing_ok=True)
    (tmp_path / "responses").write_text("".join(f"{r}\n" for r in responses), encoding="utf-8")
    return {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "REAL_PYTHON": sys.executable,
        "CALLS": str(tmp_path / "calls"),
        "SLEEPS": str(tmp_path / "sleeps"),
        "CREATED": str(tmp_path / "created"),
        "RESPONSES": str(tmp_path / "responses"),
        "GITHUB_OUTPUT": str(tmp_path / "outputs"),
        "ARTIFACT": str(artifact(tmp_path, *given.files)),
        "RELEASE_STATE": given.release_state,
        "DELETE_STATUS": str(given.delete_status),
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


def _run(step: str, work: Path, env: dict[str, str]) -> tuple[int, list[str]]:
    """Run a step in ``work``; return its exit status and its lines, stderr merged in order."""
    work.mkdir(exist_ok=True)
    script = work.parent / f"{work.name}.sh"
    script.write_text(step_script(RELEASE, step), encoding="utf-8")
    result = subprocess.run(  # noqa: S603 -- fixed interpreter, test-owned script
        ["bash", "-e", str(script)],  # noqa: S607 -- the runner's bash, as the step uses
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
        env=env,
        cwd=work,
    )
    assert "unexpected: gh" not in result.stdout
    return result.returncode, result.stdout.splitlines()


def _step(tmp_path: Path, returncode: int, output: list[str]) -> Step:
    def read(name: str) -> list[str]:
        path = tmp_path / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    return Step(
        returncode=returncode,
        output=output,
        calls=[line.split("\t") for line in read("calls")],
        sleeps=read("sleeps"),
        created=read("created") if (tmp_path / "created").exists() else None,
        work=tmp_path / "work",
    )


def _release(tmp_path: Path, env: dict[str, str], outputs: dict[str, str]) -> tuple[int, list[str]]:
    needs = {env_name: outputs.get(output, "") for env_name, output in _NEEDS.items()}
    return _run(RELEASE_STEP, tmp_path / "work", {**env, **needs})


def run_step(tmp_path: Path, responses: list[str], given: Given | None = None) -> Step:
    """Run the assets step and, if it succeeds, the release step with the outputs it wrote."""
    env = _environment(tmp_path, responses, given or Given())
    assets = tmp_path / "assets_job"
    (assets / "ci").mkdir(parents=True, exist_ok=True)
    shutil.copy(SHAPE_CHECK, assets / "ci" / SHAPE_CHECK.name)
    returncode, output = _run(ASSETS_STEP, assets, env)
    if returncode == 0:
        written = (tmp_path / "outputs").read_text(encoding="utf-8").splitlines()
        outputs = dict(line.split("=", 1) for line in written)
        returncode, more = _release(tmp_path, env, outputs)
        output += more
    return _step(tmp_path, returncode, output)


def run_release_step(tmp_path: Path, outputs: dict[str, str], given: Given | None = None) -> Step:
    """Run the release step alone, given the assets job's outputs (``run``, ``wheel``, ``sdist``)."""
    env = _environment(tmp_path, [], given or Given())
    return _step(tmp_path, *_release(tmp_path, env, outputs))
