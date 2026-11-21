"""Tests that the support contract, ``docs/support.md``, states the deprecation rule (#60).

The rule binds every release from 4.0.0 on, and CONTRIBUTING.md sends contributors to it
before they rename or remove a public name. Only the ``## Deprecations`` section counts, so
the same words elsewhere on the page don't satisfy the check. The Python versions the page
lists are the ones ``pyproject.toml`` declares.
"""

import re
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "docs" / "support.md"
PYPROJECT = ROOT / "pyproject.toml"
_SUPPORTED = re.compile(r"supports Python ((?:3\.\d+(?:, | and )?)+)")
_CLASSIFIER = "Programming Language :: Python :: "
HEADING = "## Deprecations"
RULE = (
    "A deprecated public name emits `DeprecationWarning`",
    "for at least one minor release",
    "removed only in a major release",
    "applies from 4.0.0 on",
)


def deprecations_section(text: str) -> str | None:
    """Return the Deprecations section's body with whitespace collapsed, or None if absent."""
    lines = text.splitlines()
    if HEADING not in lines:
        return None
    body: list[str] = []
    for line in lines[lines.index(HEADING) + 1 :]:
        if line.startswith("## "):
            break
        body.append(line)
    return " ".join(" ".join(body).split())


def missing_statements(text: str) -> list[str]:
    """Name the parts of the rule a page's Deprecations section doesn't state."""
    body = deprecations_section(text)
    if body is None:
        return [HEADING]
    return [statement for statement in RULE if statement not in body]


def page(body: str, *, before: str = "", after: str = "") -> str:
    """Build a page with ``body`` under the Deprecations heading, between two other sections."""
    return (
        f"# Support contract\n\n## Which versions get fixes\n\n{before}\n\n"
        f"{HEADING}\n\n{body}\n\n## Later\n\n{after}\n"
    )


def test_the_page_states_the_rule() -> None:
    assert missing_statements(PAGE.read_text(encoding="utf-8")) == []


def test_a_statement_wrapped_across_lines_counts() -> None:
    body = "\n".join(statement.replace(" ", "\n") for statement in RULE)
    assert missing_statements(page(body)) == []


def test_flags_a_page_without_the_section() -> None:
    text = page("\n".join(RULE)).replace(HEADING, "## Removals")
    assert missing_statements(text) == [HEADING]


@pytest.mark.parametrize("omitted", RULE)
def test_flags_each_missing_statement(omitted: str) -> None:
    body = "\n".join(statement for statement in RULE if statement != omitted)
    assert missing_statements(page(body)) == [omitted]


@pytest.mark.parametrize("where", ["before", "after"])
def test_flags_the_rule_stated_only_outside_the_section(where: str) -> None:
    rule = "\n".join(RULE)
    text = page("Names change only as the migration guide says.", **{where: rule})
    assert missing_statements(text) == list(RULE)


def test_the_page_lists_the_python_versions_pyproject_declares() -> None:
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]
    classified = [
        c.removeprefix(_CLASSIFIER)
        for c in project["classifiers"]
        if c.startswith(_CLASSIFIER) and "." in c.removeprefix(_CLASSIFIER)
    ]
    text = " ".join(PAGE.read_text(encoding="utf-8").split())
    supported = _SUPPORTED.search(text)
    assert supported is not None
    assert re.findall(r"3\.\d+", supported.group(1)) == classified
    assert f"`{project['requires-python']}`" in text
