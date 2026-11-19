"""The orders' live cases and never-call entries (ST-001 AC-001-9; SD-9), in-process.

The assertions name this scope's methods and entries only, or check a subset (R-37
item 3): the live case module and the registry hold other scopes' declarations too.
"""

import pytest

from greenrobin_stocks import Client
from tests.integration import registry
from tests.integration.cases import crypto_trading_api as module
from tests.integration.registry import Kind, NeverCall

pytestmark = pytest.mark.unit

PLACEMENTS = (
    "order_crypto_api_market",
    "order_crypto_api_limit",
    "order_crypto_api_stop_loss",
    "order_crypto_api_stop_limit",
)
ORDER_ENTRIES = {NeverCall(method, Kind.ORDER) for method in PLACEMENTS}


def test_each_placement_is_a_never_called_entry_of_the_order_kind():
    assert set(module.NEVER_CALL) >= ORDER_ENTRIES


def test_no_case_calls_a_placement():
    assert {case.method for case in module.CASES}.isdisjoint(PLACEMENTS)


def test_each_placement_is_a_client_method_the_registry_covers():
    collected = registry.collect()

    assert set(PLACEMENTS) <= {name for name in dir(Client) if not name.startswith("_")}
    assert set(collected.never_call) >= ORDER_ENTRIES
    assert set(PLACEMENTS).isdisjoint(registry.uncovered(Client, collected))
