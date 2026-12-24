"""Tests for the files `release.yml` attaches to a Release, and when it creates none.

The assets job waits for the tag's `publish-pypi.yml` push run and checks that
run's ``dist`` artifact with ``ci/dist_shape.py``; the release job downloads the
artifact again and attaches the two files the assets job named. Each test runs
the two steps against `release_step`'s stubs.
"""

import hashlib
from pathlib import Path

import pytest
from release_step import (
    SDIST,
    SHA,
    WHEEL,
    WRONG_FILES,
    Given,
    posix_shell,
    run_release_step,
    run_step,
)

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
        "run list",
        "run download",
        "release view",
        "run download",
        "release list",
        "release create",
    ]
    assert step.calls[0] == [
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
    download = ["run", "download", "42", "--name", "dist", "--dir", "assets"]
    assert step.calls[1] == step.calls[3] == download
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
    assert step.calls[0][7] == "v4.0.0-rc.1"


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "skipped"])
def test_a_publish_that_didnt_succeed_creates_no_release(tmp_path: Path, conclusion: str) -> None:
    step = run_step(tmp_path, [f"9 completed {conclusion}", "9 completed success"])
    assert step.returncode == 1
    assert f"publish-pypi.yml run 9 concluded {conclusion}" in step.output
    assert step.output[-1] == NO_RELEASE.format(tag="v4.0.0")
    assert step.commands() == ["run list"]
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
    assert step.commands() == ["run list"] * 6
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


VIEW_RELEASE = ["release", "view", "v4.0.0", "--json", "isDraft", "--jq", ".isDraft"]


def test_a_published_release_is_left_as_it_is(tmp_path: Path) -> None:
    step = run_step(tmp_path, ["1 completed success"], Given(release_state="published"))
    assert step.returncode == 0
    assert step.calls[2:] == [VIEW_RELEASE]
    assert step.sleeps == []
    assert step.created is None


def test_a_re_run_replaces_the_draft_a_cancelled_upload_left(tmp_path: Path) -> None:
    step = run_step(tmp_path, ["1 completed success"], Given(release_state="draft"))
    assert step.returncode == 0, step.output
    assert step.calls[2:4] == [VIEW_RELEASE, ["release", "delete", "v4.0.0", "--yes"]]
    notice = "::notice::v4.0.0 has a draft release; deleting it to create the release again"
    assert notice in step.output
    assert step.created is not None
    assert step.created[:3] == ["v4.0.0", f"assets/{WHEEL}", f"assets/{SDIST}"]
    assert "--latest" in step.created


def test_a_failed_draft_delete_creates_no_release(tmp_path: Path) -> None:
    step = run_step(
        tmp_path, ["1 completed success"], Given(release_state="draft", delete_status=1)
    )
    assert step.returncode == 1
    assert step.calls[2:] == [VIEW_RELEASE, ["release", "delete", "v4.0.0", "--yes"]]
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
def test_bad_notes_create_no_release(tmp_path: Path, given: Given, error: str) -> None:
    step = run_step(tmp_path, ["1 completed success"], given)
    assert step.returncode == 1
    assert step.commands()[2:] == ["release view"]
    assert f"::error::{error}" in step.output
    assert step.created is None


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
    found = " ".join(sorted(f"assets/{f}" for f in files))
    assert [line for line in step.output if line.startswith("::error::")] == [
        f"::error::Expected one py3-none-any wheel and one sdist in assets/, found: {found}"
    ]
    assert step.commands() == ["run list", "run download"]
    assert step.created is None


@pytest.mark.parametrize(
    ("wheel", "sdist"),
    [
        pytest.param("", "", id="no names"),
        pytest.param("greenrobin_stocks-4.0.1-py3-none-any.whl", SDIST, id="a wheel not there"),
        pytest.param(WHEEL, "greenrobin_stocks-4.0.1.tar.gz", id="an sdist not there"),
    ],
)
def test_the_release_job_refuses_files_the_assets_job_did_not_check(
    tmp_path: Path, wheel: str, sdist: str
) -> None:
    step = run_release_step(tmp_path, {"run": "7", "wheel": wheel, "sdist": sdist})
    assert step.returncode == 1
    assert step.output[-1] == (
        f"::error::Run 7's dist artifact doesn't hold the files the assets job checked "
        f"({wheel}, {sdist})"
    )
    assert step.commands() == ["release view", "run download"]
    assert step.calls[1] == ["run", "download", "7", "--name", "dist", "--dir", "assets"]
    assert step.created is None
