"""Tests for the release documents' outline and the publish path, read as text.

`RELEASING.md` keeps a fixed outline, so other documents can cite its steps by section and
number, and every step it cites exists. The publish path (both release workflows, `ci/`,
`RELEASING.md` and `docs/scaffold.md`'s Publishing section) names no private index. Every
figure in minutes the documents state in a sentence naming `release.yml` or a wait is
`release.yml`'s ``WAIT_SECONDS``.

A citation is ``step N``, ``steps N and M``, ``steps N, M and K``, ``steps N or M`` or
``steps N to M`` (every number of the range), in any letter case, read per block of prose
so one wrapped across lines is read whole. The steps it names are:

- written straight after a link to a `RELEASING.md` section, that section's numbered steps
  (straight after any other link, none: the citation fails);
- written as ``its step N`` or ``that section's step N``, those of the section the last such
  link earlier in the block names;
- otherwise, those of the ``##`` section the citation stands in.
"""

import re
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

import pytest
from workflow_text import MissingSectionError, find_line, job_block, top_block

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
RELEASING = ROOT / "RELEASING.md"
SCAFFOLD = ROOT / "docs" / "scaffold.md"
RELEASE_YML = ROOT / ".github" / "workflows" / "release.yml"
CI_YML = ROOT / ".github" / "workflows" / "ci.yml"
OUTLINE = [
    "# Releasing",
    "## Cut a release",
    "## After the tag",
    "### If a run fails",
    "## Removing a wrong tag",
    "## A published version is bad",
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
_FENCE = "```"
# A line that opens a block of its own: a heading, or a list item at any indent.
_BLOCK_OPENER = re.compile(r"^\s*(?:#{1,6} |- |\d+\. )")
_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]*)\)")
_CITATION = re.compile(
    r"\b(?:(?P<pointer>its|that section's) )?steps? (?P<first>\d+)\b"
    r"(?P<more>(?:, \d+\b)*)(?: (?P<joiner>and|or|to) (?P<last>\d+)\b)?",
    re.IGNORECASE,
)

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


def section(lines: Lines, heading: str, source: str) -> Lines:
    """Return a section's lines, from its heading up to the next heading of its level or above.

    Raises:
        MissingSectionError: No line of ``lines`` is ``heading``; the message names it and
            ``source``, the file the lines come from.
    """
    level = len(heading) - len(heading.lstrip("#"))
    texts = [line for _, line in lines]
    start = find_line(texts, heading, source)
    for index in range(start + 1, len(lines)):
        match = _HEADING.match(texts[index])
        if match and len(match.group()) - 1 <= level:
            return lines[start:index]
    return lines[start:]


@dataclass(frozen=True)
class Citation:
    """A step citation: where it stands, its text, the steps it names and where they are.

    ``target`` is ``RELEASING.md#<anchor>``, the section whose numbered steps it names; it is
    ``None`` when the citation has no target, and ``problem`` then says why.
    """

    line: int
    text: str
    steps: tuple[int, ...]
    target: str | None
    problem: str = ""


def slug(heading: str) -> str:
    """Return a Markdown heading's anchor as GitHub writes it."""
    text = heading.lstrip("#").strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def prose_blocks(lines: Lines) -> list[tuple[str | None, Lines]]:
    """Return the blocks of prose in ``lines``, each with the ``##`` heading it stands under.

    A block runs up to a blank line, a fence or a line that opens a block (`_BLOCK_OPENER`);
    fenced code belongs to no block.
    """
    blocks: list[tuple[str | None, Lines]] = []
    part: str | None = None
    fenced = False
    current: Lines = []
    for number, line in lines:
        is_fence = line.lstrip().startswith(_FENCE)
        if fenced or is_fence or not line.strip() or _BLOCK_OPENER.match(line):
            if current:
                blocks.append((part, current))
            current = []
        if is_fence:
            fenced = not fenced
        if fenced or is_fence or not line.strip():
            continue
        if line.startswith("## "):
            part = line
        current.append((number, line))
    if current:
        blocks.append((part, current))
    return blocks


def cited_steps(match: re.Match[str]) -> tuple[int, ...]:
    """Return the step numbers a citation names, every number of a range included."""
    numbers = [int(match["first"]), *(int(n) for n in re.findall(r"\d+", match["more"]))]
    if match["last"] is None:
        return tuple(numbers)
    last = int(match["last"])
    if match["joiner"].lower() != "to":
        return (*numbers, last)
    # A range written backwards names no number between its ends; both ends are still checked.
    return (*numbers[:-1], *(range(numbers[-1], last + 1) or (numbers[-1], last)))


