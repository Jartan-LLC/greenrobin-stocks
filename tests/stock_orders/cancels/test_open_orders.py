"""The open orders: the bounded read, keeping the orders still cancellable."""

import pytest

from greenrobin_stocks import Client, RequestRefusedError, StockOrder, UnreadableFieldError
from tests.conftest import HttpMock
from tests.stock_orders.cancels.support import (
    ACCOUNT,
    BOUNDED_QUERY,
    FULL_QUERY,
    LISTING_READ,
    ORDERS_URL,
    PAGE_2_URL,
    UNREADABLE_CLOSED_FIELDS,
    UNREADABLE_FIELDS,
    bounded_read,
    first_page,
    made_open,
    orders,
    page,
    page_2_read,
    requests,
    second_page,
    with_value,
)
from tests.stock_orders.history.fixtures import answer_listing

pytestmark = pytest.mark.unit

# Each method taking account_number, and the bound its read sends: cancel-all sends none.
ACCOUNT_METHODS = [
    pytest.param("get_all_open_stock_orders", BOUNDED_QUERY, id="get_all_open_stock_orders"),
    pytest.param("cancel_all_stock_orders", FULL_QUERY, id="cancel_all_stock_orders"),
]


def test_only_the_orders_with_a_cancel_url_are_kept_in_read_order(client: Client, http: HttpMock):
    first, closed, third = orders(3)
    answer_listing(http)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page(made_open(first), closed, made_open(third)))

    found = client.get_all_open_stock_orders()

    assert type(found) is list
    assert all(isinstance(order, StockOrder) for order in found)
    assert [order.id for order in found] == [first["id"], third["id"]]
    assert [order.cancel for order in found] == [first["cancel"], third["cancel"]]
    assert [order.raw for order in found] == [first, third]
    assert requests(http) == [LISTING_READ, bounded_read()]


def test_no_open_order_reads_as_an_empty_list(client: Client, http: HttpMock):
    answer_listing(http)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page(*orders(3)))

    assert client.get_all_open_stock_orders() == []


def test_the_recorded_pages_have_no_open_order(client: Client, http: HttpMock):
    answer_listing(http)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=first_page())
    http.get(PAGE_2_URL, json=second_page())

    assert client.get_all_open_stock_orders() == []

    assert requests(http) == [LISTING_READ, bounded_read(), page_2_read()]


def test_open_orders_on_both_pages_are_kept_across_the_page_boundary(
    client: Client, http: HttpMock
):
    one, two = first_page(), second_page()
    made_open(one["results"][3])
    made_open(two["results"][1])
    answer_listing(http)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=one)
    http.get(PAGE_2_URL, json=two)

    found = client.get_all_open_stock_orders()

    assert [order.id for order in found] == [one["results"][3]["id"], two["results"][1]["id"]]
    assert requests(http) == [LISTING_READ, bounded_read(), page_2_read()]


@pytest.mark.parametrize(("field", "value"), UNREADABLE_CLOSED_FIELDS)
def test_a_closed_order_the_model_cant_read_is_left_out_and_the_open_ones_returned(
    client: Client, http: HttpMock, field: str, value: object
):
    first, closed, third = orders(3)
    with_value(closed, field, value)
    answer_listing(http)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page(made_open(first), closed, made_open(third)))

    found = client.get_all_open_stock_orders()

    assert [order.raw for order in found] == [first, third]
    assert requests(http) == [LISTING_READ, bounded_read()]


def test_an_order_whose_cancel_is_empty_counts_as_closed_and_isnt_read(
    client: Client, http: HttpMock
):
    first, closed = orders(2)
    with_value(with_value(closed, "cancel", ""), "quantity", ["synthetic"])
    answer_listing(http)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page(made_open(first), closed))

    found = client.get_all_open_stock_orders()

    assert [order.raw for order in found] == [first]


@pytest.mark.parametrize(
    "item",
    [
        pytest.param("synthetic", id="not-an-object"),
        pytest.param(with_value(orders(1)[0], "cancel", 5), id="cancel-not-a-string"),
    ],
)
def test_an_item_not_known_to_be_closed_is_read_and_refused(
    client: Client, http: HttpMock, item: object
):
    (first,) = orders(1)
    answer_listing(http)
    http.get(
        ORDERS_URL, query=BOUNDED_QUERY, json={"next": None, "results": [made_open(first), item]}
    )

    with pytest.raises(UnreadableFieldError):
        client.get_all_open_stock_orders()


@pytest.mark.parametrize(("field", "value"), UNREADABLE_FIELDS)
def test_an_open_order_the_model_cant_read_raises(
    client: Client, http: HttpMock, field: str, value: object
):
    first, second = orders(2)
    with_value(made_open(second), field, value)
    answer_listing(http)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page(made_open(first), second))

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_all_open_stock_orders()

    assert str(raised.value).startswith(f"StockOrder.{field}:")


@pytest.mark.parametrize("status", [500, 404])
def test_a_failed_second_page_raises_with_its_status_and_body_and_no_list(
    client: Client, http: HttpMock, status: int
):
    one = first_page()
    made_open(one["results"][0])
    answer_listing(http)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=one)
    http.get(PAGE_2_URL, status=status, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_all_open_stock_orders()

    assert raised.value.status == status
    assert raised.value.body == {"detail": "synthetic"}
    assert requests(http) == [LISTING_READ, bounded_read(), page_2_read()]


# The default account, or the one given


@pytest.mark.parametrize(("name", "bound"), ACCOUNT_METHODS)
def test_no_account_number_sends_the_default_accounts_number(
    client: Client, http: HttpMock, name: str, bound: dict[str, str]
):
    answer_listing(http)
    http.get(ORDERS_URL, query=bound, json=page(*orders(2)))

    assert getattr(client, name)() == []

    assert requests(http) == [LISTING_READ, bounded_read(bound)]


@pytest.mark.parametrize(("name", "bound"), ACCOUNT_METHODS)
def test_an_account_number_is_sent_as_the_account_filter(
    client: Client, http: HttpMock, name: str, bound: dict[str, str]
):
    query = {**bound, "account_numbers": ACCOUNT}
    answer_listing(http)
    http.get(ORDERS_URL, query=query, json=page(*orders(2)))

    assert getattr(client, name)(account_number=ACCOUNT) == []

    assert requests(http) == [LISTING_READ, bounded_read(query)]


BAD_ACCOUNT_NUMBERS = [
    pytest.param("", ValueError, id="empty"),
    pytest.param("\u00c41234567", ValueError, id="non-ascii"),
    pytest.param(12345678, TypeError, id="non-str"),
]


@pytest.mark.parametrize("name", ["get_all_open_stock_orders", "cancel_all_stock_orders"])
@pytest.mark.parametrize(("account_number", "error"), BAD_ACCOUNT_NUMBERS)
def test_a_bad_account_number_is_refused_before_any_request(
    client: Client, http: HttpMock, name: str, account_number: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be"):
        getattr(client, name)(account_number=account_number)

    assert requests(http) == []


# Nothing remembered


def test_two_calls_send_two_reads(client: Client, http: HttpMock):
    (order,) = orders(1)
    answer_listing(http)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page(made_open(order)))

    first = client.get_all_open_stock_orders()
    second = client.get_all_open_stock_orders()

    assert [o.id for o in first] == [o.id for o in second] == [order["id"]]
    assert requests(http) == [LISTING_READ, bounded_read(), LISTING_READ, bounded_read()]
