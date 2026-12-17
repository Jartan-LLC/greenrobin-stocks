"""The markets' Raises sections name the exceptions their reads raise, on both clients.

A read that follows a ``todays_hours`` or ``next_open_hours`` link raises
``IncompleteResponseError`` for an absent link and ``UnexpectedResponseError`` for one it
refuses; a paged read raises ``UnexpectedResponseError`` for a page it can't use.
"""

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    IncompleteResponseError,
    UnexpectedResponseError,
)
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit

LINK_READS = (
    "get_market_today_hours",
    "get_market_next_open_hours",
    "get_market_next_open_hours_after_date",
)
PAGED_READS = ("get_markets", "get_top_movers_sp500")


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", LINK_READS)
def test_a_link_read_names_the_absent_and_the_refused_link(cls: type, name: str):
    assert {IncompleteResponseError, UnexpectedResponseError} <= raised(getattr(cls, name))


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("name", PAGED_READS)
def test_a_paged_read_names_the_unusable_page(cls: type, name: str):
    assert UnexpectedResponseError in raised(getattr(cls, name))
