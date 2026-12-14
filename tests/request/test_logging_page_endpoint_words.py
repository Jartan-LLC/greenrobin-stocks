"""The logging page's "Never logged" section names exactly the endpoint words redaction keeps.

A backticked token holding a digit and no ``/``, ``:`` or ``{`` is a lone path word, as
opposed to a URL or ``{id}``; those tokens must be ``ENDPOINT_WORDS``, so a word added to or
dropped from the constant fails here until the page follows. The sdist ships no ``docs/``, so
the module is skipped there.
"""

import re

import pytest

from greenrobin_stocks._request.redaction import ENDPOINT_WORDS
from tests.docs_build import WITHOUT_DOCS
from tests.request.test_logging_page import page_text, section

pytestmark = [pytest.mark.unit, pytest.mark.skipif(WITHOUT_DOCS, reason="the sdist ships no docs/")]


def endpoint_words(text: str) -> set[str]:
    """Return the backticked tokens in ``text`` that hold a digit and no ``/``, ``:`` or ``{``."""
    tokens = re.findall(r"`([^`]+)`", text)
    return {
        token
        for token in tokens
        if any(c.isdigit() for c in token) and not any(c in token for c in "/:{")
    }


def test_the_never_logged_section_names_exactly_the_kept_endpoint_words():
    never_logged = section(page_text(), "Never logged")

    assert endpoint_words(never_logged) == ENDPOINT_WORDS


def test_the_filter_keeps_lone_words_and_drops_urls_and_the_id_placeholder():
    text = "`v1`, `x-api-key`, `{id}`, `https://h.com/v2/`, `a:1`, `api/v1` and `oauth2`"

    assert endpoint_words(text) == {"v1", "oauth2"}
