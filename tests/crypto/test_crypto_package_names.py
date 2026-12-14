"""The package-private names the crypto slot binds at its root for the export to read."""

import pytest

import greenrobin_stocks
from greenrobin_stocks import _crypto
from greenrobin_stocks._crypto import orders, placement, reads

ROOT_NAMES = {
    "ORDERS_URL": orders.ORDERS_URL,
    "CURRENCY_PAIRS_URL": reads.CURRENCY_PAIRS_URL,
    "read_account_entries": reads.read_account_entries,
}


@pytest.mark.parametrize(("name", "home"), list(ROOT_NAMES.items()))
def test_the_slot_root_binds_the_object_from_its_home_module(name: str, home: object):
    assert getattr(_crypto, name, None) is home


@pytest.mark.parametrize("name", list(ROOT_NAMES))
def test_a_root_name_is_neither_exported_by_the_slot_nor_bound_on_the_package(name: str):
    assert name not in _crypto.__all__
    assert name not in greenrobin_stocks.__all__
    assert not hasattr(greenrobin_stocks, name)


def test_placement_still_binds_the_orders_url_it_takes_from_the_order_home():
    assert placement.ORDERS_URL is orders.ORDERS_URL
