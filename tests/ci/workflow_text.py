"""Read the release workflows as text, for the tests of `tests/ci/`.

For the tests that assert a workflow's text (comments, exact ``run:`` lines), a
workflow is read by its lines and indentation, which the workflows keep regular: top-level keys at
column 0, jobs at two spaces, a job's steps at six (``      - ``), a step's keys
at eight and a ``run: |`` body at ten. Each finder locates the line that opens its
section with `find_line`, so a missing section raises `MissingSectionError` naming the line
and where it was looked for.
"""

import re
import textwrap
from collections.abc import Sequence
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
# An action pinned to a full commit SHA, with the version it is as a comment.
_PINNED = re.compile(r"^ +(- )?uses: [\w.-]+/[\w./-]+@[0-9a-f]{40} # v[\d.]+$")


class MissingSectionError(ValueError):
    """The line that opens a section is missing from the lines searched."""


def find_line(
    lines: Sequence[str], wanted: str, source: str, start: int = 0, end: int | None = None
) -> int:
    """Return the index of the first line of ``lines[start:end]`` equal to ``wanted``.

    Raises:
        MissingSectionError: No line in that range is ``wanted``. The message,
            ``<source>: no '<wanted>' line``, names it and ``source``, where it was looked for.
    """
    try:
        return lines.index(wanted, start, len(lines) if end is None else end)
    except ValueError:
        msg = f"{source}: no {wanted!r} line"
        raise MissingSectionError(msg) from None


def _job_name(block: list[str]) -> str:
    """Return ``job <name>`` for a job block, from its ``  <name>:`` header line."""
    return f"job {block[0].strip().removesuffix(':')}"


def workflow_lines(name: str) -> list[str]:
    """Return the lines of ``.github/workflows/<name>``."""
    return (WORKFLOWS / name).read_text(encoding="utf-8").splitlines()


def is_pinned(line: str) -> bool:
    """Return whether a ``uses:`` line pins its action to a full commit SHA, its version beside it."""
    return _PINNED.match(line) is not None


def uses_lines(name: str) -> tuple[list[str], list[str]]:
    """Return a workflow's ``uses:`` lines, and those of them not pinned to a commit SHA."""
    uses = [line for line in workflow_lines(name) if "uses:" in line]
    return uses, [line for line in uses if not is_pinned(line)]


def top_block(name: str, key: str) -> list[str]:
    """Return a top-level key's lines, from ``<key>:`` up to the next column-0 line.

    Blank lines are left out.

    Raises:
        MissingSectionError: The workflow has no ``<key>:`` line.
    """
    lines = workflow_lines(name)
    start = find_line(lines, f"{key}:", name)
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

    Raises:
        MissingSectionError: The workflow has no ``jobs:`` line, or no ``  <job>:`` line
            after it.
    """
    lines = workflow_lines(name)
    start = find_line(lines, f"  {job}:", name, find_line(lines, "jobs:", name))
    block = [lines[start]]
    for line in lines[start + 1 :]:
        if line.strip() and len(line) - len(line.lstrip(" ")) <= 2:
            break
        block.append(line)
    return block


def job_steps(block: list[str]) -> list[list[str]]:
    """Split a job block's ``steps:`` into one list of lines per step.

    Raises:
        MissingSectionError: The block has no ``    steps:`` line.
    """
    steps: list[list[str]] = []
    for line in block[find_line(block, "    steps:", _job_name(block)) + 1 :]:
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
    """Return the ``permissions:`` a job block grants, comments dropped.

    Raises:
        MissingSectionError: The block has no ``    permissions:`` line.
    """
    start = find_line(block, "    permissions:", _job_name(block))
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
        MissingSectionError: The workflow has no step named ``step``, or the step has no
            ``run: |`` key, at eight spaces, before its end.
    """
    lines = workflow_lines(name)
    start = find_line(lines, f"      - name: {step}", name)
    end = next(
        (
            i
            for i in range(start + 1, len(lines))
            if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip(" ")) <= 6
        ),
        len(lines),
    )
    run = find_line(lines, "        run: |", f"{name} step {step!r}", start, end)
    body: list[str] = []
    for line in lines[run + 1 :]:
        if line and not line.startswith(" " * 10):
            break
        body.append(line)
    return textwrap.dedent("\n".join(body)) + "\n"
