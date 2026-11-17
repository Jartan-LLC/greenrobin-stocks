"""The authentication guide's renewal sections: refresh at login, renewal during use and sharing
one session file come after Scope 1's sections, state the margin the code uses, name only what
exists, and hold no credential.
"""

import inspect
import re
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._sessions.renewal import RENEW_MARGIN_SECONDS

pytestmark = pytest.mark.unit

PAGE = Path(__file__).parents[2] / "docs" / "authentication.md"

# Scope 1's last section; this scope's sections follow it.
SCOPE_1_LAST = "Why mfa_code is gone"
SECTIONS = (
    "Refreshing a stored session at login",
    "Renewal during use",
    "Sharing one session file",
)

REQUIRED_TERMS = ("FullLoginRequiredError", "RetryLaterError", "expires_in", "401", "login()")

# Every method, parameter and exception these sections name in a code span; a dotted name is
# an attribute of an exported class or of the exception it raises.
NAMES = (
    "login",
    "login_with_tokens",
    "scope",
    "expires_in",
    "session_path",
    "session_name",
    "store_session",
    "FullLoginRequiredError",
    "RetryLaterError",
    "RequestRefusedError",
    "LoginKind.STORED_SESSION",
    "AsyncClient",
)
# Attribute names the sections use alone, with the class they belong to.
ATTRIBUTES = {"status": "RequestRefusedError"}
# Code spans that are values, not names.
VALUES = re.compile(r"\d+|store_session=False")

TOKEN_SHAPE = re.compile(r"[A-Za-z0-9_\-.~+/=]{40,}")


def page_text() -> str:
    return PAGE.read_text(encoding="utf-8")


def sections_text() -> str:
    """The page from this scope's first section on."""
    text = page_text()
    start = text.index(f"\n## {SECTIONS[0]}\n")
    return text[start:]


def code_spans(text: str) -> set[str]:
    return set(re.findall(r"`([^`\n]+)`", text))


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
    owner, _, attribute = name.rpartition(".")
    if owner:
        return owner in greenrobin_stocks.__all__ and hasattr(
            getattr(greenrobin_stocks, owner), attribute
        )
    if name in greenrobin_stocks.__all__:
        return True
    return all(name in public_names(cls) for cls in (Client, AsyncClient))


def test_the_three_sections_follow_scope_1s_last_section_in_order():
    found = re.findall(r"^## (.+)$", page_text(), re.MULTILINE)

    after = found[found.index(SCOPE_1_LAST) + 1 :]

    assert [title for title in after if title in SECTIONS] == list(SECTIONS)
    assert not set(SECTIONS) & set(found[: found.index(SCOPE_1_LAST)])


@pytest.mark.parametrize("term", REQUIRED_TERMS)
def test_the_sections_state_each_required_term(term: str):
    assert term in sections_text()


def test_the_sections_state_the_margin_the_code_uses():
    text = " ".join(sections_text().split())

    assert f"within {RENEW_MARGIN_SECONDS} seconds of it" in text


@pytest.mark.parametrize("name", NAMES)
def test_every_named_method_parameter_and_exception_exists(name: str):
    assert exists(name)


def test_every_attribute_named_alone_is_on_its_exception():
    refused = greenrobin_stocks.RequestRefusedError(method="GET", url="https://example.test/")

    for name, owner in ATTRIBUTES.items():
        assert owner in NAMES
        assert hasattr(refused, name), name


def test_a_name_on_neither_client_nor_exported_is_refused():
    assert not exists("refresh_now")
    assert not exists("RENEW_MARGIN_SECONDS")
    assert not exists("LoginKind.RENEWED")


def test_every_code_span_in_the_sections_is_a_checked_name_or_a_value():
    spans = {span.removesuffix("()") for span in code_spans(sections_text())}

    unchecked = {span for span in spans if not VALUES.fullmatch(span)} - {*NAMES, *ATTRIBUTES}

    assert set(NAMES) <= spans
    assert not unchecked


def test_the_sections_hold_no_token_shaped_string():
    assert TOKEN_SHAPE.findall(sections_text()) == []
