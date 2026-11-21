"""The open orders: the bounded read, keeping the orders still cancellable."""

import pytest

from greenrobin_stocks import Client, RequestRefusedError, StockOrder
from tests.conftest import HttpMock
from tests.stock_orders.cancels.support import (
    ACCOUNT,
    BOUNDED_QUERY,
    FULL_QUERY,
    ORDERS_URL,
    PAGE_2_URL,
    bounded_read,
    first_page,
    made_open,
    orders,
    page,
    page_2_read,
    requests,
    second_page,
)

pytestmark = pytest.mark.unit

# Each method taking account_number, and the bound its read sends: cancel-all sends none.
ACCOUNT_METHODS = [
    pytest.param("get_all_open_stock_orders", BOUNDED_QUERY, id="get_all_open_stock_orders"),
    pytest.param("cancel_all_stock_orders", FULL_QUERY, id="cancel_all_stock_orders"),
]


def test_only_the_orders_with_a_cancel_url_are_kept_in_read_order(client: Client, http: HttpMock):
    first, closed, third = orders(3)
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page(made_open(first), closed, made_open(third)))

    found = client.get_all_open_stock_orders()

    assert type(found) is list
    assert all(isinstance(order, StockOrder) for order in found)
    assert [order.id for order in found] == [first["id"], third["id"]]
    assert [order.cancel for order in found] == [first["cancel"], third["cancel"]]
    assert [order.raw for order in found] == [first, third]
    assert requests(http) == [bounded_read()]


def test_no_open_order_reads_as_an_empty_list(client: Client, http: HttpMock):
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page(*orders(3)))

    assert client.get_all_open_stock_orders() == []


def test_the_committed_pages_have_no_open_order(client: Client, http: HttpMock):
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=first_page())
    http.get(PAGE_2_URL, json=second_page())

    assert client.get_all_open_stock_orders() == []

    assert requests(http) == [bounded_read(), page_2_read()]


def test_open_orders_on_both_pages_are_kept_across_the_page_boundary(
    client: Client, http: HttpMock
):
    one, two = first_page(), second_page()
    made_open(one["results"][3])
    made_open(two["results"][1])
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=one)
    http.get(PAGE_2_URL, json=two)

    found = client.get_all_open_stock_orders()

    assert [order.id for order in found] == [one["results"][3]["id"], two["results"][1]["id"]]
    assert requests(http) == [bounded_read(), page_2_read()]


@pytest.mark.parametrize("status", [500, 404])
def test_a_failed_second_page_raises_with_its_status_and_body_and_no_list(
    client: Client, http: HttpMock, status: int
):
    one = first_page()
    made_open(one["results"][0])
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=one)
    http.get(PAGE_2_URL, status=status, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_all_open_stock_orders()

    assert raised.value.status == status
    assert raised.value.body == {"detail": "synthetic"}
    assert requests(http) == [bounded_read(), page_2_read()]


# Every account, or only the one given


@pytest.mark.parametrize(("name", "bound"), ACCOUNT_METHODS)
def test_no_account_number_sends_no_account_filter(
    client: Client, http: HttpMock, name: str, bound: dict[str, str]
):
    http.get(ORDERS_URL, query=bound, json=page(*orders(2)))

    assert getattr(client, name)() == []

    assert requests(http) == [bounded_read(bound)]


@pytest.mark.parametrize(("name", "bound"), ACCOUNT_METHODS)
def test_an_account_number_is_sent_as_the_account_filter(
    client: Client, http: HttpMock, name: str, bound: dict[str, str]
):
    query = {**bound, "account_numbers": ACCOUNT}
    http.get(ORDERS_URL, query=query, json=page(*orders(2)))

    assert getattr(client, name)(account_number=ACCOUNT) == []

    assert requests(http) == [bounded_read(query)]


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
    http.get(ORDERS_URL, query=BOUNDED_QUERY, json=page(made_open(order)))

    first = client.get_all_open_stock_orders()
    second = client.get_all_open_stock_orders()

    assert [o.id for o in first] == [o.id for o in second] == [order["id"]]
    assert requests(http) == [bounded_read(), bounded_read()]
