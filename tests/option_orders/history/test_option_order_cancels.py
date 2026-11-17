"""ST-002's cancels on both clients: one body-less POST per order, sent once, raising on failure.

Every POST goes to the cancel URL built from the order's id; cancel-all cancels the open
orders it read, in order, and stops at the first failure.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    OptionOrder,
    RequestRefusedError,
    RequestTimeoutError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.option_orders.history.fixtures import (
    NON_STRING_IDS,
    OPTION_ORDERS_URL,
    ORDER_CANCEL_URL,
    ORDER_ID,
    REFUSAL,
    REFUSED_IDS,
    bodies,
    cancel_request,
    cancelled_answer,
    open_order,
    open_order_without_id,
    page,
    requests,
)

pytestmark = pytest.mark.unit

BOUNDED_READ = ("GET", OPTION_ORDERS_URL, {"updated_at[gte]": "2022-11-14T10:13:20Z"})
FAILURES = [
    pytest.param({"status": 400, "json": REFUSAL}, RequestRefusedError, id="refused"),
    pytest.param({"status": 500, "json": {"detail": "x"}}, RequestRefusedError, id="500"),
    pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
]


def register_open_orders(http: HttpMock, *orders: dict[str, Any]) -> None:
    http.get(OPTION_ORDERS_URL, query=dict(BOUNDED_READ[2]), json=page(*orders))


# cancel_option_order


@pytest.mark.parametrize("reply", [{"json": {}}, {"body": b""}], ids=["empty-object", "no-body"])
def test_an_empty_answer_returns_none_after_one_body_less_post(
    client: Client, http: HttpMock, reply: dict[str, object]
):
    http.post(ORDER_CANCEL_URL, **reply)

    assert client.cancel_option_order(ORDER_ID) is None
    assert requests(http) == [cancel_request(ORDER_ID)]
    assert bodies(http) == [b""]


def test_an_order_answer_returns_the_order(client: Client, http: HttpMock):
    answer = cancelled_answer()
    http.post(ORDER_CANCEL_URL, json=answer)

    order = client.cancel_option_order(ORDER_ID)

    assert isinstance(order, OptionOrder)
    assert order.raw == answer
    assert order.state == "cancelled"
    assert requests(http) == [cancel_request(ORDER_ID)]


def test_an_answer_that_isnt_an_object_raises(client: Client, http: HttpMock):
    http.post(ORDER_CANCEL_URL, json=[cancelled_answer()])

    with pytest.raises(UnreadableFieldError, match=r"^OptionOrder: "):
        client.cancel_option_order(ORDER_ID)

    assert requests(http) == [cancel_request(ORDER_ID)]


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_a_failed_cancel_raises_after_exactly_one_post(
    client: Client, http: HttpMock, reply: dict[str, object], error: type[Exception]
):
    http.post(ORDER_CANCEL_URL, **reply)

    with pytest.raises(error) as raised:
        client.cancel_option_order(ORDER_ID)

    if isinstance(raised.value, RequestRefusedError):
        assert raised.value.status == reply["status"]
        assert raised.value.body == reply["json"]
    assert requests(http) == [cancel_request(ORDER_ID)]


@pytest.mark.parametrize("order_id", REFUSED_IDS)
def test_a_refused_order_id_raises_and_sends_nothing(client: Client, http: HttpMock, order_id: str):
    with pytest.raises(ValueError, match=r"^order_id "):
        client.cancel_option_order(order_id)

    assert http.calls == []


@pytest.mark.parametrize("order_id", NON_STRING_IDS, ids=["None", "int"])
def test_an_order_id_that_isnt_a_string_sends_nothing(
    client: Client, http: HttpMock, order_id: object
):
    with pytest.raises(TypeError, match=r"^order_id must be a string$"):
        client.cancel_option_order(order_id)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


# cancel_all_option_orders


def test_cancel_all_reads_once_then_cancels_each_open_order_by_id_in_order(
    client: Client, http: HttpMock
):
    first, second = open_order(0), open_order(2)
    register_open_orders(http, first, second)
    for order in (first, second):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    orders = client.cancel_all_option_orders()

    assert [order.raw for order in orders] == [first, second]
    assert requests(http) == [
        BOUNDED_READ,
        cancel_request(first["id"]),
        cancel_request(second["id"]),
    ]
    assert bodies(http)[1:] == [b"", b""]


def test_cancel_all_posts_to_the_ids_url_never_to_the_answers_cancel_url(
    client: Client, http: HttpMock
):
    order = open_order(0)
    order["cancel_url"] = f"{OPTION_ORDERS_URL}{ORDER_ID}/cancel/"
    register_open_orders(http, order)
    http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    client.cancel_all_option_orders()

    assert requests(http) == [BOUNDED_READ, cancel_request(order["id"])]


def test_cancel_all_with_no_open_order_returns_nothing_and_posts_nothing(
    client: Client, http: HttpMock
):
    register_open_orders(http)

    assert client.cancel_all_option_orders() == []
    assert requests(http) == [BOUNDED_READ]


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_cancel_all_stops_at_the_first_failed_cancel(
    client: Client, http: HttpMock, reply: dict[str, object], error: type[Exception]
):
    orders = [open_order(0), open_order(2), open_order(4)]
    register_open_orders(http, *orders)
    http.post(f"{OPTION_ORDERS_URL}{orders[0]['id']}/cancel/", json={})
    http.post(f"{OPTION_ORDERS_URL}{orders[1]['id']}/cancel/", **reply)
    http.post(f"{OPTION_ORDERS_URL}{orders[2]['id']}/cancel/", json={})

    with pytest.raises(error) as raised:
        client.cancel_all_option_orders()

    if isinstance(raised.value, RequestRefusedError):
        assert raised.value.status == reply["status"]
        assert raised.value.body == reply["json"]
    assert requests(http) == [
        BOUNDED_READ,
        cancel_request(orders[0]["id"]),
        cancel_request(orders[1]["id"]),
    ]


def test_cancel_all_raises_with_no_post_when_the_read_fails(client: Client, http: HttpMock):
    http.get(OPTION_ORDERS_URL, query=dict(BOUNDED_READ[2]), status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        client.cancel_all_option_orders()

    assert raised.value.status == 500
    assert requests(http) == [BOUNDED_READ]


def test_cancel_all_raises_before_any_post_when_an_open_order_has_no_id(
    client: Client, http: HttpMock
):
    first = open_order(0)
    register_open_orders(http, first, open_order_without_id(2), open_order(4))
    http.post(f"{OPTION_ORDERS_URL}{first['id']}/cancel/", json={})

    with pytest.raises(IncompleteResponseError) as raised:
        client.cancel_all_option_orders()

    assert raised.value.field == "id"
    assert requests(http) == [BOUNDED_READ]
