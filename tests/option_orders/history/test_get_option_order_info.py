"""The one-order read on both clients: one GET of ``options/orders/<id>/``, or raising."""

import datetime
from decimal import Decimal

import pytest

from greenrobin_stocks import Client, OptionOrder, RequestRefusedError
from tests.conftest import HttpMock
from tests.option_orders.history.fixtures import (
    NON_STRING_IDS,
    ONE_ORDER_URL,
    REFUSED_IDS,
    one_order,
    requests,
)

pytestmark = pytest.mark.unit


def test_one_order_is_read_as_a_model_with_one_get(client: Client, http: HttpMock):
    payload = one_order()
    http.get(ONE_ORDER_URL, query={}, json=one_order())

    order = client.get_option_order_info(payload["id"])

    assert isinstance(order, OptionOrder)
    assert order.raw == payload
    assert order.id == payload["id"]
    assert order.state == payload["state"]
    assert order.price == Decimal(payload["price"])
    assert isinstance(order.created_at, datetime.datetime)
    assert order.legs is not None
    assert order.legs[0].strike_price == Decimal(payload["legs"][0]["strike_price"])
    assert type(order.legs[0].expiration_date) is datetime.date
    assert type(order.legs[0].ratio_quantity) is int
    assert requests(http) == [("GET", ONE_ORDER_URL, {})]


def test_an_unknown_order_raises_with_the_status_and_body(client: Client, http: HttpMock):
    http.get(ONE_ORDER_URL, query={}, status=404, json={"detail": "Not found."})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_option_order_info(one_order()["id"])

    assert raised.value.status == 404
    assert raised.value.body == {"detail": "Not found."}
    assert requests(http) == [("GET", ONE_ORDER_URL, {})]


@pytest.mark.parametrize("order_id", REFUSED_IDS)
def test_an_order_id_that_would_change_the_url_raises_and_sends_nothing(
    client: Client, http: HttpMock, order_id: str
):
    with pytest.raises(ValueError, match=r"^order_id ") as raised:
        client.get_option_order_info(order_id)

    assert str(raised.value) == (
        f"order_id must be one or more ASCII letters, digits or '-', not {order_id!r}"
    )
    assert http.calls == []


@pytest.mark.parametrize("order_id", NON_STRING_IDS, ids=["None", "int"])
def test_an_order_id_that_isnt_a_string_raises_and_sends_nothing(
    client: Client, http: HttpMock, order_id: object
):
    with pytest.raises(
        TypeError, match=rf"^order_id must be a str, not {type(order_id).__name__}$"
    ):
        client.get_option_order_info(order_id)  # pyright: ignore[reportArgumentType]

    assert http.calls == []
