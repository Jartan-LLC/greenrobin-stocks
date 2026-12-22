"""Getting started and the examples page keep the password out of the programs they publish.

Their programs are the ones users paste, so each calls ``login`` with the username only and
``login`` asks for the password without echoing it; the first program also says never to commit a
real password. The authentication and migration guides keep their ``<password>`` placeholders and
are not checked here.
"""

import ast
import re

import pytest

from tests.examples.runner import PAGES, PROJECT_ROOT, project_walks

PASSWORD_FREE_PAGES = (f"{PAGES}/getting-started.md", f"{PAGES}/examples.md")
GETTING_STARTED = f"{PAGES}/getting-started.md"
FIRST_PROGRAM = "## A first program on Client"


def _login_calls(path: str) -> list[ast.Call]:
    """Every call to a name or attribute ``login`` in the page's runnable blocks."""
    return [
        node
        for block in project_walks()[path].blocks
        for node in ast.walk(ast.parse(block.text))
        if isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Attribute) and node.func.attr == "login")
            or (isinstance(node.func, ast.Name) and node.func.id == "login")
        )
    ]


@pytest.mark.parametrize("path", PASSWORD_FREE_PAGES)
def test_every_login_call_passes_the_username_only(path: str) -> None:
    calls = _login_calls(path)

    assert calls, f"{path} has no login call"
    passing_more = [ast.unparse(call) for call in calls if len(call.args) != 1 or call.keywords]
    assert passing_more == []


def _first_program_paragraphs() -> list[str]:
    """The first program's text before its block, one entry per paragraph or list item."""
    text = (PROJECT_ROOT / GETTING_STARTED).read_text(encoding="utf-8")
    start = text.index(FIRST_PROGRAM)
    before_block = text[start : text.index("```python", start)]
    return [" ".join(part.split()) for part in re.split(r"\n\s*\n|\n(?=\d+\. )", before_block)]


def test_the_first_program_says_never_to_commit_a_real_password() -> None:
    def warns(paragraph: str) -> bool:
        lowered = paragraph.lower()
        return all(word in lowered for word in ("never", "commit", "real password"))

    assert any(warns(paragraph) for paragraph in _first_program_paragraphs())
