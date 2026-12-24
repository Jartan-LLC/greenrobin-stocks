"""Tests for `pages.yml`: which tag's docs it deploys, when it runs, and its permissions.

They also check that neither its docs job nor `ci.yml`'s, which installs the same way,
builds the package.

The tag job's Find the highest full-release tag step runs as the runner runs it,
under ``bash -e``, in a directory holding copies of ``ci/release_notes.py`` and
``ci/versions.py``, with stubs first on ``PATH``: a ``gh`` that logs each call and
answers ``api`` with a test-given tag list (or fails when told to), and a
``python3`` that runs the test's interpreter. Any other ``gh`` call exits 2. Nothing
reaches the network. The rest is read as text.
"""

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from release_step import PYTHON3, posix_shell
from workflow_text import job_block, job_permissions, step_script, top_block, workflow_lines

pytestmark = [pytest.mark.unit, posix_shell]

PAGES = "pages.yml"
STEP = "Find the highest full-release tag"
ROOT = Path(__file__).resolve().parents[2]
SCAFFOLD = ROOT / "docs" / "scaffold.md"
REPOSITORY = "owner/greenrobin-stocks"

# Calls are logged one per line, arguments separated by a tab.
GH = r"""#!/usr/bin/env bash
(IFS=$'\t'; printf '%s\n' "$*") >>"$CALLS"
if [ "$1" = api ]; then
    [ "$LIST_STATUS" = 0 ] || exit "$LIST_STATUS"
    printf '%s' "$TAGS"
    exit 0
fi
echo "unexpected: gh $*" >&2
exit 2
"""


@dataclass
class Resolved:
    returncode: int
    output: list[str]
    written: str
    calls: list[list[str]]


