"""The stock-order vocabulary other sub-packages call, run on both drivers.

Each name is imported from ``_history``, the path the sibling sub-packages use. Each routine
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
from greenrobin_stocks._stock_orders._history import (
    ORDERS_URL,
    build_stock_order,
    check_order_id,
    list_order_items,
    list_stock_orders,
    read_stock_order,
)
from tests.conftest import HttpMock
from tests.stock_orders.history.fixtures import (
    DEFAULT_QUERY,
    LIST_REQUESTS,
    ONE_ORDER_URL,
    PAGE_2_URL,
    RECORDED_ACCOUNT,
    THIRTEEN,
    all_orders,
    answer_listing,
    first_page,
    one_order,
    page,
    placement_answer,
    register_list,
    requests,
)

pytestmark = pytest.mark.unit

REFUSED_VALUES = [
    "",
    "/",
    "a/b",
    "..\\x",
    "a?b",
    "a#b",
    "a\tb",
    "a\nb",
    "a\x00b",
    "a b",
    "a.b",
    "%2e%2e",
    "a\u00e9",
]


def test_the_orders_url():
    assert ORDERS_URL == "https://api.robinhood.com/orders/"


# list_order_items and list_stock_orders


@pytest.mark.parametrize(
    ("start_date", "query"),
    [
        pytest.param(None, DEFAULT_QUERY, id="accounts-only"),
        pytest.param(
            "2026-03-04", {**DEFAULT_QUERY, "updated_at[gte]": "2026-03-04"}, id="start-date"
        ),
    ],
)
def test_the_seam_reads_every_page_with_the_exact_query_and_builds_nothing(
    client: Client, http: HttpMock, start_date: str | None, query: dict[str, str]
):
    register_list(http, query)

    items = client._run(list_order_items(client._state, (RECORDED_ACCOUNT,), start_date=start_date))

    assert items == [((RECORDED_ACCOUNT,), order) for order in all_orders()]
    assert requests(http) == [("GET", ORDERS_URL, query), LIST_REQUESTS[2]]


def test_the_seam_with_no_accounts_sends_one_read_with_no_account_filter(
    client: Client, http: HttpMock
):
    register_list(http, {})

    items = client._run(list_order_items(client._state, None))

    assert items == [((), order) for order in all_orders()]
    assert requests(http) == [("GET", ORDERS_URL, {}), LIST_REQUESTS[2]]


def test_thirteen_accounts_go_in_two_requests_of_twelve_and_one_kept_in_request_order(
    client: Client, http: HttpMock
):
    first, second, third = first_page()["results"][:3]
    twelve = {"account_numbers": ",".join(THIRTEEN[:12])}
    last = {"account_numbers": THIRTEEN[12]}
    http.get(ORDERS_URL, query=twelve, json=page(first, second))
    http.get(ORDERS_URL, query=last, json=page(third))

    items = client._run(list_order_items(client._state, THIRTEEN))

    assert items == [(THIRTEEN[:12], first), (THIRTEEN[:12], second), (THIRTEEN[12:], third)]
    assert requests(http) == [("GET", ORDERS_URL, twelve), ("GET", ORDERS_URL, last)]


def test_the_list_reads_the_listing_then_every_page_as_models(client: Client, http: HttpMock):
    answer_listing(http)
    register_list(http)

    orders = client._run(list_stock_orders(client._state, None))

    assert all(isinstance(order, StockOrder) for order in orders)
    assert [order.raw for order in orders] == all_orders()
    assert requests(http) == LIST_REQUESTS


def test_the_list_raises_on_a_failed_page_with_no_list(client: Client, http: HttpMock):
    answer_listing(http)
    http.get(ORDERS_URL, query=DEFAULT_QUERY, json=first_page())
    http.get(PAGE_2_URL, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client._run(list_stock_orders(client._state, None))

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
        client._run(read_stock_order(client._state, None))  # pyright: ignore[reportArgumentType] -- refused input

    assert http.calls == []


# check_order_id


@pytest.mark.parametrize("order_id", [one_order()["id"], "A-1", "-"])
def test_an_accepted_order_id_is_returned_as_the_same_object(order_id: str):
    assert check_order_id(order_id) is order_id


def test_the_order_id_check_is_the_tax_lot_reads_own_through_the_accounts_slot():
    assert check_order_id is _accounts.check_order_id
    assert check_order_id is tax_lots.check_order_id


@pytest.mark.parametrize("order_id", [*REFUSED_VALUES, ".", ".."])
def test_an_order_id_that_could_change_the_path_raises_without_the_value(order_id: str):
    with pytest.raises(ValueError, match=r"^order_id ") as raised:
        check_order_id(order_id)

    assert str(raised.value) == "order_id must be one or more ASCII letters, digits or '-'"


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
