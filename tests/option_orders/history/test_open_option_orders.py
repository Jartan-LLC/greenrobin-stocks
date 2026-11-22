"""Open option orders on both clients: one bounded read, kept when ``cancel_url`` is set.

The bound comes from the client's clock: the harness's fake clock at its default instant,
or one a case pins with ``set_clock``.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client, RequestRefusedError, UnexpectedResponseError
from greenrobin_stocks._core import set_clock
from tests.conftest import HttpMock
from tests.harness import FakeClock, HarnessRun
from tests.option_orders.history.fixtures import (
    ACCOUNT_1,
    ACCOUNT_2,
    OPTION_ORDERS_URL,
    all_orders,
    cancel_request,
    cancel_url_empty_order,
    open_order,
    page,
    requests,
)
from tests.option_orders.history.test_window import WINDOW_CASES

pytestmark = pytest.mark.unit

# The bound sent at the harness clock's default instant, 1_700_000_000.
DEFAULT_BOUND = "2022-11-14T10:13:20Z"
BOUNDED = {"updated_at[gte]": DEFAULT_BOUND}


def test_the_read_sends_the_bound_from_the_clock(client: Client, http: HttpMock):
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(*all_orders()))

    assert client.get_all_open_option_orders() == []
    assert requests(http) == [("GET", OPTION_ORDERS_URL, BOUNDED)]


@pytest.mark.parametrize("case", WINDOW_CASES, ids=lambda case: str(case[0]))
def test_a_pinned_clock_sends_its_bound_inside_the_eastern_band(
    client: Client, harness_run: HarnessRun, http: HttpMock, case: tuple[int, str, str, str]
):
    now, bound, earliest, latest = case
    set_clock(harness_run.client._state, FakeClock(float(now)))
    http.get(OPTION_ORDERS_URL, query={"updated_at[gte]": bound}, json=page())

    client.get_all_open_option_orders()

    ((_, _, query),) = requests(http)
    sent = query["updated_at[gte]"]
    assert sent == bound
    # An order placed 365 Eastern days before now (latest) is inside the window.
    assert earliest <= sent <= latest


def test_only_the_orders_with_a_cancel_url_are_kept_in_the_order_received(
    client: Client, http: HttpMock
):
    first, closed, second = open_order(0), all_orders()[1], open_order(2)
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(first, closed, second))

    orders = client.get_all_open_option_orders()

    assert [order.raw for order in orders] == [first, second]
    assert closed["cancel_url"] is None


def test_an_empty_cancel_url_is_not_open(client: Client, http: HttpMock):
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(cancel_url_empty_order(), open_order(2)))

    orders = client.get_all_open_option_orders()

    assert [order.id for order in orders] == [all_orders()[2]["id"]]


def test_a_failed_page_of_the_bounded_read_raises_with_no_list(client: Client, http: HttpMock):
    link = f"{OPTION_ORDERS_URL}?cursor=synthetic-2"
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(open_order(0), link=link))
    http.get(OPTION_ORDERS_URL, query={"cursor": "synthetic-2"}, status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_all_open_option_orders()

    assert raised.value.status == 500
    assert raised.value.body == {"detail": "x"}
    assert len(http.calls) == 2


def test_with_no_account_number_no_account_filter_is_sent(client: Client, http: HttpMock):
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(open_order(0)))

    client.get_all_open_option_orders()

    ((_, _, query),) = requests(http)
    assert "account_numbers" not in query


def test_an_account_number_is_sent_beside_the_bound(client: Client, http: HttpMock):
    query = {"account_numbers": ACCOUNT_1, **BOUNDED}
    http.get(OPTION_ORDERS_URL, query=query, json=page(open_order(0)))

    orders = client.get_all_open_option_orders(account_number=ACCOUNT_1)

    assert len(orders) == 1
    assert requests(http) == [("GET", OPTION_ORDERS_URL, query)]


def of_account(order: dict[str, Any], account_number: str) -> dict[str, Any]:
    """``order`` with its ``account_number`` set to ``account_number``."""
    order["account_number"] = account_number
    return order


def test_cancel_all_reads_and_cancels_only_the_given_accounts_orders(
    client: Client, http: HttpMock
):
    # Cancel-all reads the whole history: the account filter alone, with no bound.
    query = {"account_numbers": ACCOUNT_1}
    first, closed, second = (
        of_account(order, ACCOUNT_1) for order in (open_order(0), all_orders()[1], open_order(2))
    )
    http.get(OPTION_ORDERS_URL, query=query, json=page(first, closed, second))
    for order in (first, second):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    orders = client.cancel_all_option_orders(account_number=ACCOUNT_1)

    assert [order.raw for order in orders] == [first, second]
    assert requests(http) == [
        ("GET", OPTION_ORDERS_URL, query),
        cancel_request(first["id"]),
        cancel_request(second["id"]),
    ]


@pytest.mark.parametrize("foreign", [open_order(2), all_orders()[1]], ids=["open", "closed"])
def test_cancel_all_for_one_account_raises_with_no_post_when_the_read_holds_another_accounts(
    client: Client, http: HttpMock, foreign: dict[str, Any]
):
    # The filter not applied: every account's orders come back, and none may be cancelled.
    query = {"account_numbers": ACCOUNT_1}
    own = of_account(open_order(0), ACCOUNT_1)
    other = of_account(dict(foreign), ACCOUNT_2)
    http.get(OPTION_ORDERS_URL, query=query, json=page(own, other))
    for order in (own, other):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_option_orders(account_number=ACCOUNT_1)

    assert raised.value.body == other
    assert str(raised.value).endswith(": an order of another account")
    assert ACCOUNT_1 not in str(raised.value)
    assert ACCOUNT_2 not in str(raised.value)
    assert requests(http) == [("GET", OPTION_ORDERS_URL, query)]
