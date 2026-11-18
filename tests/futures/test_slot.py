"""The futures slot's composition (LI-003): ``_reads`` then ``_orders``, and ``_orders``' shape.

The assertions read the composition's order and ``_orders``' names, never the full member
or export list either sub-package holds, which the orders scope extends.
"""

from unittest import mock

import pytest

from greenrobin_stocks import _futures
from greenrobin_stocks._core import AsyncCore, ClientState, SyncCore
from greenrobin_stocks._futures import _orders, _reads
from greenrobin_stocks._futures._reads import errors, event_contract_models, futures_models

pytestmark = pytest.mark.unit

PAIRS = [
    pytest.param(_futures.SyncMethods, _reads.SyncMethods, _orders.SyncMethods, id="sync"),
    pytest.param(_futures.AsyncMethods, _reads.AsyncMethods, _orders.AsyncMethods, id="async"),
]


@pytest.mark.parametrize(("slot", "reads", "orders"), PAIRS)
def test_the_slot_mixins_derive_from_reads_then_orders(slot: type, reads: type, orders: type):
    assert slot.__bases__ == (reads, orders)
    assert slot.__mro__.index(reads) < slot.__mro__.index(orders)


def test_the_slot_exports_merge_reads_then_orders():
    assert _futures.__all__ == [*_reads.__all__, *_orders.__all__]
    for name in _futures.__all__:
        assert getattr(_futures, name) is getattr(
            _reads if name in _reads.__all__ else _orders, name
        )


def test_the_reads_merge_the_shared_vocabulary_then_each_products_models():
    assert _reads.__all__ == [
        *errors.__all__,
        *futures_models.__all__,
        *event_contract_models.__all__,
    ]


def test_the_orders_sub_package_has_the_slot_shape():
    assert issubclass(_orders.SyncMethods, SyncCore)
    assert issubclass(_orders.AsyncMethods, AsyncCore)
    assert isinstance(_orders.__all__, list)
    assert isinstance(_orders.CLIENT_DOC, str)


def test_the_slot_sets_up_no_client_state():
    state = mock.create_autospec(ClientState, instance=True)

    _futures.construct(state)

    assert state.mock_calls == []