def section_anchor(link_target: str) -> str | None:
    """Return ``RELEASING.md#<anchor>`` if a link in `RELEASING.md` names one of its sections."""
    path, _, anchor = link_target.partition("#")
    if anchor and path in ("", "RELEASING.md"):
        return f"RELEASING.md#{anchor}"
    return None


def citations(lines: Lines) -> list[Citation]:
    """Return the step citations in `RELEASING.md`'s ``lines``, each with its target."""
    found: list[Citation] = []
    for part, block in prose_blocks(lines):
        texts = [line.strip() for _, line in block]
        starts = [0]
        for text in texts[:-1]:
            starts.append(starts[-1] + len(text) + 1)
        joined = " ".join(texts)
        links = list(_LINK.finditer(joined))
        for match in _CITATION.finditer(joined):
            line = block[bisect_right(starts, match.start()) - 1][0]
            steps = cited_steps(match)
            linked = [link for link in links if link.end() <= match.start()]
            direct = linked[-1] if linked and linked[-1].end() + 1 == match.start() else None
            if match["pointer"]:
                anchors = [section_anchor(link[1]) for link in linked]
                target = next((anchor for anchor in reversed(anchors) if anchor), None)
                problem = "" if target else "no RELEASING.md section link before it in its block"
            elif direct:
                target = section_anchor(direct[1])
                problem = (
                    ""
                    if target
                    else f"the link before it, {direct[1]}, names no RELEASING.md section"
                )
            else:
                target = f"RELEASING.md#{slug(part)}" if part else None
                problem = "" if target else "it stands in no ## section"
            found.append(Citation(line, match[0], steps, target, problem))
    return found


def section_steps(lines: Lines, heading: str) -> list[int]:
    """Return the numbers of a `RELEASING.md` section's numbered steps."""
    return [
        int(match.group(1))
        for _, line in section(lines, heading, "RELEASING.md")
        if (match := _STEP.match(line))
    ]


def target_steps(target: str, releasing: Lines) -> tuple[str, list[int]]:
    """Return what a citation target is called in a report, and the step numbers it has.

    Raises:
        LookupError: No line of ``releasing``, `RELEASING.md`'s, is a heading with the
            target's anchor.
    """
    anchor = target.partition("#")[2]
    heading = next((h for h in headings(releasing) if slug(h) == anchor), None)
    if heading is None:
        msg = f"no RELEASING.md heading has the anchor #{anchor}"
        raise LookupError(msg)
    return f"RELEASING.md's {heading.lstrip('#').strip()}", section_steps(releasing, heading)


def unresolved_citations(lines: Lines) -> list[str]:
    """Return ``RELEASING.md:line: <citation>: <why>`` for each citation of a step that doesn't exist.

    ``lines`` are `RELEASING.md`'s, and its cited sections are read from them.
    """
    problems: list[str] = []
    for citation in citations(lines):
        why = citation.problem
        if citation.target is not None:
            try:
                where, steps = target_steps(citation.target, lines)
            except LookupError as error:
                why = str(error)
            else:
                missing = [str(step) for step in citation.steps if step not in steps]
                if not steps:
                    why = f"{where} has no numbered steps"
                elif missing:
                    why = f"{where} has no step {', '.join(missing)}"
        if why:
            problems.append(f"RELEASING.md:{citation.line}: {citation.text}: {why}")
    return problems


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
        return section(numbered(SCAFFOLD), "## Publishing", "docs/scaffold.md")
    return numbered(ROOT / name)


def test_releasing_keeps_its_outline() -> None:
    assert headings(numbered(RELEASING)) == OUTLINE


@pytest.mark.parametrize(("heading", "last"), [("## Cut a release", 8), ("## After the tag", 5)])
def test_a_cited_section_keeps_its_steps(heading: str, last: int) -> None:
    assert section_steps(numbered(RELEASING), heading) == list(range(1, last + 1))


def step_lines(lines: Lines, heading: str, number: int) -> list[str]:
    """Return a `RELEASING.md` section's step ``number``, up to its next numbered step."""
    step: list[str] = []
    for _, line in section(lines, heading, "RELEASING.md"):
        if match := _STEP.match(line):
            if step:
                break
            if int(match.group(1)) == number:
                step.append(line)
        elif step:
            step.append(line)
    return step


def test_step_5_runs_the_wider_legs_on_the_commit_to_tag() -> None:
    text = "\n".join(step_lines(numbered(RELEASING), "## Cut a release", 5))
    for wanted in ("wider_legs=true", "headSha", "Wider legs (lowest", "advisory"):
        assert wanted in text


