"""Read the release workflows as text, for the tests of `tests/ci/`.

The tests use only the standard library and pytest, so a workflow is read by its
lines and indentation, which the workflows keep regular: top-level keys at
column 0, jobs at two spaces, a job's steps at six (``      - ``), a step's keys
at eight and a ``run: |`` body at ten.
"""

import re
import textwrap
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
# An action pinned to a full commit SHA, with the version it is as a comment.
_PINNED = re.compile(r"^ +(- )?uses: [\w.-]+/[\w./-]+@[0-9a-f]{40} # v[\d.]+$")


def workflow_lines(name: str) -> list[str]:
    """Return the lines of ``.github/workflows/<name>``."""
    return (WORKFLOWS / name).read_text(encoding="utf-8").splitlines()


def uses_lines(name: str) -> tuple[list[str], list[str]]:
    """Return a workflow's ``uses:`` lines, and those of them not pinned to a commit SHA."""
    uses = [line for line in workflow_lines(name) if "uses:" in line]
    return uses, [line for line in uses if not _PINNED.match(line)]


def top_block(name: str, key: str) -> list[str]:
    """Return a top-level key's lines, from ``<key>:`` up to the next column-0 line.

    Blank lines are left out.
    """
    lines = workflow_lines(name)
    start = lines.index(f"{key}:")
    block = [lines[start]]
    for line in lines[start + 1 :]:
        if line and not line.startswith(" "):
            break
        if line:
            block.append(line)
    return block


def job_block(name: str, job: str) -> list[str]:
    """Return a job's lines, from its ``  <job>:`` line under ``jobs:`` to the next job.

    The block ends at the next non-blank line indented two spaces or less (the
    next job, or a comment above it), or at the end of the file.
    """
    lines = workflow_lines(name)
    start = lines.index(f"  {job}:", lines.index("jobs:"))
    block = [lines[start]]
    for line in lines[start + 1 :]:
        if line.strip() and len(line) - len(line.lstrip(" ")) <= 2:
            break
        block.append(line)
    return block


def job_steps(block: list[str]) -> list[list[str]]:
    """Split a job block's ``steps:`` into one list of lines per step."""
    steps: list[list[str]] = []
    for line in block[block.index("    steps:") + 1 :]:
        if line.startswith("      - "):
            steps.append([line])
        elif steps:
            steps[-1].append(line)
    return steps


def item_keys(block: list[str], at: int) -> list[str]:
    """Return the stripped lines of the YAML list item opened at ``block[at]``, after its first."""
    indent = len(block[at]) - len(block[at].lstrip())
    lines: list[str] = []
    for line in block[at + 1 :]:
        if not line.strip():
            continue
        if len(line) - len(line.lstrip()) <= indent:
            break
        lines.append(line.strip())
    return lines


def job_permissions(block: list[str]) -> dict[str, str]:
    """Return the ``permissions:`` a job block grants, comments dropped."""
    start = block.index("    permissions:")
    granted: dict[str, str] = {}
    for line in block[start + 1 :]:
        if not line.startswith(" " * 6):
            break
        scope, _, access = line.split("#", 1)[0].strip().partition(": ")
        granted[scope] = access
    return granted


def step_script(name: str, step: str) -> str:
    """Return the ``run: |`` script of the step named ``step``, dedented as bash runs it.

    The step ends at the next non-blank line indented six spaces or less (the next
    step, a comment above it, or the next job).

    Raises:
        ValueError: The step has no ``run: |`` key, at eight spaces, before its end.
    """
    lines = workflow_lines(name)
    start = lines.index(f"      - name: {step}")
    end = next(
        (
            i
            for i in range(start + 1, len(lines))
            if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip(" ")) <= 6
        ),
        len(lines),
    )
    if "        run: |" not in lines[start:end]:
        msg = f"{name}: step {step!r} has no '        run: |' line (eight spaces) before its end"
        raise ValueError(msg)
    run = lines.index("        run: |", start, end)
    body: list[str] = []
    for line in lines[run + 1 :]:
        if line and not line.startswith(" " * 10):
            break
        body.append(line)
    return textwrap.dedent("\n".join(body)) + "\n"
