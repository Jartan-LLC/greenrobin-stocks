"""The stock-order vocabulary other sub-packages call, run on both drivers.

``list_stock_orders`` is imported from ``greenrobin_stocks._stock_orders``, the path other
slots use, and the rest from ``_history``, the path the sibling sub-packages use. Each routine
runs through the harness client's ``_run``, so on the ``AsyncClient`` run the awaiting driver
runs it.
"""

import pytest

from greenrobin_stocks import (
    Client,
    RequestRefusedError,
    StockOrder,
    UnreadableFieldError,
    _accounts,
)
from greenrobin_stocks._accounts._records import tax_lots
from greenrobin_stocks._stock_orders import list_stock_orders
from greenrobin_stocks._stock_orders._history import (
    ORDERS_URL,
    build_stock_order,
    check_order_id,
    read_stock_order,
)
from tests.conftest import HttpMock
from tests.stock_orders.history.fixtures import (
    ACCOUNT_2,
    LIST_REQUESTS,
    ONE_ORDER_URL,
    PAGE_2_URL,
    all_orders,
    first_page,
    one_order,
    placement_answer,
    register_list,
    requests,
)

pytestmark = pytest.mark.unit

REFUSED_VALUES = ["", "/", "a/b", "..\\x", "a?b", "a#b", "a\tb", "a\nb", "a\x00b", "a b"]


def test_the_orders_url():
    assert ORDERS_URL == "https://api.robinhood.com/orders/"


# list_stock_orders


@pytest.mark.parametrize(
    ("arguments", "query"),
    [
        pytest.param({}, {}, id="no-filter"),
        pytest.param({"account_number": ACCOUNT_2}, {"account_numbers": ACCOUNT_2}, id="account"),
        pytest.param(
            {"start_date": "2026-03-04"}, {"updated_at[gte]": "2026-03-04"}, id="start-date"
        ),
        pytest.param(
            {"account_number": ACCOUNT_2, "start_date": "2026-03-04"},
            {"account_numbers": ACCOUNT_2, "updated_at[gte]": "2026-03-04"},
            id="both",
        ),
    ],
)
def test_the_list_reads_every_page_with_the_exact_query(
    client: Client, http: HttpMock, arguments: dict[str, str], query: dict[str, str]
):
    register_list(http, query)

    orders = client._run(list_stock_orders(client._state, **arguments))

    assert all(isinstance(order, StockOrder) for order in orders)
    assert [order.raw for order in orders] == all_orders()
    assert requests(http) == [("GET", ORDERS_URL, query), *LIST_REQUESTS[1:]]


def test_the_list_raises_on_a_failed_page_with_no_list(client: Client, http: HttpMock):
    http.get(ORDERS_URL, query={}, json=first_page())
    http.get(PAGE_2_URL, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client._run(list_stock_orders(client._state))

    assert raised.value.status == 500
    assert requests(http) == LIST_REQUESTS


# read_stock_order


def test_one_order_is_read_with_one_get(client: Client, http: HttpMock):
    http.get(ONE_ORDER_URL, query={}, json=one_order())

    order = client._run(read_stock_order(client._state, one_order()["id"]))

    assert isinstance(order, StockOrder)
    assert order.raw == one_order()
    assert requests(http) == [("GET", ONE_ORDER_URL, {})]


@pytest.mark.parametrize("order_id", REFUSED_VALUES)
def test_a_refused_order_id_sends_nothing(client: Client, http: HttpMock, order_id: str):
    with pytest.raises(ValueError, match=r"^order_id "):
        client._run(read_stock_order(client._state, order_id))

    assert http.calls == []


def test_an_order_id_that_isnt_a_string_sends_nothing(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match=r"^order_id "):
        client._run(read_stock_order(client._state, None))  # pyright: ignore[reportArgumentType]

    assert http.calls == []


# check_order_id


@pytest.mark.parametrize("order_id", [one_order()["id"], "A-1", "...", "a.b"])
def test_an_accepted_order_id_is_returned_as_the_same_object(order_id: str):
    assert check_order_id(order_id) is order_id


def test_the_order_id_check_is_the_tax_lot_reads_own_through_the_accounts_slot():
    assert check_order_id is _accounts.check_order_id
    assert check_order_id is tax_lots.check_order_id


@pytest.mark.parametrize("order_id", [*REFUSED_VALUES, ".", ".."])
def test_an_order_id_that_could_change_the_path_raises_without_the_value(order_id: str):
    with pytest.raises(ValueError, match=r"^order_id ") as raised:
        check_order_id(order_id)

    assert str(raised.value) == (
        "order_id must be a non-empty string without '/', '\\', '?', '#', whitespace or a"
        " non-printable character, and not a dot segment"
    )


@pytest.mark.parametrize("order_id", [None, 123, b"abc"], ids=["None", "int", "bytes"])
def test_an_order_id_that_isnt_a_string_raises_without_its_type(order_id: object):
    with pytest.raises(TypeError) as raised:
        check_order_id(order_id)

    assert str(raised.value) == "order_id must be a string"


# build_stock_order


def test_a_placement_answer_builds_with_its_cancel_url():
    payload = placement_answer()

    order = build_stock_order(payload)

    assert isinstance(order, StockOrder)
    assert order.cancel == f"{ORDERS_URL}{payload['id']}/cancel/"
    assert order.state == "unconfirmed"
    assert order.raw is payload


@pytest.mark.parametrize("payload", [[], "an order"], ids=["list", "str"])
def test_a_payload_that_isnt_an_object_raises_naming_the_model(payload: object):
    with pytest.raises(UnreadableFieldError, match=r"^StockOrder: expected a JSON object$"):
        build_stock_order(payload)
