"""Tests for the files `release.yml` attaches to a Release, and when it creates none.

The Create GitHub Release step waits for the tag's `publish-pypi.yml` push run
and attaches that run's ``dist`` artifact. Each test runs the step against
`release_step`'s stubs.
"""

import hashlib
from pathlib import Path

import pytest
from release_step import SDIST, SHA, WHEEL, WRONG_FILES, Given, posix_shell, run_step

pytestmark = [pytest.mark.unit, posix_shell]

JQ = r'.[] | "\(.databaseId) \(.status) \(.conclusion)"'
NO_RELEASE = (
    "::error::No successful publish-pypi.yml push run was found for {tag}, "
    "so no Release was created. Once the tag's publish-pypi.yml run has succeeded, "
    "re-run this run's failed jobs; if it had already succeeded, "
    "follow RELEASING.md's If a run fails."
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
    assert step.output[-1] == NO_RELEASE.format(tag="v4.0.0")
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
    assert step.output[-1] == NO_RELEASE.format(tag="v4.0.0")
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


def test_changelog_notes_go_to_the_release_as_a_notes_file(tmp_path: Path) -> None:
    notes = "### Added\n\n- The support contract."
    step = run_step(tmp_path, ["1 completed success"], Given(notes_source="changelog", notes=notes))
    assert step.returncode == 0, step.output
    assert step.created == [
        "v4.0.0",
        f"assets/{WHEEL}",
        f"assets/{SDIST}",
        "--title",
        "v4.0.0",
        "--notes-file",
        str(tmp_path / "notes.md"),
        "--latest",
        "--verify-tag",
    ]
    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == f"{notes}\n"


@pytest.mark.parametrize(
    ("given", "error"),
    [
        pytest.param(Given(notes_source=""), "The notes job set no notes source", id="no source"),
        pytest.param(
            Given(notes_source="changelog"),
            "The notes job passed no notes",
            id="changelog without notes",
        ),
    ],
)
def test_bad_notes_fail_before_the_wait(tmp_path: Path, given: Given, error: str) -> None:
    step = run_step(tmp_path, ["1 completed success"], given)
    assert step.returncode == 1
    assert step.commands() == ["release view"]
    assert f"::error::{error}" in step.output


def test_an_unset_pre_release_flag_creates_no_release(tmp_path: Path) -> None:
    step = run_step(tmp_path, ["1 completed success"], Given(prerelease=""))
    assert step.returncode == 1
    assert step.output[-1] == "::error::The notes job did not say whether this is a pre-release"
    assert "release create" not in step.commands()
    assert step.created is None


@pytest.mark.parametrize("files", WRONG_FILES)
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
