"""The one-order read on both clients: one checked GET, its answer as a ``StockOrder``."""

import datetime
from decimal import Decimal

import pytest

from greenrobin_stocks import (
    Client,
    Money,
    RequestRefusedError,
    StockOrder,
    StockOrderExecution,
)
from tests.conftest import HttpMock
from tests.stock_orders.history.fixtures import ONE_ORDER_URL, one_order, requests

pytestmark = pytest.mark.unit

REFUSED_VALUES = [
    pytest.param("", id="empty"),
    pytest.param("a/b", id="slash"),
    pytest.param("..\\x", id="backslash"),
    pytest.param("a?b", id="question-mark"),
    pytest.param("a#b", id="hash"),
    pytest.param("a\tb", id="tab"),
    pytest.param("a\nb", id="newline"),
    pytest.param("a\x00b", id="nul"),
    pytest.param("a b", id="space"),
    pytest.param(".", id="dot"),
    pytest.param("..", id="dot-dot"),
    pytest.param("a.b", id="inner-dot"),
    pytest.param("%2e%2e", id="percent-encoded"),
    pytest.param("a\u00e9", id="non-ascii-letter"),
]
REFUSED_TYPES = [pytest.param(None, id="None"), pytest.param(123, id="int")]


def test_one_order_is_read_with_one_get_of_its_url(client: Client, http: HttpMock):
    payload = one_order()
    http.get(ONE_ORDER_URL, query={}, json=one_order())

    order = client.get_stock_order_info(payload["id"])

    assert isinstance(order, StockOrder)
    assert order.raw == payload
    assert order.id == payload["id"]
    assert order.state == payload["state"]
    assert order.quantity == Decimal(payload["quantity"])
    assert isinstance(order.created_at, datetime.datetime)
    assert order.executions is not None
    assert all(isinstance(e, StockOrderExecution) for e in order.executions)
    assert [e.price for e in order.executions] == [
        Decimal(e["price"]) for e in payload["executions"]
    ]
    assert isinstance(order.executed_notional, Money)
    assert requests(http) == [("GET", ONE_ORDER_URL, {})]


def test_a_404_raises_with_its_status_and_body(client: Client, http: HttpMock):
    http.get(ONE_ORDER_URL, status=404, json={"detail": "Not found."})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_stock_order_info(one_order()["id"])

    assert raised.value.status == 404
    assert raised.value.body == {"detail": "Not found."}
    assert len(http.calls) == 1


@pytest.mark.parametrize("order_id", REFUSED_VALUES)
def test_an_order_id_that_would_change_the_path_is_refused_before_sending(
    client: Client, http: HttpMock, order_id: str
):
    with pytest.raises(ValueError, match=r"^order_id ") as raised:
        client.get_stock_order_info(order_id)

    assert http.calls == []
    assert str(raised.value) == (
        f"order_id must be one or more ASCII letters, digits or '-', not {order_id!r}"
    )


@pytest.mark.parametrize("order_id", REFUSED_TYPES)
def test_an_order_id_that_isnt_a_string_is_refused_before_sending(
    client: Client, http: HttpMock, order_id: object
):
    with pytest.raises(
        TypeError, match=rf"^order_id must be a str, not {type(order_id).__name__}$"
    ):
        client.get_stock_order_info(order_id)  # pyright: ignore[reportArgumentType] -- refused input

    assert http.calls == []
