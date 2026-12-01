"""Tests for the release documents' outline and the publish path, read as text.

`RELEASING.md` keeps a fixed outline, so other documents can cite its steps by section and
number. The publish path (both release workflows, `ci/`, `RELEASING.md` and
`docs/scaffold.md`'s Publishing section) names no private index. Every figure in minutes the
documents state in a sentence naming `release.yml` or a wait is the release job's
``WAIT_SECONDS``.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
RELEASING = ROOT / "RELEASING.md"
# Its last step deletes it after the first release; its waits are checked while it exists.
GOING_PUBLIC = ROOT / "GOING_PUBLIC.md"
SCAFFOLD = ROOT / "docs" / "scaffold.md"
RELEASE_YML = ROOT / ".github" / "workflows" / "release.yml"
OUTLINE = [
    "# Releasing",
    "## Cut a release",
    "## After the tag",
    "### If a run fails",
    "## Pre-releases",
    "## Rehearsing on TestPyPI",
]
_HEADING = re.compile(r"^#{1,6} ")
_STEP = re.compile(r"^(\d+)\. ")
_PRIVATE_INDEX = re.compile(r"greenseed|PRIVATE_PYPI", re.IGNORECASE)
_WAIT_SECONDS = re.compile(r'^ +WAIT_SECONDS: "(\d+)"$', re.MULTILINE)
# "45 minutes" or "45-minute", wrapped across lines or not.
_MINUTES = re.compile(r"(\d+)(?:-|\s+)minutes?\b")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

Lines = list[tuple[int, str]]


def numbered(path: Path) -> Lines:
    """Return a file's lines with their 1-based line numbers."""
    return list(enumerate(path.read_text(encoding="utf-8").splitlines(), start=1))


def headings(lines: Lines) -> list[str]:
    """Return the Markdown headings among ``lines``, skipping fenced code."""
    found: list[str] = []
    fenced = False
    for _, line in lines:
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and _HEADING.match(line):
            found.append(line)
    return found


def section(lines: Lines, heading: str) -> Lines:
    """Return a section's lines, from its heading up to the next heading of its level or above."""
    level = len(heading) - len(heading.lstrip("#"))
    texts = [line for _, line in lines]
    start = texts.index(heading)
    for index in range(start + 1, len(lines)):
        match = _HEADING.match(texts[index])
        if match and len(match.group()) - 1 <= level:
            return lines[start:index]
    return lines[start:]


def stated_waits(lines: Lines) -> list[int]:
    """Return the minutes stated in each sentence of ``lines`` that names `release.yml` or a wait."""
    sentences = _SENTENCE_END.split(" ".join(line for _, line in lines))
    return [
        int(minutes)
        for sentence in sentences
        if "release.yml" in sentence or "wait" in sentence
        for minutes in _MINUTES.findall(sentence)
    ]


def private_index_lines(name: str, lines: Lines) -> list[str]:
    """Return ``name:line: text`` for each line naming the private index or its secrets."""
    return [f"{name}:{number}: {line}" for number, line in lines if _PRIVATE_INDEX.search(line)]


def publish_path() -> list[str]:
    """Return the parts of the publish path, by path from the repository root."""
    workflows = ROOT / ".github" / "workflows"
    ci = sorted(
        path
        for path in (ROOT / "ci").rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    )
    parts = [workflows / "publish-pypi.yml", workflows / "release.yml", *ci]
    return [
        *(path.relative_to(ROOT).as_posix() for path in parts),
        "RELEASING.md",
        "docs/scaffold.md",
    ]


def part_lines(name: str) -> Lines:
    """Return a publish path part's numbered lines; of a document, only its publish path section.

    Read inside the tests rather than at collection, so a renamed heading fails the
    tests that read it, not the whole module.
    """
    if name == "RELEASING.md":
        return numbered(RELEASING)
    if name == "docs/scaffold.md":
        return section(numbered(SCAFFOLD), "## Publishing")
    return numbered(ROOT / name)


def test_releasing_keeps_its_outline() -> None:
    assert headings(numbered(RELEASING)) == OUTLINE


@pytest.mark.parametrize(("heading", "last"), [("## Cut a release", 8), ("## After the tag", 5)])
def test_a_cited_section_keeps_its_steps(heading: str, last: int) -> None:
    steps = [
        int(match.group(1))
        for _, line in section(numbered(RELEASING), heading)
        if (match := _STEP.match(line))
    ]
    assert steps == list(range(1, last + 1))


def test_no_section_rotates_a_stored_credential() -> None:
    rotating = [line for line in headings(numbered(RELEASING)) if "rotating" in line.lower()]
    assert rotating == []


PUBLISH_PATH = publish_path()


def test_the_publish_path_covers_both_workflows_ci_and_both_documents() -> None:
    assert PUBLISH_PATH[:2] == [
        ".github/workflows/publish-pypi.yml",
        ".github/workflows/release.yml",
    ]
    assert "ci/requirements.txt" in PUBLISH_PATH
    assert "ci/declared_version.py" in PUBLISH_PATH
    assert PUBLISH_PATH[-2:] == ["RELEASING.md", "docs/scaffold.md"]
    assert all(part_lines(name) for name in PUBLISH_PATH)


@pytest.mark.parametrize("name", PUBLISH_PATH)
def test_the_publish_path_names_no_private_index(name: str) -> None:
    assert private_index_lines(name, part_lines(name)) == []


def test_the_publishing_section_ends_at_the_next_level_2_heading() -> None:
    lines = list(
        enumerate(
            [
                "## CI",
                "greenseed",
                "## Publishing",
                "### Workflows",
                "row",
                "## Syncing",
                "greenseed",
            ],
            start=1,
        )
    )
    assert section(lines, "## Publishing") == [
        (3, "## Publishing"),
        (4, "### Workflows"),
        (5, "row"),
    ]


def test_every_wait_the_documents_state_is_the_release_job_s() -> None:
    (seconds,) = _WAIT_SECONDS.findall(RELEASE_YML.read_text(encoding="utf-8"))
    documents = {
        "RELEASING.md": numbered(RELEASING),
        "docs/scaffold.md": section(numbered(SCAFFOLD), "## Publishing"),
    }
    if GOING_PUBLIC.exists():
        documents["GOING_PUBLIC.md"] = numbered(GOING_PUBLIC)
    stated = {name: stated_waits(lines) for name, lines in documents.items()}
    assert all(stated.values())
    assert {name: {m * 60 for m in found} for name, found in stated.items()} == {
        name: {int(seconds)} for name in documents
    }


def test_only_minutes_beside_the_wait_count() -> None:
    lines = list(
        enumerate(
            [
                "`release.yml` waits up to 45",
                "minutes for that run. CI takes about 10 minutes.",
                "A tag gets none after the 45-minute wait.",
            ],
            start=1,
        )
    )
    assert stated_waits(lines) == [45, 45]
