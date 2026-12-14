"""Stock cancel-all's sort of the open orders is a named type with keyed membership (A-92)."""

import typing
from typing import Any

import pytest

from greenrobin_stocks import CancelAllError, Client
from greenrobin_stocks._accounts import AccountsAsked
from greenrobin_stocks._orders.cancel_all import OpenOrders
from greenrobin_stocks._stock_orders._cancels import routines
from tests.conftest import HttpMock
from tests.stock_orders.cancels.support import (
    ACCOUNT,
    FULL_QUERY,
    ORDERS_URL,
    cancel_answer,
    cancel_url,
    open_orders,
    page,
    with_value,
)
from tests.stock_orders.history.fixtures import answer_listing

pytestmark = pytest.mark.unit


def _listing_with_an_unreadable_record_twice() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    (first,) = open_orders(1)
    unreadable = with_value(open_orders(2)[1], "quantity", ["synthetic"])
    return first, [first, unreadable, dict(unreadable)]


def test_two_equal_unreadable_records_are_kept_once() -> None:
    first, listing = _listing_with_an_unreadable_record_twice()
    accounts = AccountsAsked(asked=(ACCOUNT,), listed=(ACCOUNT,))

    sorted_orders = routines._sort_open_orders([((ACCOUNT,), item) for item in listing], accounts)

    assert type(sorted_orders) is OpenOrders
    assert list(sorted_orders.by_id) == [first["id"]]
    assert sorted_orders.unnamed == 1
    assert sorted_orders.unnamed_records == (listing[1],)


def test_the_sort_is_declared_to_return_open_orders() -> None:
    returned = typing.get_type_hints(routines._sort_open_orders)["return"]

    assert typing.get_origin(returned) is OpenOrders


def test_a_cancel_all_over_an_unreadable_record_listed_twice_counts_it_once(
    client: Client, http: HttpMock
):
    first, listing = _listing_with_an_unreadable_record_twice()
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(*listing))
    http.post(cancel_url(first["id"]), json=cancel_answer())

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    assert raised.value.cancelled_ids == (first["id"],)
    assert raised.value.uncancelled == 1
