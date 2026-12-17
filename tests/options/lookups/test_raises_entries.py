"""Option lookup routines and the instrument read name every exception that can reach their caller.

The option routines have no package path, so they are taken from their defining modules.
"""

from collections.abc import Callable

import pytest

from greenrobin_stocks import RequestFailedError, UnexpectedResponseError, UnreadableFieldError
from greenrobin_stocks._market_data import instrument_for_symbol
from greenrobin_stocks._options import chain_for_symbol
from greenrobin_stocks._options._lookups.chains import resolve_chain, resolve_chains
from greenrobin_stocks._options._lookups.indexes import index_chains, listed_chains
from greenrobin_stocks._options._lookups.search import search_options
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "routine", [chain_for_symbol, resolve_chain, resolve_chains, listed_chains, index_chains]
)
def test_each_chain_routine_names_a_failed_request(routine: Callable[..., object]):
    assert RequestFailedError in raised(routine)


def test_the_option_search_names_an_unexpected_page():
    assert UnexpectedResponseError in raised(search_options)


def test_the_instrument_read_names_an_unreadable_field():
    assert UnreadableFieldError in raised(instrument_for_symbol)
