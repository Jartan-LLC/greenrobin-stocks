"""Tests for which full release `release.yml` marks Latest, which the Pages workflow serves.

The release job runs no repository code, so the rule lives in its Create GitHub
Release step. Each test runs that step against `release_step`'s stubs, given the
Releases that exist and a publish run that succeeded.
"""

from pathlib import Path

import pytest
from release_step import Given, posix_shell, run_step

pytestmark = [pytest.mark.unit, posix_shell]


def created_and_output(tmp_path: Path, tag: str, releases: list[str]) -> tuple[list[str], str]:
    """Returns the arguments ``gh release create`` got, and the step's output."""
    step = run_step(tmp_path, ["1 completed success"], Given(tag=tag, releases=tuple(releases)))
    assert step.returncode == 0, step.output
    assert step.created is not None
    return step.created, "\n".join(step.output)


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
    args, _ = created_and_output(tmp_path, tag, releases)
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
    _, output = created_and_output(tmp_path, tag, releases)
    assert notice in output.splitlines()
