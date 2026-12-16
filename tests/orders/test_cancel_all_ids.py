"""The shared cancel-all sort judges every open order's id, so no area's cancel-all sends one.

An id that can't name one order in a URL path, such as ``abc;1``, leaves its open order
unnamed: counted in ``uncancelled``, its record kept, and no POST names it. Stock and option
orders refuse such an id in their model, so their record is unreadable before the sort sees
it; app crypto and Crypto Trading API orders read it, and the sort refuses it.
"""

from dataclasses import dataclass
from typing import Any

import pytest

from greenrobin_stocks import CancelAllError, Client
from greenrobin_stocks._models.base import UnreadableFieldError
from greenrobin_stocks._orders.cancel_all import sort_open_orders
from greenrobin_stocks._request import JSONValue
from tests.conftest import HttpMock
from tests.crypto import support as crypto
from tests.crypto_trading_api import orders_support as api
from tests.option_orders.history import fixtures as option
from tests.stock_orders.cancels import support as stock
from tests.stock_orders.history.fixtures import answer_listing

pytestmark = pytest.mark.unit

UNUSABLE = "abc;1"


def posts(http: HttpMock) -> list[str]:
    """The URL of each POST sent, in order."""
    return [str(call.request.url) for call in http.calls if call.request.method == "POST"]


def assert_counted_and_never_sent(error: CancelAllError, cancelled: str, http: HttpMock) -> None:
    """``error`` counts one open order, the valid one was cancelled, and no POST names the other."""
    assert (error.cancelled_ids, error.failed_ids, error.uncancelled) == ((cancelled,), (), 1)
    sent = posts(http)
    assert len(sent) == 1
    assert cancelled in sent[0]
    assert not any(UNUSABLE in url for url in sent)


# The sort


@dataclass(frozen=True)
class _Order:
    id: str | None


def _keeping_any_id(item: JSONValue) -> _Order:
    """A builder that reads any text id, as a loose model would."""
    if not isinstance(item, dict):
        raise UnreadableFieldError(model="_Order", path=None, expected="a readable order")
    order_id = item.get("id")
    return _Order(order_id if isinstance(order_id, str) else None)


def test_the_sort_leaves_an_id_is_order_id_refuses_unnamed_and_keeps_its_record():
    named: JSONValue = {"id": "a1"}
    unusable: JSONValue = {"id": UNUSABLE}

    open_orders = sort_open_orders(
        [((), named), ((), unusable)], build=_keeping_any_id, order_id=lambda order: order.id
    )

    assert list(open_orders.by_id) == ["a1"]
    assert open_orders.unnamed == 1
    assert open_orders.unnamed_records == (unusable,)


# The four cancel-alls


def test_stock_cancel_all_counts_an_unusable_id_and_sends_no_cancel_for_it(
    client: Client, http: HttpMock
):
    first, other = stock.open_orders(2)
    other["id"] = UNUSABLE
    answer_listing(http)
    http.get(stock.ORDERS_URL, query=stock.FULL_QUERY, json=stock.page(other, first))
    http.post(stock.cancel_url(first["id"]), json=stock.cancel_answer())

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    assert_counted_and_never_sent(raised.value, first["id"], http)


def test_option_cancel_all_counts_an_unusable_id_and_sends_no_cancel_for_it(
    client: Client, http: HttpMock
):
    first, other = option.open_order(0), option.open_order(2)
    other["id"] = UNUSABLE
    option.register_listing(http)
    http.get(option.OPTION_ORDERS_URL, query=option.account_query(), json=option.page(other, first))
    http.post(f"{option.OPTION_ORDERS_URL}{first['id']}/cancel/", json={})

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_option_orders()

    assert_counted_and_never_sent(raised.value, first["id"], http)


def test_crypto_cancel_all_counts_an_unusable_id_and_sends_no_cancel_for_it(
    client: Client, http: HttpMock
):
    other = crypto.open_order(crypto.ORDER_ID_B, id=UNUSABLE)
    crypto.register_crypto_account(http)
    http.get(
        crypto.ORDERS_URL, query={}, json=crypto.page(other, crypto.open_order(crypto.ORDER_ID_A))
    )
    http.post(crypto.order_cancel_url(crypto.ORDER_ID_A), json={})

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_crypto_orders()

    assert_counted_and_never_sent(raised.value, crypto.ORDER_ID_A, http)


def test_crypto_api_cancel_all_counts_an_unusable_id_and_sends_no_cancel_for_it(
    client: Client, http: HttpMock
):
    orders: list[Any] = [api.order(id=UNUSABLE), api.order(id="A")]
    api.serve_account(http)
    http.get(api.ORDERS_URL, query=api.ON_ACCOUNT, json=api.page(orders))
    http.post(f"{api.ORDERS_URL}A/cancel/", body="")

    with pytest.raises(CancelAllError) as raised:
        api.keyed(client).cancel_all_crypto_api_orders()

    assert_counted_and_never_sent(raised.value, "A", http)
