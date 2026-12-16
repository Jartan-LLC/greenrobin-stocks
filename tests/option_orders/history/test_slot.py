"""The option-order exports, methods and the names other areas import from the package root.

Each check goes through ``greenrobin_stocks``, the clients and the names the
``_option_orders`` root offers, so a private module of the package can move or be renamed
without failing one. The composition checks alone read the sub-packages, since the root's
docstring states how it composes them.
"""

import inspect
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client, _option_orders
from greenrobin_stocks._core import AsyncCore, SyncCore, check_exports, check_members
from greenrobin_stocks._option_orders import (
    OPTION_ORDERS_URL,
    OptionOrder,
    _cancels,
    _history,
    _placement,
    _spreads,
    list_option_order_items,
)
from tests.client.imports_support import imported, within
from tests.option_orders.placement.support import METHODS as SINGLE_LEG_METHODS
from tests.option_orders.spreads.support import METHOD_NAMES as SPREAD_METHODS

pytestmark = pytest.mark.unit

SUBPACKAGES = (_history, _cancels, _placement, _spreads)
SLOT_DIR = Path(_option_orders.__file__).parent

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


# The re-exports keep only what another package imports; tests import the rest from the
# defining module.
TRIMMED = ("build_option_order", "list_option_orders", "read_option_order", "read_option_orders")


@pytest.mark.parametrize("name", [*TRIMMED, "order_of_reply"])
def test_the_slot_root_doesnt_re_export_a_name_no_other_package_imports(name: str):
    assert not hasattr(_option_orders, name)


@pytest.mark.parametrize("name", TRIMMED)
def test_history_doesnt_re_export_a_name_no_other_package_imports(name: str):
    assert not hasattr(_history, name)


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


# The slot's composition: history, cancels, placement, spreads, in that order


def test_the_mixins_derive_from_the_sub_packages_in_order():
    assert _option_orders.SyncMethods.__bases__ == tuple(sub.SyncMethods for sub in SUBPACKAGES)
    assert _option_orders.AsyncMethods.__bases__ == tuple(sub.AsyncMethods for sub in SUBPACKAGES)


def test_the_exports_and_client_doc_merge_the_sub_packages_in_order():
    assert _option_orders.__all__ == [name for sub in SUBPACKAGES for name in sub.__all__]
    assert (
        "\n\n".join(sub.CLIENT_DOC for sub in SUBPACKAGES if sub.CLIENT_DOC)
        == _option_orders.CLIENT_DOC
    )


def test_the_shipped_slot_passes_its_own_checks():
    check_members(_option_orders.SyncMethods, SyncCore, [s.SyncMethods for s in SUBPACKAGES])
    check_members(_option_orders.AsyncMethods, AsyncCore, [s.AsyncMethods for s in SUBPACKAGES])
    check_exports((sub.__name__, vars(sub), sub.__all__) for sub in SUBPACKAGES)


@pytest.mark.parametrize("sub", ["_history", "_cancels", "_placement", "_spreads"])
def test_no_sub_package_imports_the_slot_root(sub: str):
    for path in (SLOT_DIR / sub).rglob("*.py"):
        assert "greenrobin_stocks._option_orders" not in list(imported(path)), path


def test_history_imports_no_sibling_sub_package():
    siblings = [
        f"greenrobin_stocks._option_orders.{sub}" for sub in ("_cancels", "_placement", "_spreads")
    ]
    for path in (SLOT_DIR / "_history").rglob("*.py"):
        assert not [
            name for name in imported(path) if any(within(name, sibling) for sibling in siblings)
        ], path