def test_ci_defines_the_input_and_leg_step_5_names() -> None:
    assert "      wider_legs:" in top_block(CI_YML.name, "on")
    wider = job_block(CI_YML.name, "wider")
    assert "    name: Wider legs" in wider
    assert "          - leg: lowest" in wider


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
    assert section(lines, "## Publishing", "scaffold sample") == [
        (3, "## Publishing"),
        (4, "### Workflows"),
        (5, "row"),
    ]


def test_a_missing_section_is_named_with_its_file() -> None:
    lines = list(enumerate(["## CI", "row", "## Syncing"], start=1))
    expected = re.escape("scaffold sample: no '## Publishing' line")
    with pytest.raises(MissingSectionError, match=f"^{expected}$"):
        section(lines, "## Publishing", "scaffold sample")


def test_every_wait_the_documents_state_is_the_release_job_s() -> None:
    (seconds,) = _WAIT_SECONDS.findall(RELEASE_YML.read_text(encoding="utf-8"))
    documents = {
        "RELEASING.md": numbered(RELEASING),
        "docs/scaffold.md": section(numbered(SCAFFOLD), "## Publishing", "docs/scaffold.md"),
    }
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


SAMPLE_SECTIONS = {
    "## Cut a release": list(range(1, 9)),
    "## After the tag": list(range(1, 6)),
    "### If a run fails": [],
    "## Notes": list(range(1, 11)),
}


def releasing_sample(sections: dict[str, list[int]], *body: str) -> Lines:
    """Return a `RELEASING.md`-like file: each heading of ``sections`` with its numbered steps.

    ``body`` follows as a block of its own, so it stands in the last ``##`` section.
    """
    texts = ["# Releasing"]
    for heading, steps in sections.items():
        texts += ["", heading, "", *(f"{step}. Step." for step in steps)]
    return list(enumerate([*texts, "", *body], start=1))


def body_line(lines: Lines, text: str) -> int:
    """Return the number of the line of ``lines`` that is ``text``."""
    return next(number for number, line in lines if line == text)


def test_every_step_releasing_cites_exists() -> None:
    lines = numbered(RELEASING)
    assert citations(lines)
    assert unresolved_citations(lines) == []


def test_a_step_written_straight_after_a_section_link_is_that_section_s() -> None:
    # Step 9 is Notes' but not Cut a release's; step 5 is After the tag's last.
    text = (
        "See [After the tag](RELEASING.md#after-the-tag) step 5 and "
        "[Cut a release](#cut-a-release) step 9."
    )
    lines = releasing_sample(SAMPLE_SECTIONS, text)
    assert unresolved_citations(lines) == [
        f"RELEASING.md:{body_line(lines, text)}: step 9: RELEASING.md's Cut a release has no step 9"
    ]


@pytest.mark.parametrize("pointer", ["its", "that section's", "Its"])
def test_a_pointer_cites_the_section_of_the_block_s_last_section_link(pointer: str) -> None:
    text = (
        "Follow [Cut a release](#cut-a-release) step 1, then "
        f"[After the tag](#after-the-tag) step 1. At {pointer} step 5, and "
        f"{pointer} step 6, stop."
    )
    lines = releasing_sample(SAMPLE_SECTIONS, text)
    assert unresolved_citations(lines) == [
        f"RELEASING.md:{body_line(lines, text)}: {pointer} step 6: "
        "RELEASING.md's After the tag has no step 6"
    ]


def test_a_bare_step_beside_a_section_link_is_its_section_s() -> None:
    # Step 10 is Notes' but not Cut a release's; step 11 is neither's.
    text = "Follow [Cut a release](#cut-a-release) step 1, then step 10 and step 11."
    lines = releasing_sample(SAMPLE_SECTIONS, text)
    assert unresolved_citations(lines) == [
        f"RELEASING.md:{body_line(lines, text)}: step 11: RELEASING.md's Notes has no step 11"
    ]


@pytest.mark.parametrize(
    ("text", "cited", "missing"),
    [
        ("Steps 1, 2 and 7 use it.", "Steps 1, 2 and 7", "7"),
        ("Do steps 2 and 7.", "steps 2 and 7", "7"),
        ("Do steps 4 or 6.", "steps 4 or 6", "6"),
        ("Do steps 1 to 5.", "steps 1 to 5", "3, 5"),
        ("Do steps 1, 2 to 5.", "steps 1, 2 to 5", "3, 5"),
        ("Do steps 5 to 1.", "steps 5 to 1", "5"),
    ],
)
def test_every_number_of_a_list_or_range_is_checked(text: str, cited: str, missing: str) -> None:
    lines = releasing_sample({"## Cut a release": [1, 2, 4]}, text)
    assert unresolved_citations(lines) == [
        f"RELEASING.md:{body_line(lines, text)}: {cited}: "
        f"RELEASING.md's Cut a release has no step {missing}"
    ]


