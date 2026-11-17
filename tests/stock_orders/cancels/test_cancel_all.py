"""Cancel-all: one bounded read, then one cancel per open order."""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    RequestRefusedError,
    RequestTimeoutError,
    StockOrder,
)
from tests.conftest import HttpMock
from tests.stock_orders.cancels.support import (
    ACCOUNT,
    BOUND,
    BOUNDED_QUERY,
    ORDERS_URL,
    REFUSAL_BODY,
    bounded_read,
    cancel,
    cancel_answer,
    cancel_url,
    open_order_without_id,
    open_orders,
    orders,
    page,
    requests,
)

pytestmark = pytest.mark.unit


def test_each_open_order_is_cancelled_once_in_read_order_and_returned_as_read(
    client: Client, http: HttpMock
):
    first, second = open_orders(2)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page(first, *orders(3)[2:], second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert type(cancelled) is list
    assert all(isinstance(order, StockOrder) for order in cancelled)
    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [bounded_read(), cancel(first["id"]), cancel(second["id"])]


def test_no_open_order_sends_no_cancel(client: Client, http: HttpMock):
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page(*orders(3)))

    assert client.cancel_all_stock_orders() == []

    assert requests(http) == [bounded_read()]


FAILURES: list[Any] = [
    pytest.param({"status": 400, "json": REFUSAL_BODY}, RequestRefusedError, id="400"),
    pytest.param({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError, id="500"),
    pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
]


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_the_first_failed_cancel_raises_and_no_later_cancel_is_sent(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    first, second, third = open_orders(3)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page(first, second, third))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), **reply)
    http.post(cancel_url(third["id"]), json=cancel_answer())

    with pytest.raises(error) as raised:
        client.cancel_all_stock_orders()

    if isinstance(raised.value, RequestRefusedError):
        assert raised.value.status == reply["status"]
        assert raised.value.body == reply["json"]
    assert requests(http) == [bounded_read(), cancel(first["id"]), cancel(second["id"])]


def test_a_failed_read_raises_and_sends_no_cancel(client: Client, http: HttpMock):
    http.get(ORDERS_URL, query=BOUNDED_QUERY, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client.cancel_all_stock_orders()

    assert raised.value.status == 500
    assert requests(http) == [bounded_read()]


def test_an_open_order_without_id_refuses_the_whole_run_before_any_cancel(
    client: Client, http: HttpMock
):
    (with_id,) = open_orders(1)
    without_id = open_order_without_id()
    query = {"updated_at[gte]": BOUND, "account_numbers": ACCOUNT}
    http.get(ORDERS_URL, query=query, json=page(with_id, without_id))
    http.post(cancel_url(with_id["id"]), json=cancel_answer())

    with pytest.raises(IncompleteResponseError) as raised:
        client.cancel_all_stock_orders(account_number=ACCOUNT)

    assert raised.value.field == "id"
    assert raised.value.subject == ORDERS_URL
    assert requests(http) == [bounded_read(query)]
    message = str(raised.value)
    assert with_id["id"] not in message
    assert ACCOUNT not in message
    assert with_id["account"] not in message
