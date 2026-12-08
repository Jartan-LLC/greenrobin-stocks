"""The authentication guide's section on the keep-alive: it comes after the ``refresh_token()``
section, states each required term, states the constructors' default, names only what exists, and
holds no credential. The sdist ships no ``docs/``, so the module is skipped there.
"""

import ast
import inspect

import pytest

from greenrobin_stocks import AsyncClient, Client
from tests.sessions.guide_support import (
    SKIP_WITHOUT_PAGE,
    block_names,
    code_spans,
    exists,
    headings,
    page_text,
    python_blocks,
    section,
    token_shaped,
)

pytestmark = [pytest.mark.unit, SKIP_WITHOUT_PAGE]

REFRESH = "Refreshing from a scheduled job"
SECTION = "Keeping a session alive"

REQUIRED_TERMS = (
    "`keep_alive_age`",
    "keep_alive_age=None",
    "24 hours",
    "Robinhood doesn't say how long a session lasts",
    "unknown age",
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


def section_text() -> str:
    return section(page_text(), SECTION)


def span_name(span: str) -> str:
    """The name a code span refers to: ``refresh_token()`` and ``keep_alive_age=None`` give the name."""
    return span.removesuffix("()").split("=", 1)[0]


def block_calls(text: str) -> list[ast.Call]:
    return [
        node
        for block in python_blocks(text)
        for node in ast.walk(ast.parse(block))
        if isinstance(node, ast.Call)
    ]


def default_age() -> object:
    """The constructors' ``keep_alive_age`` default, which must be the same on both."""
    defaults = {
        inspect.signature(cls.__init__).parameters["keep_alive_age"].default
        for cls in (Client, AsyncClient)
    }
    (default,) = defaults
    return default


def test_the_section_follows_the_refresh_token_section():
    found = headings(page_text(), 2)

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
    named = {span_name(span) for span in code_spans(text)} | block_names(text)

    assert set(NAMES) <= named
    assert named - VALUES - set(NAMES) == set()


def test_a_section_added_after_it_is_not_part_of_this_one():
    later = "\n## A later section\n\nIt names `keep_alive`.\n"

    assert section(page_text() + later, SECTION) == section_text()


def test_the_section_holds_no_token_shaped_string():
    assert token_shaped(section_text()) == []
