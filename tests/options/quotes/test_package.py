"""The option market-data and finder exports and methods, through the public surface.

Each check asserts this part's own names, by subset, never a full list other code extends.
"""

import dataclasses
import inspect

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, NoTradableChain, _options

pytestmark = pytest.mark.unit

EXPORTS = ("OptionQuote", "QuotedOption", "NoTradableChain", "ProfitabilityKeywords")
METHODS = (
    "get_option_market_data_by_id",
    "get_option_market_data",
    "find_options_by_expiration",
    "find_options_by_strike",
    "find_options_by_expiration_and_strike",
    "find_options_by_specific_profitability",
)
# Package-private: the batched read and its limit, which no namespace exports or re-imports.
PACKAGE_PRIVATE = ("quotes_for_options", "MARKET_DATA_BATCH")


def test_the_exports_are_listed_in_order():
    positions = [greenrobin_stocks.__all__.index(name) for name in EXPORTS]

    assert positions == sorted(positions)


@pytest.mark.parametrize("name", EXPORTS)
def test_each_export_is_a_documented_class_resolving_from_the_root_and_the_slot(name: str):
    exported = getattr(greenrobin_stocks, name)

    assert isinstance(exported, type)
    assert inspect.getdoc(exported)
    assert getattr(_options, name) is exported
    assert name in _options.__all__


def test_the_chainless_marker_compares_and_shows_by_its_symbol_and_is_frozen():
    marker = NoTradableChain("MSFT")

    assert marker == NoTradableChain("MSFT")
    assert marker != NoTradableChain("AAPL")
    assert repr(marker) == "NoTradableChain(symbol='MSFT')"
    with pytest.raises(dataclasses.FrozenInstanceError):
        marker.symbol = "AAPL"  # pyright: ignore[reportAttributeAccessIssue]


@pytest.mark.parametrize("name", PACKAGE_PRIVATE)
def test_the_batched_routine_and_its_limit_are_neither_exported_nor_on_the_slot(name: str):
    assert not hasattr(_options, name)
    for namespace in (_options, greenrobin_stocks):
        assert name not in namespace.__all__


@pytest.mark.parametrize("name", METHODS)
def test_each_method_is_on_both_clients_a_coroutine_on_async_client(name: str):
    assert not inspect.iscoroutinefunction(getattr(Client, name))
    assert inspect.iscoroutinefunction(getattr(AsyncClient, name))
