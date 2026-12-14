"""The option-order exports, methods and the names other areas import from the package root.

Each check goes through ``greenrobin_stocks``, the clients and the names the
``_option_orders`` root offers, so a private module of the package can move or be renamed
without failing one.
"""

import inspect

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._option_orders import (
    OPTION_ORDERS_URL,
    OptionOrder,
    list_option_order_items,
)
from tests.option_orders.placement.support import METHODS as SINGLE_LEG_METHODS
from tests.option_orders.spreads.support import METHOD_NAMES as SPREAD_METHODS

pytestmark = pytest.mark.unit

EXPORTS = ("OptionOrder", "OptionOrderLeg", "OptionOrderExecution")
HISTORY_METHODS = (
    "get_all_option_orders",
    "get_option_order_info",
    "get_all_open_option_orders",
    "cancel_option_order",
    "cancel_all_option_orders",
)
METHODS = [*HISTORY_METHODS, *SINGLE_LEG_METHODS, *SPREAD_METHODS]


def test_the_exports_are_listed_in_order():
    positions = [greenrobin_stocks.__all__.index(name) for name in EXPORTS]

    assert positions == sorted(positions)


@pytest.mark.parametrize("name", EXPORTS)
def test_each_export_is_a_documented_class_resolving_from_the_root(name: str):
    exported = getattr(greenrobin_stocks, name)

    assert isinstance(exported, type)
    assert inspect.getdoc(exported)


def test_the_slot_root_offers_the_order_model_the_package_exports():
    assert OptionOrder is greenrobin_stocks.OptionOrder


def test_the_slot_roots_package_private_names_are_never_exported():
    assert OPTION_ORDERS_URL == "https://api.robinhood.com/options/orders/"
    assert callable(list_option_order_items)
    for name in ("OPTION_ORDERS_URL", "list_option_order_items"):
        assert name not in greenrobin_stocks.__all__
        assert not hasattr(greenrobin_stocks, name)


@pytest.mark.parametrize("name", METHODS)
def test_each_method_is_on_both_clients_a_coroutine_on_async_client(name: str):
    assert not inspect.iscoroutinefunction(getattr(Client, name))
    assert inspect.iscoroutinefunction(getattr(AsyncClient, name))
