"""Tests for the release documents' outline and the publish path, read as text.

`RELEASING.md` keeps a fixed outline, so other documents can cite its steps by section and
number, and every step `GOING_PUBLIC.md` and `RELEASING.md` cite exists. The publish path
(both release workflows, `ci/`, `RELEASING.md` and `docs/scaffold.md`'s Publishing section)
names no private index. Every figure in minutes the documents state in a sentence naming
`release.yml` or a wait is `release.yml`'s ``WAIT_SECONDS``.

A citation is ``step N``, ``steps N and M``, ``steps N, M and K``, ``steps N or M`` or
``steps N to M`` (every number of the range), in any letter case, read per block of prose
so one wrapped across lines is read whole. Its steps follow the convention
`GOING_PUBLIC.md`'s opening paragraph states:

- written straight after a link to a `RELEASING.md` section, that section's numbered steps
  (straight after any other link, none: the citation fails);
- written as ``its step N`` or ``that section's step N``, those of the section the last such
  link earlier in the block names;
- otherwise, in `GOING_PUBLIC.md` its own ``### N.`` steps, and in `RELEASING.md` those of
  the ``##`` section the citation stands in.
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
# Read on every run, so a rename or deletion fails; the step that deletes it after the first
# release also removes this constant and every check reading it.
GOING_PUBLIC = ROOT / "GOING_PUBLIC.md"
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
_OWN_STEP = re.compile(r"^### (\d+)\. ")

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

    ``target`` is the cited file's own name for its ``### N.`` steps, or
    ``RELEASING.md#<anchor>`` for a `RELEASING.md` section's numbered steps; it is ``None``
    when the citation has no target, and ``problem`` then says why.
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


def section_anchor(name: str, link_target: str) -> str | None:
    """Return ``RELEASING.md#<anchor>`` if a link in file ``name`` names a `RELEASING.md` section."""
    path, _, anchor = link_target.partition("#")
    if anchor and (path == "RELEASING.md" or (not path and name == "RELEASING.md")):
        return f"RELEASING.md#{anchor}"
    return None


def citations(name: str, lines: Lines) -> list[Citation]:
    """Return the step citations in file ``name``'s ``lines``, each with its target."""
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
                anchors = [section_anchor(name, link[1]) for link in linked]
                target = next((anchor for anchor in reversed(anchors) if anchor), None)
                problem = "" if target else "no RELEASING.md section link before it in its block"
            elif direct:
                target = section_anchor(name, direct[1])
                problem = (
                    ""
                    if target
                    else f"the link before it, {direct[1]}, names no RELEASING.md section"
                )
            elif name == "RELEASING.md":
                target = f"RELEASING.md#{slug(part)}" if part else None
                problem = "" if target else "it stands in no ## section"
            else:
                target = name
                problem = ""
            found.append(Citation(line, match[0], steps, target, problem))
    return found


def section_steps(lines: Lines, heading: str) -> list[int]:
    """Return the numbers of a `RELEASING.md` section's numbered steps."""
    return [
        int(match.group(1))
        for _, line in section(lines, heading, "RELEASING.md")
        if (match := _STEP.match(line))
    ]


def own_steps(lines: Lines) -> list[int]:
    """Return the numbers of a file's ``### N.`` steps."""
    return [int(match.group(1)) for _, line in lines if (match := _OWN_STEP.match(line))]


def target_steps(target: str, own: Lines, releasing: Lines) -> tuple[str, list[int]]:
    """Return what a citation target is called in a report, and the step numbers it has.

    ``own`` are the lines of the citing file, whose ``### N.`` steps a target naming that
    file means; ``releasing`` are `RELEASING.md`'s.

    Raises:
        LookupError: No `RELEASING.md` heading has the target's anchor.
    """
    path, _, anchor = target.partition("#")
    if not anchor:
        return path, own_steps(own)
    heading = next((h for h in headings(releasing) if slug(h) == anchor), None)
    if heading is None:
        msg = f"no RELEASING.md heading has the anchor #{anchor}"
        raise LookupError(msg)
    return f"RELEASING.md's {heading.lstrip('#').strip()}", section_steps(releasing, heading)


def unresolved_citations(name: str, lines: Lines) -> list[str]:
    """Return ``name:line: <citation>: <why>`` for each citation of a step that doesn't exist.

    ``name`` is ``GOING_PUBLIC.md`` or ``RELEASING.md``; a `RELEASING.md` section is read
    from ``lines`` when they are `RELEASING.md`'s, else from the file.
    """
    releasing = lines if name == "RELEASING.md" else numbered(RELEASING)
    problems: list[str] = []
    for citation in citations(name, lines):
        why = citation.problem
        if citation.target is not None:
            try:
                where, steps = target_steps(citation.target, lines, releasing)
            except LookupError as error:
                why = str(error)
            else:
                missing = [str(step) for step in citation.steps if step not in steps]
                if not steps:
                    why = f"{where} has no numbered steps"
                elif missing:
                    why = f"{where} has no step {', '.join(missing)}"
        if why:
            problems.append(f"{name}:{citation.line}: {citation.text}: {why}")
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
        "GOING_PUBLIC.md": numbered(GOING_PUBLIC),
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


