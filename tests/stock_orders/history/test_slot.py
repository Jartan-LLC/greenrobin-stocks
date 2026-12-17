"""The stock-orders slot, from ``_history``, ``_cancels``, ``_placement`` and ``_tax_lots``."""

from pathlib import Path
from types import ModuleType
from typing import cast

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import _stock_orders
from greenrobin_stocks._core import (
    AsyncCore,
    SyncCore,
    check_exports,
    check_members,
    new_sync_state,
)
from greenrobin_stocks._stock_orders import _cancels, _history, _placement, _tax_lots
from tests.client.imports_support import imported, is_slot_import_forbidden

pytestmark = pytest.mark.unit

SUBPACKAGES = (_history, _cancels, _placement, _tax_lots)
SIBLING_SUBPACKAGES = [
    pytest.param(_cancels, id="_cancels"),
    pytest.param(_placement, id="_placement"),
    pytest.param(_tax_lots, id="_tax_lots"),
]
SLOT_DIR = Path(_stock_orders.__file__).parent
# The vocabulary another package imports from _history; tests import the rest from the
# defining module.
VOCABULARY = (
    "ORDERS_URL",
    "build_stock_order",
    "by_account_asked",
    "order_of_reply",
    "list_order_items",
    "order_url",
)
EXPORTS = ["StockOrder", "StockOrderExecution", "StockOrderFilters"]


# The slot's shape


def test_the_mixins_derive_from_the_four_sub_packages_in_order():
    assert _stock_orders.SyncMethods.__bases__ == tuple(sub.SyncMethods for sub in SUBPACKAGES)
    assert _stock_orders.AsyncMethods.__bases__ == tuple(sub.AsyncMethods for sub in SUBPACKAGES)


def test_the_slot_exports_merge_the_sub_packages_in_order():
    assert _stock_orders.__all__ == (
        _history.__all__ + _cancels.__all__ + _placement.__all__ + _tax_lots.__all__
    )
    assert _history.__all__ == EXPORTS


def test_the_construction_hook_registers_nothing_and_history_adds_no_client_doc():
    state = new_sync_state(None)
    try:
        assert _stock_orders.construct(state) is None
        assert state._slots == {}
    finally:
        cast("httpx2.Client", state.http).close()
    assert _history.CLIENT_DOC == ""


# Only the shape the composition reads: each sibling's own tests check its content.
@pytest.mark.parametrize("sub", SIBLING_SUBPACKAGES)
def test_cancels_placement_and_tax_lots_exist_with_the_shape_the_slot_composes(sub: ModuleType):
    assert issubclass(sub.SyncMethods, SyncCore)
    assert issubclass(sub.AsyncMethods, AsyncCore)
    assert isinstance(sub.__all__, list)
    assert isinstance(sub.CLIENT_DOC, str)
    assert sub.__doc__


@pytest.mark.parametrize("name", VOCABULARY)
def test_each_vocabulary_name_is_in_history_and_never_exported(name: str):
    assert hasattr(_history, name)
    for namespace in (_stock_orders, *SUBPACKAGES, greenrobin_stocks):
        assert name not in namespace.__all__


def test_the_slot_re_imports_only_orders_url_and_list_order_items_from_history():
    assert _stock_orders.ORDERS_URL is _history.ORDERS_URL
    assert _stock_orders.list_order_items is _history.list_order_items
    assert [name for name in VOCABULARY if hasattr(_stock_orders, name)] == [
        "ORDERS_URL",
        "list_order_items",
    ]


# Clashes between this slot's sub-packages, refused by name and owners


class SampleHistory(SyncCore):
    def get_sample(self) -> None: ...


class SampleCancels(SyncCore):
    def get_sample(self) -> None: ...


class SampleSlot(SampleHistory, SampleCancels):
    pass


class SampleExport:
    pass


def test_a_member_two_sub_packages_define_fails_naming_it_and_both_owners():
    with pytest.raises(TypeError) as raised:
        check_members(SampleSlot, SyncCore, [SampleHistory, SampleCancels])

    message = str(raised.value)
    assert "'get_sample'" in message
    assert f"{__name__}.SampleHistory" in message
    assert f"{__name__}.SampleCancels" in message


def test_a_class_two_sub_packages_export_fails_naming_it_and_both_owners():
    groups = [
        (sub.__name__, {"SampleExport": SampleExport}, ["SampleExport"])
        for sub in (_history, _placement)
    ]

    with pytest.raises(TypeError, match="'SampleExport' is exported twice") as raised:
        check_exports(groups)

    assert "greenrobin_stocks._stock_orders._history" in str(raised.value)
    assert "greenrobin_stocks._stock_orders._placement" in str(raised.value)


def test_the_shipped_slot_passes_its_own_checks():
    check_members(_stock_orders.SyncMethods, SyncCore, [s.SyncMethods for s in SUBPACKAGES])
    check_members(_stock_orders.AsyncMethods, AsyncCore, [s.AsyncMethods for s in SUBPACKAGES])
    check_exports((sub.__name__, vars(sub), sub.__all__) for sub in SUBPACKAGES)


# Imports


def slot_modules() -> list[Path]:
    return sorted(SLOT_DIR.rglob("*.py"))


@pytest.mark.parametrize("path", slot_modules(), ids=lambda p: str(p.relative_to(SLOT_DIR)))
def test_no_module_imports_the_clients_the_root_or_a_public_module(path: Path):
    assert [name for name in imported(path) if is_slot_import_forbidden(name)] == []


@pytest.mark.parametrize("sub", ["_history", "_cancels", "_placement", "_tax_lots"])
def test_no_sub_package_imports_the_slot_root(sub: str):
    for path in (SLOT_DIR / sub).rglob("*.py"):
        assert "greenrobin_stocks._stock_orders" not in list(imported(path)), path


def test_history_imports_no_sibling_sub_package():
    siblings = ("_cancels", "_placement", "_tax_lots")
    for path in (SLOT_DIR / "_history").rglob("*.py"):
        assert not [
            name
            for name in imported(path)
            if any(name.startswith(f"greenrobin_stocks._stock_orders.{s}") for s in siblings)
        ], path


@pytest.mark.parametrize("name", ["list_stock_orders", "order_account_of_read", "read_stock_order"])
def test_history_doesnt_re_export_a_name_no_other_package_imports(name: str):
    assert not hasattr(_history, name)
