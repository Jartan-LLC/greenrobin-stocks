"""Open option orders on both clients: one bounded read, kept when ``cancel_url`` is set.

The bound comes from the client's clock: the harness's fake clock at its default instant,
or one a case pins with ``set_clock``.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._core import set_clock
from tests.conftest import HttpMock
from tests.harness import FakeClock, HarnessRun
from tests.option_orders.history.fixtures import (
    ACCOUNT_1,
    ACCOUNT_2,
    MALFORMED,
    OPTION_ORDERS_URL,
    UNREADABLE,
    UNREADABLE_PATHS,
    all_orders,
    cancel_request,
    cancel_url_empty_order,
    malformed,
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


@pytest.mark.parametrize("kind", MALFORMED)
def test_a_malformed_closed_order_leaves_the_read_alone(client: Client, http: HttpMock, kind: str):
    closed, opened = malformed(all_orders()[1], kind), open_order(2)
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(closed, opened))

    orders = client.get_all_open_option_orders()

    assert [order.raw for order in orders] == [opened]


@pytest.mark.parametrize("kind", UNREADABLE)
def test_an_unreadable_open_order_raises_naming_its_field(
    client: Client, http: HttpMock, kind: str
):
    http.get(
        OPTION_ORDERS_URL, query=BOUNDED, json=page(open_order(0), malformed(open_order(2), kind))
    )

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_all_open_option_orders()

    assert str(raised.value).startswith(UNREADABLE_PATHS[kind])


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


def of_account(order: dict[str, Any], account_number: str | None) -> dict[str, Any]:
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


ELSEWHERE: list[Any] = [
    pytest.param(ACCOUNT_2, id="another-account"),
    pytest.param(f"{ACCOUNT_1}1", id="a-longer-number"),
    pytest.param(None, id="no-account"),
]


@pytest.mark.parametrize("account", ELSEWHERE)
def test_an_open_order_outside_the_account_given_refuses_the_run_before_any_cancel(
    client: Client, http: HttpMock, account: str | None
):
    # Robinhood is asked for one account's orders; were it to ignore the filter, the run
    # would cancel another account's orders. The order in the account given comes first,
    # so a check made only as each order is cancelled would already have cancelled it.
    query = {"account_numbers": ACCOUNT_1}
    own = of_account(open_order(0), ACCOUNT_1)
    other = of_account(open_order(2), account)
    http.get(OPTION_ORDERS_URL, query=query, json=page(own, other))
    for order in (own, other):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_option_orders(account_number=ACCOUNT_1)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "GET",
        OPTION_ORDERS_URL,
        None,
        other,
    )
    assert str(error) == (
        f"Unexpected answer: GET {OPTION_ORDERS_URL}: an open order isn't in the account asked"
        " for; no order was cancelled"
    )
    assert requests(http) == [("GET", OPTION_ORDERS_URL, query)]


def uncancellable(kind: str) -> Any:
    """An open order of the account given that cancel-all counts instead of cancelling."""
    if kind == "no-id":
        order = of_account(open_order(4), ACCOUNT_1)
        del order["id"]
        return order
    return malformed(of_account(open_order(4), ACCOUNT_1), "decimal")


@pytest.mark.parametrize("kind", ["no-id", "unreadable"])
def test_an_order_outside_the_account_still_refuses_the_run_beside_an_uncancellable_one(
    client: Client, http: HttpMock, kind: str
):
    query = {"account_numbers": ACCOUNT_1}
    own = of_account(open_order(0), ACCOUNT_1)
    other = of_account(open_order(2), ACCOUNT_2)
    http.get(OPTION_ORDERS_URL, query=query, json=page(own, uncancellable(kind), other))
    for order in (own, other):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_option_orders(account_number=ACCOUNT_1)

    assert raised.value.body == other
    assert requests(http) == [("GET", OPTION_ORDERS_URL, query)]


def test_an_order_with_no_id_outside_the_account_refuses_the_run(client: Client, http: HttpMock):
    # An order that can't be cancelled by id still shows that Robinhood ignored the filter.
    query = {"account_numbers": ACCOUNT_1}
    own = of_account(open_order(0), ACCOUNT_1)
    other = of_account(open_order(2), ACCOUNT_2)
    del other["id"]
    http.get(OPTION_ORDERS_URL, query=query, json=page(own, other))
    http.post(f"{OPTION_ORDERS_URL}{own['id']}/cancel/", json={})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_option_orders(account_number=ACCOUNT_1)

    assert raised.value.body == other
    assert requests(http) == [("GET", OPTION_ORDERS_URL, query)]


@pytest.mark.parametrize("account", ELSEWHERE)
def test_a_closed_order_outside_the_account_given_leaves_the_run_alone(
    client: Client, http: HttpMock, account: str | None
):
    # Only open orders are cancelled, so only they are checked against the account.
    query = {"account_numbers": ACCOUNT_1}
    own = of_account(open_order(0), ACCOUNT_1)
    closed = of_account(all_orders()[1], account)
    http.get(OPTION_ORDERS_URL, query=query, json=page(own, closed))
    http.post(f"{OPTION_ORDERS_URL}{own['id']}/cancel/", json={})

    orders = client.cancel_all_option_orders(account_number=ACCOUNT_1)

    assert [order.raw for order in orders] == [own]
    assert requests(http) == [("GET", OPTION_ORDERS_URL, query), cancel_request(own["id"])]


def test_with_no_account_given_open_orders_of_every_account_are_cancelled(
    client: Client, http: HttpMock
):
    first = of_account(open_order(0), ACCOUNT_1)
    second = of_account(open_order(2), ACCOUNT_2)
    http.get(OPTION_ORDERS_URL, query={}, json=page(first, second))
    for order in (first, second):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    orders = client.cancel_all_option_orders()

    assert [order.raw for order in orders] == [first, second]
    assert requests(http) == [
        ("GET", OPTION_ORDERS_URL, {}),
        cancel_request(first["id"]),
        cancel_request(second["id"]),
    ]
