"""The authentication guide's section on ``refresh_token()``: it comes after renewal's sharing
section, states each required term, names only what exists, and holds no credential. The sdist ships
no ``docs/``, so the module is skipped there.
"""

import builtins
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
# Python built-in exceptions the section names, such as what an unattended login raises.
BUILTIN_EXCEPTIONS = ("EOFError",)
# Code spans that are values or Python keywords, not names.
VALUES = {"None", "async with"}


def section_text() -> str:
    return section(page_text(), SECTION)


def test_the_section_follows_renewals_sharing_section():
    found = headings(page_text(), 2)

    assert SHARING in found
    assert found.count(SECTION) == 1
    assert found.index(SECTION) > found.index(SHARING)


@pytest.mark.parametrize("term", REQUIRED_TERMS)
def test_the_section_states_each_required_term(term: str):
    assert term in section_text()


def test_the_script_logs_in_and_calls_refresh_token_on_a_default_client():
    (script,) = python_blocks(section_text())

    assert "greenrobin_stocks.Client()" in script
    assert script.index("rh.login()") < script.index("rh.refresh_token()")


@pytest.mark.parametrize("name", NAMES)
def test_every_named_method_and_exception_exists(name: str):
    assert exists(name)


@pytest.mark.parametrize("name", BUILTIN_EXCEPTIONS)
def test_every_named_builtin_exception_is_one(name: str):
    assert issubclass(getattr(builtins, name), BaseException)


def test_refresh_token_is_a_method_of_both_clients_taking_no_argument():
    for cls in (Client, AsyncClient):
        assert list(inspect.signature(cls.refresh_token).parameters) == ["self"]
    assert inspect.iscoroutinefunction(AsyncClient.refresh_token)


def test_a_name_on_neither_client_nor_exported_is_refused():
    assert not exists("refresh_now")
    assert not exists("keep_alive")


def test_every_code_span_and_block_name_in_the_section_is_checked():
    text = section_text()
    spans = {span.removesuffix("()") for span in code_spans(text)}

    unchecked = (spans | block_names(text)) - VALUES - set(NAMES) - set(BUILTIN_EXCEPTIONS)

    assert set(NAMES) <= spans | block_names(text)
    assert not unchecked


def test_a_section_added_after_it_is_not_part_of_this_one():
    later = "\n## A later section\n\nIt names `keep_alive_age`.\n"

    assert section(page_text() + later, SECTION) == section_text()


def test_the_section_holds_no_token_shaped_string():
    assert token_shaped(section_text()) == []