def test_a_citation_wrapped_across_lines_is_read_whole_at_its_first_line() -> None:
    lines = releasing_sample({"## Cut a release": [1, 2]}, "Go back to step", "   3 and stop.")
    assert unresolved_citations(lines) == [
        f"RELEASING.md:{body_line(lines, 'Go back to step')}: step 3: "
        "RELEASING.md's Cut a release has no step 3"
    ]


def test_a_number_in_fenced_code_is_no_citation() -> None:
    lines = releasing_sample(
        {"## Cut a release": [1]}, "```bash", "echo step 3", "```", "Then step 1."
    )
    assert [citation.text for citation in citations(lines)] == ["step 1"]
    assert unresolved_citations(lines) == []


@pytest.mark.parametrize(
    "body",
    [
        ("At its step 2, stop.",),
        ("Follow [Cut a release](#cut-a-release) step 1.", "", "At its step 2, stop."),
        ("- Follow [Cut a release](#cut-a-release) step 1.", "- At its step 2, stop."),
        ("Read [CONTRIBUTING.md](CONTRIBUTING.md#conventions). At its step 2, stop.",),
    ],
)
def test_a_pointer_with_no_section_link_before_it_in_its_block_fails(body: tuple[str, ...]) -> None:
    lines = releasing_sample({"## Cut a release": [1, 2]}, *body)
    assert unresolved_citations(lines) == [
        f"RELEASING.md:{lines[-1][0]}: its step 2: "
        "no RELEASING.md section link before it in its block"
    ]


@pytest.mark.parametrize(
    ("text", "why"),
    [
        (
            "See [Cutting](#cutting-a-release) step 1.",
            "no RELEASING.md heading has the anchor #cutting-a-release",
        ),
        (
            "See [If a run fails](#if-a-run-fails) step 1.",
            "RELEASING.md's If a run fails has no numbered steps",
        ),
        (
            "See [Conventions](CONTRIBUTING.md#conventions) step 1.",
            "the link before it, CONTRIBUTING.md#conventions, names no RELEASING.md section",
        ),
    ],
)
def test_a_link_that_names_no_numbered_releasing_section_fails(text: str, why: str) -> None:
    lines = releasing_sample(SAMPLE_SECTIONS, text)
    assert unresolved_citations(lines) == [f"RELEASING.md:{body_line(lines, text)}: step 1: {why}"]


def test_a_releasing_step_is_one_of_the_level_2_section_it_stands_in() -> None:
    lines = list(
        enumerate(
            [
                "# Releasing",
                "## Cut a release",
                "1. Tag it.",
                "2. Push it; step 1 tagged it.",
                "## After the tag",
                "1. Check step 2, then [Cut a release](#cut-a-release) step 2.",
                "### If a run fails",
                "Re-run step 1.",
            ],
            start=1,
        )
    )
    assert unresolved_citations(lines) == [
        "RELEASING.md:6: step 2: RELEASING.md's After the tag has no step 2"
    ]


def test_a_releasing_step_above_every_level_2_section_fails() -> None:
    lines = list(enumerate(["# Releasing", "Read step 1 first.", "## Cut a release", "1. Tag."], 1))
    assert unresolved_citations(lines) == ["RELEASING.md:2: step 1: it stands in no ## section"]


def test_a_releasing_citation_of_cut_a_release_s_last_step_plus_one_fails() -> None:
    lines = numbered(RELEASING)
    missing = max(section_steps(lines, "## Cut a release")) + 1
    texts = [line for _, line in lines]
    at = find_line(texts, "## After the tag", "RELEASING.md")
    texts[at:at] = [f"Then step {missing}.", ""]
    planted = list(enumerate(texts, start=1))
    assert unresolved_citations(planted) == [
        f"RELEASING.md:{at + 1}: step {missing}: RELEASING.md's Cut a release has no step {missing}"
    ]


def test_after_the_tag_covers_the_pages_run() -> None:
    lines = numbered(RELEASING)
    after = section(lines, "## After the tag", "RELEASING.md")
    first_step = next(index for index, (_, line) in enumerate(after) if _STEP.match(line))
    opening = " ".join(line for _, line in after[:first_step])
    failing = " ".join(line for _, line in section(lines, "### If a run fails", "RELEASING.md"))
    policy = [
        sentence
        for sentence in _SENTENCE_END.split(" ".join(line for _, line in after))
        if "`github-pages`" in sentence
    ]
    assert "`pages.yml`" in opening
    assert "three runs" in " ".join(step_lines(lines, "## After the tag", 2))
    assert "gh workflow run pages.yml --ref main" in failing
    assert policy
    assert all("`main`" in sentence and "`v*`" in sentence for sentence in policy)
