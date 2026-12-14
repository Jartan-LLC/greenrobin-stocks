"""The spread order methods on both clients, and the spread names the package keeps.

Each check goes through ``greenrobin_stocks`` and the clients, so a private module of the
spread code can move or be renamed without failing one.
"""

import inspect

import pytest

import greenrobin_stocks
from greenrobin_stocks import AsyncClient, Client
from tests.option_orders.spreads.support import METHOD_NAMES

pytestmark = pytest.mark.unit

# Every public name the spread code defines or binds at its root, private to the option orders.
NAMES = (
    "SyncMethods",
    "AsyncMethods",
    "CLIENT_DOC",
    "LEG_KEYS",
    "RENAMED_LEG_KEYS",
    "CONTRACT_KEYS",
    "LegTarget",
    "UncheckedLegTarget",
    "SpreadLeg",
    "SpreadSpec",
    "spread_order",
    "read_legs",
    "check_leg",
    "check_distinct_targets",
    "option_key",
    "repeated_option",
    "resolve_spread_legs",
    "check_distinct_options",
    "check_leg_underlyings",
    "place_spread",
)


@pytest.mark.parametrize("name", METHOD_NAMES)
def test_each_method_has_one_documented_signature_on_both_clients(name: str):
    sync_method = getattr(Client, name)
    async_method = getattr(AsyncClient, name)

    assert inspect.signature(sync_method) == inspect.signature(async_method)
    assert not inspect.iscoroutinefunction(sync_method)
    assert inspect.iscoroutinefunction(async_method)
    assert inspect.getdoc(sync_method)


@pytest.mark.parametrize("name", NAMES)
def test_no_spread_name_reaches_the_package(name: str):
    assert name not in greenrobin_stocks.__all__
    assert not hasattr(greenrobin_stocks, name)
