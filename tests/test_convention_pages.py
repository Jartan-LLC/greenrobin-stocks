"""The convention page and its neighbours link to each other where a reader needs it.

Every row of the convention page's Public names table carries an anchor named for its 3.4.16
name, and every entry of the migration guide's Functions and Arguments lists whose name has a
row ends with a link to that row, in the form the guide's authoring comment gives. Every rule ID
the page cites is a rule on the page. The page's input rule and its intro list point to the
reference page's section on the numbers a method accepts, whose digit bound is the one the
library applies. The rules on failures and empty results are marked for review. Sphinx's warnings-as-errors build checks that each link names an anchor that
exists; these tests check that the links are there. The sdist ships no ``docs/``, so the module
is skipped there.
"""

import re
from pathlib import Path

import pytest

from greenrobin_stocks._inputs.numeric_input import _MAX_DIGITS
from tests.docs_build import WITHOUT_DOCS

DOCS = Path(__file__).parents[1] / "docs"
CONVENTION_PAGE = DOCS / "api-convention.md"
GUIDE = DOCS / "migrating.md"
REFERENCE_PAGE = DOCS / "reference.md"

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/"),
]

# A row's 3.4.16 name, the first code span of its first cell, with the anchor that follows it.
ROW_NAME = re.compile(r"`(?P<name>\w+)`(?:\{#(?P<anchor>[\w-]+)\})?")
# The name an entry says changed: a Functions entry's function, an Arguments entry's argument.
LISTED_NAME = re.compile(r"`(?P<function>\w+)`(?:, argument `(?P<argument>\w+)`)?: ")
ROW_LINK = re.compile(r" \[Reason\]\(api-convention\.md#(?P<anchor>name-[a-z0-9-]+)\)\.$")
# A rule heading: its ID is a one-letter family prefix and a number.
RULE_HEADING = re.compile(r"^### (?P<id>[A-Z]-\d+) ", re.MULTILINE)
NUMBERS_LINK = "(reference.md#numbers-a-method-accepts)"
NUMBERS_HEADING = "## Numbers a method accepts"
# The rules on failures and empty results: no signature shows whether a method follows them.
FAILURE_RULES = ("R-6", "R-8", "R-9", "R-10")


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def section(page: str, heading: str) -> str:
    """The body under ``heading`` up to the next heading of its level or above."""
    level = len(heading.split(" ", 1)[0])
    body = page.split(f"\n{heading}\n", 1)[1]
    return re.split(rf"^#{{1,{level}}} ", body, maxsplit=1, flags=re.MULTILINE)[0]


def list_items(body: str) -> list[str]:
    """The top-level list items of ``body``, each joined onto one line."""
    return [" ".join(item.split()) for item in ("\n" + body.strip()).split("\n- ")[1:]]


def anchored_names(page: str) -> dict[str, str | None]:
    """Each Public names row's 3.4.16 name, mapped to the anchor its first cell carries."""
    rows = [
        line
        for line in section(page, "### Public names (#60)").splitlines()
        if line.startswith("| ")
    ]
    names: dict[str, str | None] = {}
    for row in rows[1:]:  # the first is the header; the separator starts with "|-"
        first_cell = row.split(" | ", 1)[0]
        match = ROW_NAME.search(first_cell)
        assert match is not None, f"a Public names row with no name: {row}"
        names[match["name"]] = match["anchor"]
    return names


def anchor_for(name: str) -> str:
    return "name-" + name.replace("_", "-")


def missing_row_links(page: str, guide: str) -> list[str]:
    """The guide entries whose link to a Public names row is missing, wrong or unwanted."""
    rows = anchored_names(page)
    problems: list[str] = []
    for heading in ("### Functions", "### Arguments"):
        for entry in list_items(section(guide, heading)):
            listed = LISTED_NAME.match(entry)
            assert listed is not None, f"an entry that names no function: {entry}"
            name = listed["argument"] or listed["function"]
            link = ROW_LINK.search(entry)
            linked = link["anchor"] if link else None
            expected = anchor_for(name) if name in rows else None
            if linked != expected:
                problems.append(f"{entry} (links {linked}, expected {expected})")
    return problems


