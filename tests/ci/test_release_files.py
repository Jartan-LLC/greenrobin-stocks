"""Tests for the files `release.yml` attaches to a Release, and when it creates none.

The Create GitHub Release step waits for the tag's `publish-pypi.yml` push run
and attaches that run's ``dist`` artifact. Each test runs the step's script as
the runner does, with ``bash -e``, and stubs first on ``PATH``: a ``gh`` that
logs every call, answers ``run list`` from a list of responses and copies
fixture files on ``run download``, and a ``sleep`` that logs and returns at
once. Any other ``gh`` call exits 2. Nothing reaches the network.
"""

import hashlib
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
from workflow_text import step_script

pytestmark = pytest.mark.unit

SHA = "0123456789abcdef0123456789abcdef01234567"
JQ = r'.[] | "\(.databaseId) \(.status) \(.conclusion)"'
NOT_PUBLISHED = (
    "::error::The distributions for {tag} weren't published, so no Release was created. "
    "Re-run this run's failed jobs once the tag's publish-pypi.yml run has succeeded; "
    "that creates the Release."
)
WHEEL = "greenrobin_stocks-4.0.0-py3-none-any.whl"
SDIST = "greenrobin_stocks-4.0.0.tar.gz"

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


def write_executable(path: Path, text: str) -> None:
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
    """What the step finds: the tag, the notes job's outputs, the artifact, an existing Release."""

    tag: str = "v4.0.0"
    files: tuple[str, ...] = (WHEEL, SDIST)
    released: bool = False
    prerelease: str = "false"
    notes_source: str = "generated"


def run_step(tmp_path: Path, responses: list[str], given: Given | None = None) -> Step:
    given = given or Given()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    write_executable(bin_dir / "gh", GH)
    write_executable(bin_dir / "sleep", SLEEP)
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
        "TAGS": "",
        "GITHUB_REF_NAME": given.tag,
        "GITHUB_SHA": SHA,
        "WAIT_SECONDS": "5",
        "POLL_SECONDS": "1",
        "NOTES_SOURCE": given.notes_source,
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


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_attaches_exactly_the_published_files(tmp_path: Path) -> None:
    step = run_step(tmp_path, ["42 completed success"])
    assert step.returncode == 0, step.output
    assert step.created == [
        "v4.0.0",
        f"assets/{WHEEL}",
        f"assets/{SDIST}",
        "--title",
        "v4.0.0",
        "--generate-notes",
        "--latest",
        "--verify-tag",
    ]
    fixture = tmp_path / "artifact"
    for name in (WHEEL, SDIST):
        assert digest(step.work / "assets" / name) == digest(fixture / name)
    assert step.commands() == [
        "release view",
        "run list",
        "run download",
        "release list",
        "release create",
    ]
    assert step.calls[1] == [
        "run",
        "list",
        "--workflow",
        "publish-pypi.yml",
        "--event",
        "push",
        "--branch",
        "v4.0.0",
        "--commit",
        SHA,
        "--limit",
        "1",
        "--json",
        "databaseId,status,conclusion",
        "--jq",
        JQ,
    ]
    assert step.calls[2] == ["run", "download", "42", "--name", "dist", "--dir", "assets"]
    assert step.sleeps == []


def test_waits_while_the_run_is_missing_queued_waiting_or_running(tmp_path: Path) -> None:
    responses = ["fail", "", "7 in_progress ", "7 waiting ", "7 completed success"]
    step = run_step(tmp_path, responses)
    assert step.returncode == 0, step.output
    assert step.commands().count("run list") == 5
    assert step.sleeps == ["1"] * 4
    assert step.created is not None
    assert step.created[:3] == ["v4.0.0", f"assets/{WHEEL}", f"assets/{SDIST}"]


