"""Tests for `release.yml`'s permissions and safety properties, read as text.

The job that writes the Release runs no repository code and checks nothing
out; the notes job, which reads the checkout, and the assets job, which runs
the shape check from a sparse checkout of it alone, hold only read tokens; the
assets job's timeout outlasts its wait for the tag's publish run, whose bound
is defined once.
"""

import pytest
from workflow_text import (
    job_block,
    job_permissions,
    step_script,
    top_block,
    uses_lines,
    workflow_lines,
)

pytestmark = pytest.mark.unit

RELEASE = "release.yml"
STEP = "Create GitHub Release"


def test_the_release_job_writes_releases_and_reads_runs_only() -> None:
    assert job_permissions(job_block(RELEASE, "release")) == {
        "contents": "write",
        "actions": "read",
    }


def test_the_notes_job_only_reads() -> None:
    assert job_permissions(job_block(RELEASE, "notes")) == {"contents": "read"}


def test_the_assets_job_only_reads() -> None:
    assert job_permissions(job_block(RELEASE, "assets")) == {
        "contents": "read",
        "actions": "read",
    }


def test_the_assets_job_checks_out_only_the_shape_check() -> None:
    block = job_block(RELEASE, "assets")
    (checkout,) = [i for i, line in enumerate(block) if "uses: actions/checkout@" in line]
    assert block[checkout + 1 : checkout + 5] == [
        "        with:",
        "          persist-credentials: false",
        "          sparse-checkout: ci/dist_shape.py",
        "          sparse-checkout-cone-mode: false",
    ]
    assert block[checkout + 5].strip() == ""


def test_the_release_job_waits_for_the_notes_and_the_assets() -> None:
    assert "    needs: [notes, assets]" in job_block(RELEASE, "release")


def test_the_release_job_runs_no_repository_code() -> None:
    block = job_block(RELEASE, "release")
    assert [line for line in block if line.startswith("      - ")] == [f"      - name: {STEP}"]
    assert not [line for line in block if "uses:" in line or "checkout" in line.split("#")[0]]
    code = [
        line
        for line in step_script(RELEASE, STEP).splitlines()
        if not line.lstrip().startswith("#")
    ]
    assert [line for line in code if "ci/" in line or "python" in line] == []


def test_the_wait_bound_is_45_minutes_polled_every_30_seconds() -> None:
    block = job_block(RELEASE, "assets")
    assert '          WAIT_SECONDS: "2700"' in block
    assert '          POLL_SECONDS: "30"' in block


def test_the_wait_bound_is_defined_once() -> None:
    lines = workflow_lines(RELEASE)
    assert len([line for line in lines if line.strip().startswith("WAIT_SECONDS:")]) == 1
    assert len([line for line in lines if line.strip().startswith("POLL_SECONDS:")]) == 1


def test_the_job_timeout_outlasts_the_wait() -> None:
    block = job_block(RELEASE, "assets")
    (timeout,) = [line for line in block if line.startswith("    timeout-minutes:")]
    (wait,) = [line for line in block if line.startswith("          WAIT_SECONDS:")]
    minutes = int(timeout.partition(": ")[2])
    assert minutes == 60
    assert minutes * 60 > int(wait.partition(": ")[2].strip('"'))


def test_releases_are_created_one_at_a_time_in_push_order() -> None:
    assert top_block(RELEASE, "concurrency") == [
        "concurrency:",
        "  group: ${{ github.workflow }}",
        "  queue: max",
    ]


def test_every_action_is_pinned_and_nothing_is_suppressed() -> None:
    uses, unpinned = uses_lines(RELEASE)
    assert uses
    assert unpinned == []
    text = "\n".join(workflow_lines(RELEASE))
    for forbidden in ("zizmor: ignore", "secrets.", "PRIVATE_PYPI", "--index"):
        assert forbidden not in text
