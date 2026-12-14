"""The kept endpoint words are exactly the digit-bearing path segments of the library's URLs.

The walk reads every string constant in the package's source that could be a URL or a path
(one holding a ``/`` and no whitespace, f-string parts included, docstrings left out), drops
a leading ``scheme://host``, and collects each path segment holding a digit. An endpoint
added with a new such word fails here until the word joins ``ENDPOINT_WORDS``; a word no
endpoint uses any more fails here until it leaves.
"""

import ast
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks._request.redaction import ENDPOINT_WORDS

pytestmark = pytest.mark.unit

PACKAGE = Path(greenrobin_stocks.__file__).parent
_DOCUMENTED = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)


def _docstrings(tree: ast.Module) -> set[int]:
    """Return the ids of the nodes holding a module, class or function docstring."""
    found: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, _DOCUMENTED) or not node.body:
            continue
        first = node.body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
            found.add(id(first.value))
    return found


def _path_strings(tree: ast.Module) -> list[str]:
    """Return the tree's non-docstring string constants holding a ``/`` and no whitespace."""
    skipped = _docstrings(tree)
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in skipped
        and "/" in node.value
        and not any(c.isspace() for c in node.value)
    ]


def _digit_segments(text: str) -> set[str]:
    """Return the segments holding a digit in ``text``'s path, its ``scheme://host`` dropped."""
    path = text.split("://", 1)[1].partition("/")[2] if "://" in text else text
    return {segment for segment in path.split("/") if any(c.isdigit() for c in segment)}


def test_the_kept_words_are_the_digit_bearing_segments_of_the_source_urls():
    found: set[str] = set()
    for source in sorted(PACKAGE.rglob("*.py")):
        for text in _path_strings(ast.parse(source.read_text(encoding="utf-8"))):
            found |= _digit_segments(text)

    assert found == ENDPOINT_WORDS


def test_the_walk_reads_f_string_parts_and_skips_docstrings():
    tree = ast.parse(
        '"""https://api.robinhood.com/v9/"""\n'
        'URL = f"{API}/v3/orders/{order_id}/"\n'
        'def f():\n    """https://x/v8/"""\n'
    )

    assert {s for text in _path_strings(tree) for s in _digit_segments(text)} == {"v3"}
