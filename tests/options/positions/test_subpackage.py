"""The option position, event and history exports and methods, through the public surface.

Each check asserts this part's own names, by subset, never a full list other code extends.
"""

import inspect

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, _options

pytestmark = pytest.mark.unit

EXPORTS = (
    "OptionPosition",
    "OptionAggregatePosition",
    "OptionAggregatePositionLeg",
    "OptionHistoricalBar",
    "OptionHistoricalsKeywords",
)
METHODS = (
    "get_all_option_positions",
    "get_open_option_positions",
    "get_aggregate_positions",
    "get_aggregate_open_positions",
    "get_events",
    "get_option_historicals",
)
PRIVATE_HELPERS = (
    "position_list",
    "account_positions",
    "option_events",
    "option_history",
    "check_history_options",
    "history_bars",
)


def test_the_exports_are_listed_in_the_contracts_order():
    positions = [greenrobin_stocks.__all__.index(name) for name in EXPORTS]

    assert positions == sorted(positions)


@pytest.mark.parametrize("name", EXPORTS)
def test_each_export_is_a_documented_class_resolving_from_the_root_and_the_slot(name: str):
    exported = getattr(greenrobin_stocks, name)

    assert isinstance(exported, type)
    assert inspect.getdoc(exported)
    assert getattr(_options, name) is exported
    assert name in _options.__all__


def test_the_series_model_is_private():
    for namespace in (_options, greenrobin_stocks):
        assert "OptionHistoricalSeries" not in namespace.__all__


@pytest.mark.parametrize("name", METHODS)
def test_each_method_is_on_both_clients_a_coroutine_on_async_client(name: str):
    assert not inspect.iscoroutinefunction(getattr(Client, name))
    assert inspect.iscoroutinefunction(getattr(AsyncClient, name))


@pytest.mark.parametrize("name", PRIVATE_HELPERS)
def test_the_slot_root_re_imports_no_helper(name: str):
    assert not hasattr(_options, name)


REMOVED = "get_market_options"


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_neither_client_class_has_get_market_options(cls: type):
    with pytest.raises(AttributeError):
        getattr(cls, REMOVED)
    assert REMOVED not in dir(cls)


def test_neither_harness_client_has_get_market_options(client: Client):
    with pytest.raises(AttributeError):
        getattr(client, REMOVED)
