"""The authentication guide's section on the keep-alive: it comes after the ``refresh_token()``
section, states each required term, states the constructors' default, names only what exists, and
holds no credential.
"""

import ast
import inspect
import re
import sys
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client

pytestmark = pytest.mark.unit

PAGE = Path(__file__).parents[2] / "docs" / "authentication.md"

REFRESH = "Refreshing from a scheduled job"
SECTION = "Keeping a session alive"

REQUIRED_TERMS = (
    "`keep_alive_age`",
    "keep_alive_age=None",
    "24 hours",
    "unproven",
    "5 to 8 days",
    "3.4.16",
    "token login",
    "`refresh_token()`",
    "FullLoginRequiredError",
    "RetryLaterError",
)

# Every parameter, method, class and exception the section names in a code span or its block.
NAMES = (
    "keep_alive_age",
    "expires_in",
    "Client",
    "AsyncClient",
    "refresh_token",
    "login",
    "login_with_tokens",
    "FullLoginRequiredError",
    "RetryLaterError",
    "ConnectionFailedError",
    "RequestTimeoutError",
)
# Code spans that are values, not names.
VALUES = {"None", "86400"}

TOKEN_SHAPES = (
    re.compile(r"[A-Za-z0-9_\-.~+/=]{40,}"),
    re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"),
)
FENCE = re.compile(r"```python\n(.*?)```", re.DOTALL)


def page_text() -> str:
    return PAGE.read_text(encoding="utf-8")


def section_text() -> str:
    """The section, up to the next heading after it."""
    text = page_text()
    start = text.index(f"\n## {SECTION}\n")
    end = text.find("\n## ", start + 1)
    return text[start:] if end == -1 else text[start:end]


def prose(text: str) -> str:
    return FENCE.sub("", text)


def span_name(span: str) -> str:
    """The name a code span refers to: ``refresh_token()`` and ``keep_alive_age=None`` give the name."""
    return span.removesuffix("()").split("=", 1)[0]


def code_spans(text: str) -> set[str]:
    return {span_name(span) for span in re.findall(r"`([^`\n]+)`", prose(text))}


def block_calls(text: str) -> list[ast.Call]:
    return [
        node
        for block in FENCE.findall(text)
        for node in ast.walk(ast.parse(block))
        if isinstance(node, ast.Call)
    ]


def block_names(text: str) -> set[str]:
    """The attributes the section's block reaches and the keywords it passes."""
    names: set[str] = set()
    for block in FENCE.findall(text):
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
    if name in greenrobin_stocks.__all__:
        return True
    return all(name in public_names(cls) for cls in (Client, AsyncClient))


def default_age() -> object:
    """The constructors' ``keep_alive_age`` default, which must be the same on both."""
    defaults = {
        inspect.signature(cls.__init__).parameters["keep_alive_age"].default
        for cls in (Client, AsyncClient)
    }
    (default,) = defaults
    return default


def test_the_section_follows_the_refresh_token_section():
    found = re.findall(r"^## (.+)$", page_text(), re.MULTILINE)

    assert REFRESH in found
    assert found.count(SECTION) == 1
    assert found.index(SECTION) > found.index(REFRESH)


@pytest.mark.parametrize("term", REQUIRED_TERMS)
def test_the_section_states_each_required_term(term: str):
    assert term in section_text()


def test_the_section_states_the_constructors_default_as_24_hours():
    default = default_age()

    assert default == 24 * 60 * 60
    assert f"24 hours (`{default}` seconds)" in section_text()


def test_the_block_builds_a_client_with_an_age_and_one_with_the_keep_alive_off():
    ages = [
        ast.literal_eval(keyword.value)
        for call in block_calls(section_text())
        for keyword in call.keywords
        if keyword.arg == "keep_alive_age"
    ]

    assert ages == [3600, None]


@pytest.mark.parametrize("name", NAMES)
def test_every_named_parameter_method_and_exception_exists(name: str):
    assert exists(name)


def test_a_name_on_neither_client_nor_exported_is_refused():
    assert not exists("keep_alive")
    assert not exists("keep_alive_seconds")


def test_every_code_span_and_block_name_in_the_section_is_checked():
    text = section_text()
    named = code_spans(text) | block_names(text)

    assert set(NAMES) <= named
    assert named - VALUES - set(NAMES) == set()


def test_a_section_added_after_it_is_not_part_of_this_one(monkeypatch: pytest.MonkeyPatch):
    shipped = section_text()
    shipped_page = page_text()
    later = "\n## A later section\n\nIt names `keep_alive`.\n"
    monkeypatch.setattr(sys.modules[__name__], "page_text", lambda: shipped_page + later)

    assert section_text() == shipped


def test_the_section_holds_no_token_shaped_string():
    text = section_text()

    assert [match for shape in TOKEN_SHAPES for match in shape.findall(text)] == []