def _write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def resolve(
    tmp_path: Path,
    tags: list[str],
    *,
    list_status: int = 0,
    event: str = "push",
    ref_name: str = "v4.0.0",
) -> Resolved:
    """Run the step given the repository's tags and the event that started the run."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_executable(bin_dir / "gh", GH)
    _write_executable(bin_dir / "python3", PYTHON3)
    work = tmp_path / "work"
    (work / "ci").mkdir(parents=True)
    for name in ("release_notes.py", "versions.py"):
        shutil.copy(ROOT / "ci" / name, work / "ci" / name)
    script = tmp_path / "step.sh"
    script.write_text(step_script(PAGES, STEP), encoding="utf-8")
    outputs = tmp_path / "outputs"
    outputs.touch()
    calls = tmp_path / "calls"
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "REAL_PYTHON": sys.executable,
        "CALLS": str(calls),
        "TAGS": "".join(f"{tag}\n" for tag in tags),
        "LIST_STATUS": str(list_status),
        "GITHUB_OUTPUT": str(outputs),
        "GITHUB_REPOSITORY": REPOSITORY,
        "GITHUB_EVENT_NAME": event,
        "GITHUB_REF_NAME": ref_name,
        "GH_TOKEN": "synthetic-token",
    }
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
    logged = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return Resolved(
        returncode=result.returncode,
        output=result.stdout.splitlines(),
        written=outputs.read_text(encoding="utf-8"),
        calls=[line.split("\t") for line in logged],
    )


def test_runs_on_v_tags_and_by_hand_only() -> None:
    block = [line for line in top_block(PAGES, "on") if not line.lstrip().startswith("#")]
    assert block == ["on:", "  push:", '    tags: ["v*"]', "  workflow_dispatch:"]


@pytest.mark.parametrize(
    ("tags", "want", "event", "ref_name"),
    [
        pytest.param(["v4.9.0", "v4.10.0"], "v4.10.0", "push", "v4.10.0", id="4.10 above 4.9"),
        pytest.param(
            ["v4.0.0", "v4.1.0-rc.1", "v4.1.0rc1", "v4.1.0.dev1"],
            "v4.0.0",
            "push",
            "v4.1.0-rc.1",
            id="pre-releases skipped",
        ),
        pytest.param(["v4.1.0", "v4.0.1"], "v4.1.0", "push", "v4.0.1", id="lower tag pushed"),
        pytest.param(["weekly", "vnext", "v4.0.0"], "v4.0.0", "push", "v4.0.0", id="non-version"),
        pytest.param(
            ["v4.0.0", "v5-wip", "v4-docs"], "v4.0.0", "push", "v5-wip", id="v-digit non-version"
        ),
        pytest.param(
            ["v4.0.0", "v4.1.0", "v4.2.0-rc.1"],
            "v4.1.0",
            "workflow_dispatch",
            "main",
            id="manual run",
        ),
    ],
)
def test_deploys_the_highest_full_release(
    tmp_path: Path, tags: list[str], want: str, event: str, ref_name: str
) -> None:
    resolved = resolve(tmp_path, tags, event=event, ref_name=ref_name)
    assert resolved.returncode == 0, resolved.output
    assert resolved.written == f"tag={want}\n"
    assert f"Deploying the docs site from {want}" in resolved.output


def test_reads_every_page_of_the_tag_list(tmp_path: Path) -> None:
    resolved = resolve(tmp_path, ["v4.0.0"])
    assert resolved.calls == [["api", "--paginate", f"repos/{REPOSITORY}/tags", "--jq", ".[].name"]]


@pytest.mark.parametrize(
    "tags",
    [
        pytest.param([], id="no tags"),
        pytest.param(["v4.0.0-rc.1", "vnext", "v5-wip"], id="no full release"),
    ],
)
def test_no_full_release_deploys_nothing(tmp_path: Path, tags: list[str]) -> None:
    resolved = resolve(tmp_path, tags)
    assert resolved.returncode != 0
    assert "::error::No full-release v* tag exists, so there is nothing to deploy" in (
        resolved.output
    )
    assert resolved.written == ""


def test_a_failed_tag_listing_deploys_nothing(tmp_path: Path) -> None:
    resolved = resolve(tmp_path, ["v4.0.0"], list_status=1)
    assert resolved.returncode != 0
    assert "::error::Could not list the repository's tags" in resolved.output
    assert resolved.written == ""


def test_the_build_checks_out_the_resolved_tag() -> None:
    tag = job_block(PAGES, "tag")
    assert "    needs: visibility" in tag
    assert "    if: needs.visibility.outputs.public == 'true'" in tag
    assert job_permissions(tag) == {"contents": "read"}
    assert "      tag: ${{ steps.highest.outputs.tag }}" in tag
    docs = job_block(PAGES, "docs")
    assert "    needs: tag" in docs
    assert not [line for line in docs if line.startswith("    if:")]
    assert "          ref: refs/tags/${{ needs.tag.outputs.tag }}" in docs


def test_the_deploy_job_and_the_workflow_keep_their_permissions() -> None:
    assert job_permissions(job_block(PAGES, "deploy")) == {"pages": "write", "id-token": "write"}
    assert "permissions: {}" in workflow_lines(PAGES)
    assert top_block(PAGES, "concurrency") == [
        "concurrency:",
        "  group: pages",
        "  cancel-in-progress: false",
    ]


@pytest.mark.parametrize("workflow", [PAGES, "ci.yml"])
def test_the_docs_jobs_install_without_building_the_package(workflow: str) -> None:
    # Installing the project would build it with a build backend nothing hash-checks.
    syncs = [line.strip() for line in job_block(workflow, "docs") if "uv sync" in line]
    assert syncs == ["- run: uv sync --locked --all-groups --no-install-project"]


def _paragraph_from(lines: list[str], start: int) -> str:
    """Join the lines from ``lines[start]`` up to the next blank line or list item."""
    taken = [lines[start]]
    for line in lines[start + 1 :]:
        if not line.strip() or line.startswith("- "):
            break
        taken.append(line.strip())
    return " ".join(taken)


def test_the_workflow_guide_says_the_site_comes_from_release_tags() -> None:
    lines = SCAFFOLD.read_text(encoding="utf-8").splitlines()
    (at,) = [i for i, line in enumerate(lines) if line.startswith("- `pages.yml` ")]
    bullet = _paragraph_from(lines, at)
    assert "highest full-release `v*` tag" in bullet
    assert "never from `main`" in bullet
    assert "pushes to `main`" not in bullet
    publishing = lines.index("## Publishing")
    opening = next(i for i in range(publishing + 1, len(lines)) if lines[i].strip())
    paragraph = _paragraph_from(lines, opening)
    assert "`pages.yml`" in paragraph
    assert "highest full-release `v*` tag" in paragraph
