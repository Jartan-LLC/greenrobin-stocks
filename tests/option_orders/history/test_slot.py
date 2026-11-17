"""The option-orders slot composed from ``_history``, ``_placement`` and ``_spreads`` (OO-1, HD-1, HD-2).

Only the shape the composition reads is asserted of ``_placement`` and ``_spreads``: their
owners prove their content (R-37), so no case here breaks when they fill them.
"""

from pathlib import Path
from types import ModuleType
from typing import cast

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import _option_orders
from greenrobin_stocks._core import (
    AsyncCore,
    SyncCore,
    check_exports,
    check_members,
    new_sync_state,
)
from greenrobin_stocks._option_orders import _history, _placement, _spreads
from tests.client.test_core_imports import imported

pytestmark = pytest.mark.unit

SUBPACKAGES = (_history, _placement, _spreads)
SIBLING_SUBPACKAGES = [
    pytest.param(_placement, id="_placement"),
    pytest.param(_spreads, id="_spreads"),
]
SLOT_DIR = Path(_option_orders.__file__).parent
VOCABULARY = (
    "OPTION_ORDERS_URL",
    "check_option_order_id",
    "build_option_order",
    "list_option_orders",
    "read_option_order",
)
EXPORTS = ["OptionOrder", "OptionOrderLeg", "OptionOrderExecution"]


# The slot's shape


def test_the_mixins_derive_from_the_three_sub_packages_in_order():
    assert _option_orders.SyncMethods.__bases__ == tuple(sub.SyncMethods for sub in SUBPACKAGES)
    assert _option_orders.AsyncMethods.__bases__ == tuple(sub.AsyncMethods for sub in SUBPACKAGES)


def test_the_slot_exports_merge_the_sub_packages_in_order():
    assert _option_orders.__all__ == _history.__all__ + _placement.__all__ + _spreads.__all__
    assert _history.__all__ == EXPORTS


def test_the_client_doc_joins_the_sub_packages_non_empty_sections():
    sections = [sub.CLIENT_DOC for sub in SUBPACKAGES if sub.CLIENT_DOC]

    assert "\n\n".join(sections) == _option_orders.CLIENT_DOC


def test_the_construction_hook_registers_nothing():
    state = new_sync_state(None)
    try:
        assert _option_orders.construct(state) is None
        assert state._slots == {}
    finally:
        cast("httpx2.Client", state.http).close()


@pytest.mark.parametrize("sub", SIBLING_SUBPACKAGES)
def test_placement_and_spreads_exist_with_the_shape_the_slot_composes(sub: ModuleType):
    assert issubclass(sub.SyncMethods, SyncCore)
    assert issubclass(sub.AsyncMethods, AsyncCore)
    assert isinstance(sub.__all__, list)
    assert isinstance(sub.CLIENT_DOC, str)
    assert sub.__doc__


@pytest.mark.parametrize("name", VOCABULARY)
def test_each_vocabulary_name_is_one_object_on_both_import_paths_and_never_exported(name: str):
    assert getattr(_option_orders, name) is getattr(_history, name)
    for namespace in (_option_orders, *SUBPACKAGES, greenrobin_stocks):
        assert name not in namespace.__all__


# HD-1: clashes between this slot's sub-packages, refused by name and owners


class SampleHistory(SyncCore):
    def get_sample(self) -> None: ...


class SamplePlacement(SyncCore):
    def get_sample(self) -> None: ...


class SampleSlot(SampleHistory, SamplePlacement):
    pass


class SampleExport:
    pass


def test_a_member_two_sub_packages_define_fails_naming_it_and_both_owners():
    with pytest.raises(TypeError) as raised:
        check_members(SampleSlot, SyncCore, [SampleHistory, SamplePlacement])

    message = str(raised.value)
    assert "'get_sample'" in message
    assert f"{__name__}.SampleHistory" in message
    assert f"{__name__}.SamplePlacement" in message


def test_a_class_two_sub_packages_export_fails_naming_it_and_both_owners():
    groups = [
        (sub.__name__, {"SampleExport": SampleExport}, ["SampleExport"])
        for sub in (_history, _spreads)
    ]

    with pytest.raises(TypeError, match="'SampleExport' is exported twice") as raised:
        check_exports(groups)

    assert "greenrobin_stocks._option_orders._history" in str(raised.value)
    assert "greenrobin_stocks._option_orders._spreads" in str(raised.value)


def test_the_shipped_slot_passes_its_own_checks():
    check_members(_option_orders.SyncMethods, SyncCore, [s.SyncMethods for s in SUBPACKAGES])
    check_members(_option_orders.AsyncMethods, AsyncCore, [s.AsyncMethods for s in SUBPACKAGES])
    check_exports((sub.__name__, vars(sub), sub.__all__) for sub in SUBPACKAGES)


# Import direction (OO-1, HD-2)


def modules_of(sub: str) -> list[Path]:
    return sorted((SLOT_DIR / sub).rglob("*.py"))


@pytest.mark.parametrize("sub", ["_history", "_placement", "_spreads"])
def test_no_sub_package_imports_the_slot_root(sub: str):
    for path in modules_of(sub):
        assert "greenrobin_stocks._option_orders" not in list(imported(path)), path


def test_history_imports_no_sibling_sub_package():
    siblings = ("_placement", "_spreads")
    for path in modules_of("_history"):
        assert not [
            name
            for name in imported(path)
            if any(name.startswith(f"greenrobin_stocks._option_orders.{s}") for s in siblings)
        ], path
