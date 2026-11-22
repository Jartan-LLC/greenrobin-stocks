"""The authentication guide's section on ``refresh_token()``: it comes after renewal's sharing
section, states each required term, names only what exists, and holds no credential.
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

SHARING = "Sharing one session file"
SECTION = "Refreshing from a scheduled job"

REQUIRED_TERMS = (
    "`refresh_token()`",
    "`login()`",
    "FullLoginRequiredError",
    "RetryLaterError",
    "rotate",
    "once",
)

# Every method and exception the section names in a code span or calls in its script.
NAMES = (
    "refresh_token",
    "login",
    "Client",
    "AsyncClient",
    "FullLoginRequiredError",
    "RetryLaterError",
    "ConnectionFailedError",
    "RequestTimeoutError",
)
# Code spans that are values or Python keywords, not names.
VALUES = {"None", "async with"}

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


def code_spans(text: str) -> set[str]:
    return set(re.findall(r"`([^`\n]+)`", prose(text)))


def script_names(text: str) -> set[str]:
    """The attributes the section's script reaches: the class it builds and the methods it calls."""
    names: set[str] = set()
    for block in FENCE.findall(text):
        for node in ast.walk(ast.parse(block)):
            if isinstance(node, ast.Attribute):
                names.add(node.attr)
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


def test_the_section_follows_renewals_sharing_section():
    found = re.findall(r"^## (.+)$", page_text(), re.MULTILINE)

    assert SHARING in found
    assert found.count(SECTION) == 1
    assert found.index(SECTION) > found.index(SHARING)


@pytest.mark.parametrize("term", REQUIRED_TERMS)
def test_the_section_states_each_required_term(term: str):
    assert term in section_text()


def test_the_script_logs_in_and_calls_refresh_token_on_a_default_client():
    (script,) = FENCE.findall(section_text())

    assert "greenrobin_stocks.Client()" in script
    assert script.index("rh.login()") < script.index("rh.refresh_token()")


@pytest.mark.parametrize("name", NAMES)
def test_every_named_method_and_exception_exists(name: str):
    assert exists(name)


def test_refresh_token_is_a_method_of_both_clients_taking_no_argument():
    for cls in (Client, AsyncClient):
        assert list(inspect.signature(cls.refresh_token).parameters) == ["self"]
    assert inspect.iscoroutinefunction(AsyncClient.refresh_token)


def test_a_name_on_neither_client_nor_exported_is_refused():
    assert not exists("refresh_now")
    assert not exists("keep_alive")


def test_every_code_span_and_script_name_in_the_section_is_checked():
    text = section_text()
    spans = {span.removesuffix("()") for span in code_spans(text)}

    unchecked = (spans | script_names(text)) - VALUES - set(NAMES)

    assert set(NAMES) <= spans | script_names(text)
    assert not unchecked


def test_a_section_added_after_it_is_not_part_of_this_one(monkeypatch: pytest.MonkeyPatch):
    shipped = section_text()
    shipped_page = page_text()
    later = "\n## A later section\n\nIt names `keep_alive_age`.\n"
    monkeypatch.setattr(sys.modules[__name__], "page_text", lambda: shipped_page + later)

    assert section_text() == shipped


def test_the_section_holds_no_token_shaped_string():
    text = section_text()

    assert [match for shape in TOKEN_SHAPES for match in shape.findall(text)] == []