def going_public_sample(steps: list[int], *body: str) -> Lines:
    """Return a `GOING_PUBLIC.md`-like file: a ``### N.`` heading per step, then ``body``."""
    texts = [line for step in steps for line in (f"### {step}. Step", "")]
    return list(enumerate([*texts, *body], start=1))


def body_line(lines: Lines, text: str) -> int:
    """Return the number of the line of ``lines`` that is ``text``."""
    return next(number for number, line in lines if line == text)


def with_block(lines: Lines, text: str) -> Lines:
    """Return ``lines`` with a blank line and a one-line block ``text`` added at the end."""
    texts = [line for _, line in lines]
    return list(enumerate([*texts, "", text], start=1))


@pytest.mark.parametrize(
    ("name", "path"), [("GOING_PUBLIC.md", GOING_PUBLIC), ("RELEASING.md", RELEASING)]
)
def test_every_step_the_release_documents_cite_exists(name: str, path: Path) -> None:
    lines = numbered(path)
    assert citations(name, lines)
    assert unresolved_citations(name, lines) == []


def test_a_step_written_straight_after_a_section_link_is_that_section_s() -> None:
    # Step 9 is the sample's own but not Cut a release's; step 5 is After the tag's last.
    text = (
        "See [After the tag](RELEASING.md#after-the-tag) step 5 and "
        "[Cut a release](RELEASING.md#cut-a-release) step 9."
    )
    lines = going_public_sample(list(range(1, 11)), text)
    assert unresolved_citations("GOING_PUBLIC.md", lines) == [
        f"GOING_PUBLIC.md:{body_line(lines, text)}: step 9: "
        "RELEASING.md's Cut a release has no step 9"
    ]


@pytest.mark.parametrize("pointer", ["its", "that section's", "Its"])
def test_a_pointer_cites_the_section_of_the_block_s_last_section_link(pointer: str) -> None:
    text = (
        "Follow [Cut a release](RELEASING.md#cut-a-release) step 1, then "
        f"[After the tag](RELEASING.md#after-the-tag) step 1. At {pointer} step 5, and "
        f"{pointer} step 6, stop."
    )
    lines = going_public_sample(list(range(1, 11)), text)
    assert unresolved_citations("GOING_PUBLIC.md", lines) == [
        f"GOING_PUBLIC.md:{body_line(lines, text)}: {pointer} step 6: "
        "RELEASING.md's After the tag has no step 6"
    ]


