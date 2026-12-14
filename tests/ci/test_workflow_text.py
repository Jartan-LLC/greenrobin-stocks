"""Tests that `workflow_text`'s section finders name a missing section and the file it is missing from.

Each finder reads a planted workflow in ``tmp_path``, which stands in for
``.github/workflows`` through the module's ``WORKFLOWS`` constant.
"""

import re
from pathlib import Path

import pytest
import workflow_text
from workflow_text import (
    MissingSectionError,
    find_line,
    job_block,
    job_permissions,
    job_steps,
    step_script,
    top_block,
)

pytestmark = pytest.mark.unit

NAME = "planted.yml"
# A job key under `on:` comes before `jobs:`, so a search for a job that starts at the top
# of the file would find the wrong line. The `Check` step has no `run: |`; the next step has
# one, which is outside `Check`'s bounds.
WORKFLOW = """\
name: Planted
on:
  build:
    types: [created]
jobs:
  build:
    runs-on: ubuntu-24.04
    steps:
      - name: Check
        uses: actions/checkout@0000000000000000000000000000000000000000 # v1.0.0
      - name: Build
        run: |
          make build
"""


@pytest.fixture
def planted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Make the finders read ``tmp_path`` as the workflows directory."""
    monkeypatch.setattr(workflow_text, "WORKFLOWS", tmp_path)
    return tmp_path


def plant(directory: Path, text: str) -> None:
    """Write ``text`` as the planted workflow."""
    (directory / NAME).write_text(text, encoding="utf-8")


def missing(source: str, line: str) -> str:
    """Return the pattern matching exactly the error for ``line`` missing from ``source``."""
    return f"^{re.escape(f'{source}: no {line!r} line')}$"


def test_the_error_is_a_value_error() -> None:
    assert issubclass(MissingSectionError, ValueError)


def test_find_line_returns_the_first_match() -> None:
    assert find_line(["a", "b", "a"], "a", "src") == 0


def test_find_line_searches_from_start() -> None:
    assert find_line(["a", "b", "a"], "a", "src", start=1) == 2


def test_find_line_stops_before_end() -> None:
    with pytest.raises(MissingSectionError, match=missing("src", "b")):
        find_line(["a", "b"], "b", "src", end=1)


def test_find_line_names_a_line_missing_from_the_whole_list() -> None:
    with pytest.raises(MissingSectionError, match=missing("src", "c")):
        find_line(["a", "b"], "c", "src")


def test_top_block_names_a_missing_key(planted: Path) -> None:
    plant(planted, WORKFLOW)
    with pytest.raises(MissingSectionError, match=missing(NAME, "env:")):
        top_block(NAME, "env")


def test_job_block_names_a_missing_jobs_key(planted: Path) -> None:
    plant(planted, WORKFLOW.replace("jobs:\n", "other:\n"))
    with pytest.raises(MissingSectionError, match=missing(NAME, "jobs:")):
        job_block(NAME, "build")


def test_job_block_names_a_missing_job(planted: Path) -> None:
    plant(planted, WORKFLOW)
    with pytest.raises(MissingSectionError, match=missing(NAME, "  deploy:")):
        job_block(NAME, "deploy")


def test_job_block_finds_the_job_under_jobs(planted: Path) -> None:
    plant(planted, WORKFLOW)
    assert job_block(NAME, "build")[1] == "    runs-on: ubuntu-24.04"


def test_job_steps_names_a_missing_steps_key(planted: Path) -> None:
    plant(planted, WORKFLOW)
    block = [line for line in job_block(NAME, "build") if line != "    steps:"]
    with pytest.raises(MissingSectionError, match=missing("job build", "    steps:")):
        job_steps(block)


def test_job_permissions_names_a_missing_permissions_key(planted: Path) -> None:
    plant(planted, WORKFLOW)
    with pytest.raises(MissingSectionError, match=missing("job build", "    permissions:")):
        job_permissions(job_block(NAME, "build"))


def test_step_script_names_a_missing_step(planted: Path) -> None:
    plant(planted, WORKFLOW)
    with pytest.raises(MissingSectionError, match=missing(NAME, "      - name: Deploy")):
        step_script(NAME, "Deploy")


def test_step_script_names_a_step_without_a_run_script(planted: Path) -> None:
    plant(planted, WORKFLOW)
    with pytest.raises(
        MissingSectionError, match=missing(f"{NAME} step 'Check'", "        run: |")
    ):
        step_script(NAME, "Check")


def test_step_script_returns_the_step_s_script(planted: Path) -> None:
    plant(planted, WORKFLOW)
    assert step_script(NAME, "Build") == "make build\n"