def test_every_public_names_row_anchors_its_name():
    names = anchored_names(text(CONVENTION_PAGE))

    assert "request_get" in names
    assert {name: anchor for name, anchor in names.items() if anchor != anchor_for(name)} == {}


def test_every_guide_entry_with_a_row_links_to_it():
    assert missing_row_links(text(CONVENTION_PAGE), text(GUIDE)) == []


def test_the_link_check_finds_a_planted_entry_without_its_link():
    guide = text(GUIDE)
    planted = re.sub(r"\s+\[Reason\]\(api-convention\.md#name-request-get\)\.", "", guide)

    assert planted != guide
    problems = missing_row_links(text(CONVENTION_PAGE), planted)

    assert len(problems) == 1
    assert problems[0].startswith("`request_get`: removed;")


def rule_families(headings: list[str]) -> set[str]:
    """The family prefixes of the rule IDs in ``headings``, such as ``"N"`` for N-3."""
    return {rule.split("-", 1)[0] for rule in headings}


def undefined_rules(page: str) -> set[str]:
    """The rule IDs ``page`` cites, in a family it has rules of, that no rule heading defines.

    The families come from the page's own headings, so a family the page adds is checked
    with no edit here.
    """
    headings = RULE_HEADING.findall(page)
    families = "".join(sorted(rule_families(headings)))
    return set(re.findall(rf"\b[{families}]-\d+\b", page)) - set(headings)


def test_every_rule_the_page_cites_is_a_rule_on_the_page():
    page = text(CONVENTION_PAGE)
    headings = RULE_HEADING.findall(page)

    assert undefined_rules(page) == set()
    for prefix in rule_families(headings):
        numbers = [int(rule.split("-", 1)[1]) for rule in headings if rule.startswith(f"{prefix}-")]
        assert numbers == sorted(numbers), f"{prefix}- rules out of ID order"
    assert set(FAILURE_RULES) <= set(headings)


def test_the_citation_check_finds_a_planted_model_rule_the_page_lacks():
    page = text(CONVENTION_PAGE)
    planted = page.replace("\n### M-1 ", "\nSee M-9.\n\n### M-1 ", 1)

    assert planted != page
    assert undefined_rules(planted) == {"M-9"}


@pytest.mark.parametrize("rule", FAILURE_RULES)
def test_each_failure_rule_is_marked_for_review(rule: str):
    body = text(CONVENTION_PAGE).split(f"\n### {rule} ", 1)[1].split("\n### ", 1)[0]

    assert [line for line in body.splitlines() if line.startswith("**Mark")] == ["**Mark:** Review"]


def test_inputs_point_to_the_reference_section():
    page = text(CONVENTION_PAGE)
    intro = page.split("\n## ", 1)[0]
    [reference_entry] = [item for item in list_items(intro) if item.startswith("[API reference]")]
    rule = page.split("\n### R-6 ", 1)[1].split("\n### ", 1)[0]
    [input_bullet] = [
        item for item in list_items(rule) if item.startswith("**An input checked before sending.**")
    ]
    reference = text(REFERENCE_PAGE)

    assert NUMBERS_LINK in reference_entry
    assert NUMBERS_LINK in input_bullet
    assert reference.index(NUMBERS_HEADING + "\n") > reference.index("```{eval-rst}\n")


def test_the_reference_section_states_the_digit_bound():
    numbers = section(text(REFERENCE_PAGE), NUMBERS_HEADING)
    bounds = re.findall(r"more than (\d+) digits", numbers)

    assert bounds != []
    assert {int(bound) for bound in bounds} == {_MAX_DIGITS}