def test_a_bare_step_beside_a_section_link_is_the_file_s_own() -> None:
    # Step 10 is the sample's own but not Cut a release's; step 11 is neither's.
    text = "Follow [Cut a release](RELEASING.md#cut-a-release) step 1, then step 10 and step 11."
    lines = going_public_sample(list(range(1, 11)), text)
    assert unresolved_citations("GOING_PUBLIC.md", lines) == [
        f"GOING_PUBLIC.md:{body_line(lines, text)}: step 11: GOING_PUBLIC.md has no step 11"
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
    lines = going_public_sample([1, 2, 4], text)
    assert unresolved_citations("GOING_PUBLIC.md", lines) == [
        f"GOING_PUBLIC.md:{body_line(lines, text)}: {cited}: GOING_PUBLIC.md has no step {missing}"
    ]


def test_a_citation_wrapped_across_lines_is_read_whole_at_its_first_line() -> None:
    lines = going_public_sample([1, 2], "Go back to step", "   3 and stop.")
    assert unresolved_citations("GOING_PUBLIC.md", lines) == [
        f"GOING_PUBLIC.md:{body_line(lines, 'Go back to step')}: step 3: "
        "GOING_PUBLIC.md has no step 3"
    ]


def test_a_number_in_fenced_code_is_no_citation() -> None:
    lines = going_public_sample([1], "```bash", "echo step 3", "```", "Then step 1.")
    assert [citation.text for citation in citations("GOING_PUBLIC.md", lines)] == ["step 1"]
    assert unresolved_citations("GOING_PUBLIC.md", lines) == []


@pytest.mark.parametrize(
    "body",
    [
        ("At its step 2, stop.",),
        ("Follow [Cut a release](RELEASING.md#cut-a-release) step 1.", "", "At its step 2, stop."),
        ("- Follow [Cut a release](RELEASING.md#cut-a-release) step 1.", "- At its step 2, stop."),
        ("Read [CONTRIBUTING.md](CONTRIBUTING.md#conventions). At its step 2, stop.",),
    ],
)
def test_a_pointer_with_no_section_link_before_it_in_its_block_fails(body: tuple[str, ...]) -> None:
    lines = going_public_sample([1, 2], *body)
    assert unresolved_citations("GOING_PUBLIC.md", lines) == [
        f"GOING_PUBLIC.md:{lines[-1][0]}: its step 2: "
        "no RELEASING.md section link before it in its block"
    ]


@pytest.mark.parametrize(
    ("text", "why"),
    [
        (
            "See [Cutting](RELEASING.md#cutting-a-release) step 1.",
            "no RELEASING.md heading has the anchor #cutting-a-release",
        ),
        (
            "See [If a run fails](RELEASING.md#if-a-run-fails) step 1.",
            "RELEASING.md's If a run fails has no numbered steps",
        ),
        (
            "See [Conventions](CONTRIBUTING.md#conventions) step 1.",
            "the link before it, CONTRIBUTING.md#conventions, names no RELEASING.md section",
        ),
    ],
)
def test_a_link_that_names_no_numbered_releasing_section_fails(text: str, why: str) -> None:
    lines = going_public_sample([1], text)
    assert unresolved_citations("GOING_PUBLIC.md", lines) == [
        f"GOING_PUBLIC.md:{body_line(lines, text)}: step 1: {why}"
    ]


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
    assert unresolved_citations("RELEASING.md", lines) == [
        "RELEASING.md:6: step 2: RELEASING.md's After the tag has no step 2"
    ]


def test_a_releasing_step_above_every_level_2_section_fails() -> None:
    lines = list(enumerate(["# Releasing", "Read step 1 first.", "## Cut a release", "1. Tag."], 1))
    assert unresolved_citations("RELEASING.md", lines) == [
        "RELEASING.md:2: step 1: it stands in no ## section"
    ]


def test_a_going_public_citation_of_its_last_step_plus_one_fails() -> None:
    lines = numbered(GOING_PUBLIC)
    missing = max(own_steps(lines)) + 1
    planted = with_block(lines, f"Go on to step {missing}.")
    assert unresolved_citations("GOING_PUBLIC.md", planted) == [
        f"GOING_PUBLIC.md:{len(planted)}: step {missing}: GOING_PUBLIC.md has no step {missing}"
    ]


def test_a_going_public_citation_of_cut_a_release_s_last_step_plus_one_fails() -> None:
    missing = max(section_steps(numbered(RELEASING), "## Cut a release")) + 1
    planted = with_block(
        numbered(GOING_PUBLIC),
        f"Follow [Cut a release](RELEASING.md#cut-a-release) step {missing}.",
    )
    assert unresolved_citations("GOING_PUBLIC.md", planted) == [
        f"GOING_PUBLIC.md:{len(planted)}: step {missing}: "
        f"RELEASING.md's Cut a release has no step {missing}"
    ]


def test_a_going_public_citation_of_an_unknown_anchor_fails() -> None:
    planted = with_block(numbered(GOING_PUBLIC), "Follow [Cutting](RELEASING.md#cutting) step 1.")
    assert unresolved_citations("GOING_PUBLIC.md", planted) == [
        f"GOING_PUBLIC.md:{len(planted)}: step 1: no RELEASING.md heading has the anchor #cutting"
    ]


def test_a_releasing_citation_of_cut_a_release_s_last_step_plus_one_fails() -> None:
    lines = numbered(RELEASING)
    missing = max(section_steps(lines, "## Cut a release")) + 1
    texts = [line for _, line in lines]
    at = find_line(texts, "## After the tag", "RELEASING.md")
    texts[at:at] = [f"Then step {missing}.", ""]
    planted = list(enumerate(texts, start=1))
    assert unresolved_citations("RELEASING.md", planted) == [
        f"RELEASING.md:{at + 1}: step {missing}: RELEASING.md's Cut a release has no step {missing}"
    ]


LYCHEEIGNORE = ROOT / ".lycheeignore"
_LYCHEE_STEP = re.compile(r"GOING_PUBLIC\.md step (\d+)")
SWITCH = "Make the repository public"
SCAN_PHRASES = (
    "every ref",
    "pull request heads",
    "unreachable objects",
    "secret patterns",
    "account values",
    "outside the repository",
    "issues and pull requests",
)


def own_step_texts(lines: Lines) -> dict[int, str]:
    """Return each ``### N.`` step's text, its heading to the next heading, with spaces collapsed.

    Collapsing the whitespace lets a phrase wrapped across lines be found whole.
    """
    steps: dict[int, list[str]] = {}
    current: list[str] | None = None
    fenced = False
    for _, line in lines:
        if line.lstrip().startswith(_FENCE):
            fenced = not fenced
        elif not fenced and _HEADING.match(line):
            match = _OWN_STEP.match(line)
            current = steps.setdefault(int(match.group(1)), []) if match else None
        if current is not None:
            current.append(line)
    return {number: " ".join(" ".join(text).split()) for number, text in steps.items()}


def steps_holding(lines: Lines, phrase: str) -> list[int]:
    """Return the numbers of the ``### N.`` steps whose text holds ``phrase``."""
    return [number for number, text in own_step_texts(lines).items() if phrase in text]


def step_holding(lines: Lines, phrase: str) -> int:
    """Return the number of the one ``### N.`` step whose text holds ``phrase``."""
    holding = steps_holding(lines, phrase)
    assert len(holding) == 1, f"steps holding {phrase!r}: {holding}"
    return holding[0]


def step_titled(lines: Lines, title: str) -> int:
    """Return the number of the ``### N.`` step headed ``title``."""
    titled = [
        int(match.group(1))
        for _, line in lines
        if (match := _OWN_STEP.match(line)) and line[match.end() :] == title
    ]
    assert len(titled) == 1, f"steps titled {title!r}: {titled}"
    return titled[0]


def tag_step(lines: Lines) -> int:
    """Return the first ``### N.`` step citing Cut a release step 8, the tag push.

    The optional steps after the release cite it too, for who may create a tag.
    """
    starts = [
        (number, int(match.group(1))) for number, line in lines if (match := _OWN_STEP.match(line))
    ]
    citing = [
        max(own for start, own in starts if start <= citation.line)
        for citation in citations("GOING_PUBLIC.md", lines)
        if citation.target == "RELEASING.md#cut-a-release" and 8 in citation.steps
    ]
    assert citing, "no step cites Cut a release step 8"
    return min(citing)


def test_the_scan_comes_after_the_release_pull_request_and_before_the_dry_run() -> None:
    # The dry run uploads the merge commit's sdist to TestPyPI, where anyone can read it.
    lines = numbered(GOING_PUBLIC)
    scan = step_titled(lines, "Scan what the switch publishes")
    assert [phrase for phrase in SCAN_PHRASES if phrase not in own_step_texts(lines)[scan]] == []
    assert step_titled(lines, "Open and merge the release pull request") < scan
    assert scan < step_titled(lines, "Start the dry run")
    assert scan < step_titled(lines, SWITCH)


def test_both_names_are_held_before_the_switch() -> None:
    lines = numbered(GOING_PUBLIC)
    hold = step_holding(lines, "https://pypi.org/pypi/greenrobin-stocks/json")
    text = own_step_texts(lines)[hold]
    assert "https://test.pypi.org/pypi/greenrobin-stocks/json" in text
    assert "--publish-url https://test.pypi.org/legacy/" in text
    assert hold < step_titled(lines, SWITCH)


def test_testpypi_s_publisher_is_added_to_the_existing_project() -> None:
    lines = numbered(GOING_PUBLIC)
    hold = step_holding(lines, "https://pypi.org/pypi/greenrobin-stocks/json")
    publisher = step_holding(lines, "| Environment name | `testpypi` |")
    text = own_step_texts(lines)[publisher]
    assert hold < publisher < step_titled(lines, SWITCH)
    assert "https://test.pypi.org/manage/projects/" in text
    assert "pending publisher" not in text
    assert "PyPI Project Name" not in text


def test_pypi_s_publisher_comes_after_the_reviewer_and_before_the_tag() -> None:
    lines = numbered(GOING_PUBLIC)
    reviewer = step_titled(lines, "Add a required reviewer to the `pypi` environment")
    publisher = step_titled(lines, "Register PyPI's trusted publisher")
    assert reviewer < publisher < tag_step(lines)


def test_the_pages_tag_rule_comes_before_the_tag() -> None:
    lines = numbered(GOING_PUBLIC)
    rule = step_holding(lines, "environments/github-pages/deployment-branch-policies")
    assert rule < tag_step(lines)


def test_the_docs_site_check_falls_between_the_tag_and_the_approval() -> None:
    lines = numbered(GOING_PUBLIC)
    check = step_holding(lines, "external-link-check.yml")
    assert "gh run list --workflow pages.yml --branch v4.0.0" in own_step_texts(lines)[check]
    assert tag_step(lines) < check < step_titled(lines, "Approve the `pypi` deployment")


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


def test_the_lycheeignore_comment_names_the_step_that_removes_its_patterns() -> None:
    # The step removes the comment with the patterns, so a file without it passes.
    cited = [int(n) for n in _LYCHEE_STEP.findall(LYCHEEIGNORE.read_text(encoding="utf-8"))]
    # The step that deletes GOING_PUBLIC.md names the file too, among the checks it removes.
    removing = steps_holding(numbered(GOING_PUBLIC), "`.lycheeignore`")[0]
    assert cited in ([], [removing])
