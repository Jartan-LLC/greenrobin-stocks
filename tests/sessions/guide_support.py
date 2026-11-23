"""Reading ``docs/authentication.md`` for its tests: its sections, the code spans and blocks in
them, the clients' public names, and the token shapes no part of it may hold.

The sdist ships no ``docs/``, so each guide test module skips through ``SKIP_WITHOUT_PAGE``.
"""

import ast
import inspect
import re
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client

DOCS = Path(__file__).parents[2] / "docs"
PAGE = DOCS / "authentication.md"

# Keyed to the site's conf.py, which the sdist leaves out, so a checkout that has lost the page
# fails its tests instead of skipping them.
SKIP_WITHOUT_PAGE = pytest.mark.skipif(
    not (DOCS / "conf.py").is_file(), reason="the sdist ships no docs/authentication.md"
)

# A real token is a long run of token characters; a device token is a UUID.
TOKEN_SHAPES = (
    re.compile(r"[A-Za-z0-9_\-.~+/=]{40,}"),
    re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"),
)


def page_text() -> str:
    return PAGE.read_text(encoding="utf-8")


def headings(text: str, level: int) -> list[str]:
    return re.findall(rf"^{'#' * level} (.+)$", text, re.MULTILINE)


def section(text: str, first: str, last: str | None = None) -> str:
    """The ``## first`` section, or ``first`` to ``last``, up to the next heading after it."""
    start = text.index(f"\n## {first}\n")
    end = text.find("\n## ", text.index(f"\n## {last or first}\n", start) + 1)
    return text[start:] if end == -1 else text[start:end]


def python_blocks(text: str) -> list[str]:
    return re.findall(r"^```python\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)


def prose(text: str) -> str:
    """The text without its fenced code blocks."""
    return re.sub(r"^```.*?^```$", "", text, flags=re.MULTILINE | re.DOTALL)


def code_spans(text: str) -> set[str]:
    return set(re.findall(r"`([^`\n]+)`", prose(text)))


def block_names(text: str) -> set[str]:
    """The attributes the text's ``python`` blocks reach and the keywords they pass."""
    names: set[str] = set()
    for block in python_blocks(text):
        for node in ast.walk(ast.parse(block)):
            if isinstance(node, ast.Attribute):
                names.add(node.attr)
            elif isinstance(node, ast.keyword) and node.arg is not None:
                names.add(node.arg)
    return names


def public_names(cls: type) -> set[str]:
    """A client's public methods and the parameters of them and of its constructor."""
    names: set[str] = set()
    for name, member in inspect.getmembers(cls, callable):
        if name.startswith("_") and name != "__init__":
            continue
        if not name.startswith("_"):
            names.add(name)
        names |= set(inspect.signature(member).parameters) - {"self"}
    return names


def exists(name: str) -> bool:
    """Whether the package exports ``name``, or both clients have it as a method or parameter.

    A dotted name is an attribute of an exported class.
    """
    owner, _, attribute = name.rpartition(".")
    if owner:
        return owner in greenrobin_stocks.__all__ and hasattr(
            getattr(greenrobin_stocks, owner), attribute
        )
    if name in greenrobin_stocks.__all__:
        return True
    return all(name in public_names(cls) for cls in (Client, AsyncClient))


def token_shaped(text: str) -> list[str]:
    return [match for shape in TOKEN_SHAPES for match in shape.findall(text)]
