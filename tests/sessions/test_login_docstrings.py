"""``login``'s documented outcomes and ``VerificationTimeoutError.step``'s values.

Both ``login`` twins' ``Raises:`` sections name every exception a login raises of its own,
checked by structure only. ``step``'s values are read from the five constants the
verification and the re-login raise with, and each text that lists them names exactly those
five: the exception's docstring, the authentication guide's login-failure bullet, the migration
guide's bullet and the error guide's entry. No phrase is pinned. The two ``docs/`` pages are
skipped where the sdist has no ``docs/``.
"""

import re
from collections.abc import Callable

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    RetryLaterError,
    SessionUsernameMismatchError,
    UnexpectedResponseError,
    VerificationTimeoutError,
)
from greenrobin_stocks._sessions import login, verification
from tests.docstring_raises import entries, raised
from tests.examples.error_handling import PAGE_PATH, entries as guide_entries
from tests.examples.runner import project_walks
from tests.sessions.guide_support import DOCS, SKIP_WITHOUT_PAGE

pytestmark = pytest.mark.unit

STEPS = {
    verification.CHALLENGE_STEP,
    verification.APPROVAL_STEP,
    verification.CODE_STEP,
    verification.COMPLETION_STEP,
    login.RELOGIN_STEP,
}
# A step value as a text writes it: a quoted string, in a code span or a docstring literal.
QUOTED = re.compile(r'`+"([^"`]+)"`+')
BULLET_START = "- `VerificationTimeoutError`"


def quoted_values(text: str) -> set[str]:
    return set(QUOTED.findall(text))


def bullet(text: str) -> str:
    """The Markdown bullet that starts with ``BULLET_START``, up to the next bullet or blank line."""
    start = text.index(BULLET_START)
    end = re.compile(r"\n(?:- |\n)").search(text, start + 1)
    return text[start:] if end is None else text[start : end.start()]


@pytest.mark.parametrize("method", [Client.login, AsyncClient.login], ids=["sync", "async"])
def test_each_login_twin_raises_section_names_every_outcome(
    method: Callable[..., object],
) -> None:
    named = raised(method)

    assert {
        TypeError,
        UnexpectedResponseError,
        RetryLaterError,
        SessionUsernameMismatchError,
    } <= named


def test_run_login_raises_section_names_type_error() -> None:
    assert TypeError in raised(login.run_login)


def test_the_step_attribute_lists_every_step() -> None:
    step = entries(VerificationTimeoutError, "Attributes")["step"]

    assert quoted_values(step) == STEPS


def test_the_error_guide_entry_lists_every_step() -> None:
    entry = guide_entries(project_walks()[PAGE_PATH])["VerificationTimeoutError"]

    assert quoted_values(entry) == STEPS


@SKIP_WITHOUT_PAGE
@pytest.mark.parametrize("page", ["authentication.md", "migrating.md"])
def test_each_guide_bullet_lists_every_step(page: str) -> None:
    text = (DOCS / page).read_text(encoding="utf-8")

    assert quoted_values(bullet(text)) == STEPS
