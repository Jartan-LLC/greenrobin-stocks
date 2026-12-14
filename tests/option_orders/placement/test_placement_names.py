"""The single-leg order methods on both clients, and the placement names the package keeps.

Each check goes through ``greenrobin_stocks`` and the clients, so a private module of the
placement code can move or be renamed without failing one.
"""

import inspect

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from tests.option_orders.placement.support import METHODS

pytestmark = pytest.mark.unit

# The placement stage names, private to the option orders.
STAGE_NAMES = (
    "POSITION_EFFECTS",
    "DIRECTIONS",
    "SIDES",
    "OPTION_TYPES",
    "TIMES_IN_FORCE",
    "Side",
    "OrderKind",
    "check_whole_quantity",
    "check_price",
    "check_choice",
    "check_contract_target",
    "ContractTarget",
    "IdTarget",
    "SingleLegSpec",
    "RawContract",
    "SingleLegArgs",
    "single_leg_order",
    "OrderLeg",
    "build_order_body",
    "find_option",
    "send_option_order",
    "place_single_leg",
)


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_one_documented_signature_on_both_clients(name: str):
    sync_method = getattr(Client, name)
    async_method = getattr(AsyncClient, name)

    assert inspect.signature(sync_method) == inspect.signature(async_method)
    assert not inspect.iscoroutinefunction(sync_method)
    assert inspect.iscoroutinefunction(async_method)
    assert inspect.getdoc(sync_method)


@pytest.mark.parametrize("name", STAGE_NAMES)
def test_no_stage_name_reaches_the_package(name: str):
    assert name not in greenrobin_stocks.__all__
    assert not hasattr(greenrobin_stocks, name)