def test_a_pre_release_carries_the_normalized_file_names(tmp_path: Path) -> None:
    wheel = "greenrobin_stocks-4.0.0rc1-py3-none-any.whl"
    sdist = "greenrobin_stocks-4.0.0rc1.tar.gz"
    step = run_step(
        tmp_path,
        ["3 completed success"],
        Given(tag="v4.0.0-rc.1", files=(wheel, sdist), prerelease="true"),
    )
    assert step.returncode == 0, step.output
    assert step.created == [
        "v4.0.0-rc.1",
        f"assets/{wheel}",
        f"assets/{sdist}",
        "--title",
        "v4.0.0-rc.1",
        "--generate-notes",
        "--prerelease",
        "--verify-tag",
    ]
    assert step.calls[1][7] == "v4.0.0-rc.1"


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "skipped"])
def test_a_publish_that_didnt_succeed_creates_no_release(tmp_path: Path, conclusion: str) -> None:
    step = run_step(tmp_path, [f"9 completed {conclusion}", "9 completed success"])
    assert step.returncode == 1
    assert f"publish-pypi.yml run 9 concluded {conclusion}" in step.output
    assert step.output[-1] == NOT_PUBLISHED.format(tag="v4.0.0")
    assert step.commands() == ["release view", "run list"]
    assert step.sleeps == []
    assert step.created is None


@pytest.mark.parametrize(
    "responses",
    [
        pytest.param(["9 queued "] * 10, id="never completed"),
        pytest.param([], id="never found"),
        pytest.param(["fail"] * 10, id="gh always fails"),
    ],
)
def test_gives_up_after_the_bound_and_creates_no_release(
    tmp_path: Path, responses: list[str]
) -> None:
    step = run_step(tmp_path, responses)
    assert step.returncode == 1
    assert step.commands() == ["release view"] + ["run list"] * 6
    assert step.sleeps == ["1"] * 5
    assert (
        f"no completed publish-pypi.yml push run for v4.0.0 at {SHA} after 6 checks" in step.output
    )
    assert step.output[-1] == NOT_PUBLISHED.format(tag="v4.0.0")
    assert step.created is None


def test_a_re_run_after_the_publish_succeeded_creates_the_release(tmp_path: Path) -> None:
    failed = run_step(tmp_path, ["5 completed failure"])
    assert failed.returncode == 1
    assert failed.created is None
    rerun = run_step(tmp_path, ["5 completed success"])
    assert rerun.returncode == 0, rerun.output
    assert rerun.created is not None
    assert rerun.created[:3] == ["v4.0.0", f"assets/{WHEEL}", f"assets/{SDIST}"]


def test_an_existing_release_is_left_as_it_is(tmp_path: Path) -> None:
    step = run_step(tmp_path, ["1 completed success"], Given(released=True))
    assert step.returncode == 0
    assert step.calls == [["release", "view", "v4.0.0"]]
    assert step.sleeps == []
    assert step.created is None


def test_bad_notes_fail_before_the_wait(tmp_path: Path) -> None:
    step = run_step(tmp_path, ["1 completed success"], Given(notes_source=""))
    assert step.returncode == 1
    assert step.commands() == ["release view"]
    assert "::error::The notes job set no notes source" in step.output


@pytest.mark.parametrize(
    "files",
    [
        pytest.param((WHEEL, SDIST, "extra.txt"), id="an extra file"),
        pytest.param((WHEEL, "greenrobin_stocks-4.0.1-py3-none-any.whl", SDIST), id="two wheels"),
        pytest.param((WHEEL,), id="no sdist"),
        pytest.param(
            (SDIST, "greenrobin_stocks-4.0.0-cp313-cp313-linux_x86_64.whl"),
            id="no py3-none-any wheel",
        ),
    ],
)
def test_a_wrong_set_of_files_creates_no_release(tmp_path: Path, files: tuple[str, ...]) -> None:
    step = run_step(tmp_path, ["1 completed success"], Given(files=files))
    assert step.returncode == 1
    (error,) = [line for line in step.output if line.startswith("::error::")]
    assert error.startswith(
        "::error::Expected one py3-none-any wheel and one sdist in the dist artifact of run 1, found: "
    )
    assert sorted(error.partition("found: ")[2].split()) == sorted(f"assets/{f}" for f in files)
    assert "release create" not in step.commands()
    assert step.created is None
