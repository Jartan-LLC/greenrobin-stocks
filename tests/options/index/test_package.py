"""The index names on the options package root, and the docstrings of the methods taking them.

Each check asserts the index path's own names only, never a full list other code extends.
"""

import inspect

import pytest

import greenrobin_stocks
import greenrobin_stocks._options as slot
from greenrobin_stocks import AmbiguousOptionError, AsyncClient, Client
from greenrobin_stocks._options import INDEX_SYMBOLS
from tests.docstring_raises import raised

pytestmark = pytest.mark.unit

NAMES = ("INDEX_SYMBOLS", "is_index_symbol", "index_chain_ids")
CLIENTS = pytest.mark.parametrize("client", [Client, AsyncClient], ids=["Client", "AsyncClient"])
# Every public method that takes a ticker, so each must say it takes an index too.
METHODS = (
    "get_chains",
    "find_tradable_options",
    "get_option_instrument_data",
    "get_option_market_data",
    "get_option_historicals",
    "find_options_by_expiration",
    "find_options_by_strike",
    "find_options_by_expiration_and_strike",
    "find_options_by_specific_profitability",
)
# The methods that raise on an index's several chains or on a contract two of them list.
AMBIGUITY_METHODS = (
    "get_chains",
    "get_option_instrument_data",
    "get_option_market_data",
    "get_option_historicals",
)


def doc_of(client: type, method: str) -> str:
    """The method's docstring with its whitespace runs made single spaces."""
    doc = inspect.getdoc(getattr(client, method))
    assert doc is not None
    return " ".join(doc.split())


def test_the_index_symbols_are_the_five_the_docs_name():
    # Pinned on purpose: the method docstrings name these five, so a change to the set the
    # index path takes should be a deliberate one.
    assert INDEX_SYMBOLS == ("SPX", "NDX", "VIX", "RUT", "XSP")


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("module", [greenrobin_stocks, slot], ids=lambda m: m.__name__)
def test_no_index_name_is_exported(name: str, module: object):
    assert hasattr(slot, name)
    assert name not in module.__all__  # type: ignore[attr-defined]


@pytest.mark.parametrize("method", METHODS)
@CLIENTS
def test_each_docstring_names_the_five_index_symbols(client: type, method: str):
    doc = doc_of(client, method)
    assert [symbol for symbol in INDEX_SYMBOLS if symbol not in doc] == []


@pytest.mark.parametrize("method", AMBIGUITY_METHODS)
@CLIENTS
def test_each_ambiguity_raiser_names_ambiguous_option_error_in_raises(client: type, method: str):
    assert AmbiguousOptionError in raised(getattr(client, method))
