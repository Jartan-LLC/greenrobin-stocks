"""The convention page states rule A-7, a Review rule: a choice that isn't a ``str`` raises ``TypeError``.

That A-7 has no ``_RULES`` entry is held by ``tests/test_convention.py``, whose table equals the
page's Checked rules. The sdist ships no ``docs/``, so the module is skipped there.
"""

import re
from pathlib import Path

import pytest

from tests.docs_build import WITHOUT_DOCS

CONVENTION_PAGE = Path(__file__).parents[2] / "docs" / "api-convention.md"

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/"),
]


def _section(page: str, heading_start: str, level: int) -> tuple[str, str]:
    """The first heading of ``level`` starting with ``heading_start``, and its body."""
    hashes = "#" * level
    match = re.search(rf"^{hashes} {re.escape(heading_start)}.*$", page, re.MULTILINE)
    assert match is not None, f"no {hashes} {heading_start} heading"
    rest = page[match.end() :]
    body = re.split(rf"^#{{1,{level}}} ", rest, maxsplit=1, flags=re.MULTILINE)[0]
    return match.group(0), body


def test_rule_a7_is_a_review_rule_after_a6_in_arguments() -> None:
    page = CONVENTION_PAGE.read_text(encoding="utf-8")
    _, arguments = _section(page, "Arguments", 2)

    a6 = arguments.find("\n### A-6 ")
    a7 = arguments.find("\n### A-7 ")
    assert a6 != -1
    assert a7 > a6

    heading, body = _section(page, "A-7 ", 3)
    assert "TypeError" in heading
    marks = [line for line in body.splitlines() if line.startswith("**Mark:**")]
    assert marks == ["**Mark:** Review"]
    assert any(line.startswith("**Applies to:**") for line in body.splitlines())
