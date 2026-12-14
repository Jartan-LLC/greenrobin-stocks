"""The authentication guide's renewal sections: refresh at login, renewal during use and sharing
one session file come after the login sections, state the margin the code uses, name only what
exists, and hold no credential. The sdist ships no ``docs/``, so the module is skipped there.
"""

import re

import pytest

import greenrobin_stocks
from greenrobin_stocks._sessions.renewal import RENEW_MARGIN_SECONDS
from tests.sessions.guide_support import (
    SKIP_WITHOUT_PAGE,
    code_spans,
    exists,
    headings,
    page_text,
    section,
    token_shaped,
)

pytestmark = [pytest.mark.unit, SKIP_WITHOUT_PAGE]

# The login sections' last; the renewal sections follow it.
LOGIN_LAST = "Why mfa_code is gone"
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
    "refresh_token",
    "scope",
    "expires_in",
    "session_path",
    "session_name",
    "store_session",
    "FullLoginRequiredError",
    "RetryLaterError",
    "ConnectionFailedError",
    "RequestTimeoutError",
    "RequestRefusedError",
    "SessionUsernameMismatchError",
    "LoginKind.STORED_SESSION",
    "AsyncClient",
)
# Attribute names the sections use alone, with the class they belong to.
ATTRIBUTES = {"status": "RequestRefusedError", "retry_after": "RetryLaterError"}
# Code spans that are values, not names: the NFS mount options are the server's, not ours.
VALUES = re.compile(r"\d+|store_session=False|local_lock=(?:flock|all)")


def sections_text() -> str:
    """The three renewal sections; the sections after them are left out."""
    return section(page_text(), SECTIONS[0], SECTIONS[-1])


def test_the_three_sections_follow_the_login_sections_in_order():
    found = headings(page_text(), 2)

    after = found[found.index(LOGIN_LAST) + 1 :]

    assert [title for title in after if title in SECTIONS] == list(SECTIONS)
    assert not set(SECTIONS) & set(found[: found.index(LOGIN_LAST)])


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
    for name, owner in ATTRIBUTES.items():
        assert owner in NAMES
        error = getattr(greenrobin_stocks, owner)(method="GET", url="https://example.test/")
        assert hasattr(error, name), name


def test_a_name_on_neither_client_nor_exported_is_refused():
    assert not exists("refresh_now")
    assert not exists("RENEW_MARGIN_SECONDS")
    assert not exists("LoginKind.RENEWED")


def test_every_code_span_in_the_sections_is_a_checked_name_or_a_value():
    spans = {span.removesuffix("()") for span in code_spans(sections_text())}

    unchecked = {span for span in spans if not VALUES.fullmatch(span)} - {*NAMES, *ATTRIBUTES}

    assert set(NAMES) <= spans
    assert not unchecked


def test_a_section_added_after_them_is_not_part_of_the_sections():
    later = "\n## A later section\n\nIt names `keep_alive_age`.\n"

    assert section(page_text() + later, SECTIONS[0], SECTIONS[-1]) == sections_text()


def test_the_sections_hold_no_token_shaped_string():
    assert token_shaped(sections_text()) == []
