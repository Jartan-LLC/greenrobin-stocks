"""Open option orders on both clients: one bounded read per account, after the account listing.

The bound comes from the client's clock: the harness's fake clock at its default instant,
or one a case pins with ``set_clock``.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.harness import FakeClock, HarnessRun
from tests.option_orders.history.fixtures import (
    ACCOUNT_1,
    ACCOUNT_2,
    LISTING_QUERY,
    LISTING_REQUEST,
    LISTING_URL,
    MALFORMED,
    OPTION_ORDERS_URL,
    UNREADABLE,
    UNREADABLE_PATHS,
    account_query,
    all_orders,
    cancel_request,
    cancel_url_empty_order,
    listing_entry,
    malformed,
    of_account,
    open_order,
    page,
    register_listing,
    requests,
)
from tests.orders.window_support import WINDOW_CASES
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

# The bound sent at the harness clock's default instant, 1_700_000_000.
DEFAULT_BOUND = "2022-11-14T10:13:20Z"
BOUNDED = account_query(**{"updated_at[gte]": DEFAULT_BOUND})


def test_the_read_sends_the_bound_from_the_clock(client: Client, http: HttpMock):
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(*all_orders()))

    assert client.get_all_open_option_orders() == []
    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, BOUNDED)]


@pytest.mark.parametrize("case", WINDOW_CASES, ids=lambda case: str(case[0]))
def test_a_pinned_clock_sends_its_bound_inside_the_eastern_band(
    client: Client, harness_run: HarnessRun, http: HttpMock, case: tuple[int, str, str, str]
):
    now, bound, earliest, latest = case
    harness_run.client._state.set_clock(FakeClock(float(now)))
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(**{"updated_at[gte]": bound}), json=page())

    client.get_all_open_option_orders()

    (_, (_, _, query)) = requests(http)
    sent = query["updated_at[gte]"]
    assert sent == bound
    # An order placed 365 Eastern days before now (latest) is inside the window.
    assert earliest <= sent <= latest


def test_only_the_orders_with_a_cancel_url_are_kept_in_the_order_received(
    client: Client, http: HttpMock
):
    first, closed, second = open_order(0), all_orders()[1], open_order(2)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(first, closed, second))

    orders = client.get_all_open_option_orders()

    assert [order.raw for order in orders] == [first, second]
    assert closed["cancel_url"] is None


def test_an_empty_cancel_url_is_not_open(client: Client, http: HttpMock):
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(cancel_url_empty_order(), open_order(2)))

    orders = client.get_all_open_option_orders()

    assert [order.id for order in orders] == [all_orders()[2]["id"]]


@pytest.mark.parametrize("kind", MALFORMED)
def test_a_malformed_closed_order_leaves_the_read_alone(client: Client, http: HttpMock, kind: str):
    closed, opened = malformed(all_orders()[1], kind), open_order(2)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(closed, opened))

    orders = client.get_all_open_option_orders()

    assert [order.raw for order in orders] == [opened]


@pytest.mark.parametrize("kind", UNREADABLE)
def test_an_unreadable_open_order_raises_naming_its_field(
    client: Client, http: HttpMock, kind: str
):
    register_listing(http)
    http.get(
        OPTION_ORDERS_URL, query=BOUNDED, json=page(open_order(0), malformed(open_order(2), kind))
    )

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_all_open_option_orders()

    assert str(raised.value).startswith(UNREADABLE_PATHS[kind])


def test_a_failed_page_of_the_bounded_read_raises_with_no_list(client: Client, http: HttpMock):
    link = f"{OPTION_ORDERS_URL}?cursor=synthetic-2"
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(open_order(0), link=link))
    http.get(OPTION_ORDERS_URL, query={"cursor": "synthetic-2"}, status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_all_open_option_orders()

    assert raised.value.status == 500
    assert raised.value.body == {"detail": "x"}
    assert len(http.calls) == 3


def test_with_no_account_number_the_default_account_is_read_after_the_listing(
    client: Client, http: HttpMock
):
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(open_order(0)))

    client.get_all_open_option_orders()

    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, BOUNDED)]


def test_an_account_number_is_sent_beside_the_bound(client: Client, http: HttpMock):
    query = account_query(ACCOUNT_1, **{"updated_at[gte]": DEFAULT_BOUND})
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=query, json=page(of_account(open_order(0), ACCOUNT_1)))

    orders = client.get_all_open_option_orders(account_number=ACCOUNT_1)

    assert len(orders) == 1
    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, query)]


def test_several_accounts_open_orders_are_read_one_account_after_another(
    client: Client, http: HttpMock
):
    b_order, a_order = of_account(open_order(0), ACCOUNT_2), of_account(open_order(2), ACCOUNT_1)
    b_query = account_query(ACCOUNT_2, **{"updated_at[gte]": DEFAULT_BOUND})
    a_query = account_query(ACCOUNT_1, **{"updated_at[gte]": DEFAULT_BOUND})
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=b_query, json=page(b_order))
    http.get(OPTION_ORDERS_URL, query=a_query, json=page(a_order))

    orders = client.get_all_open_option_orders(account_number=(ACCOUNT_2, ACCOUNT_1))

    assert [order.raw for order in orders] == [b_order, a_order]
    assert requests(http) == [
        LISTING_REQUEST,
        ("GET", OPTION_ORDERS_URL, b_query),
        ("GET", OPTION_ORDERS_URL, a_query),
    ]


@pytest.mark.parametrize("account", ["another-account", "no-account"])
def test_an_open_order_of_an_account_not_asked_for_raises(
    client: Client, http: HttpMock, account: str
):
    other = of_account(open_order(2), ACCOUNT_2 if account == "another-account" else None)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(open_order(0), other))

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_all_open_option_orders()

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "GET",
        OPTION_ORDERS_URL,
        None,
        other,
    )
    assert str(error) == (
        f"unexpected answer: GET {OPTION_ORDERS_URL}: an order names no account, or an account"
        f" not asked for; {ANSWER_CLAUSE}"
    )


def test_two_open_reads_answered_with_the_same_orders_raise(client: Client, http: HttpMock):
    # GIVEN Robinhood ignoring the filter: both accounts' reads answer ACCOUNT_1's orders
    answered = of_account(open_order(0), ACCOUNT_1)
    register_listing(http)
    for number in (ACCOUNT_1, ACCOUNT_2):
        query = account_query(number, **{"updated_at[gte]": DEFAULT_BOUND})
        http.get(OPTION_ORDERS_URL, query=query, json=page(answered))

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_all_open_option_orders(account_number=[ACCOUNT_1, ACCOUNT_2])

    assert raised.value.body == answered


def test_a_closed_order_of_another_account_leaves_the_open_read_alone(
    client: Client, http: HttpMock
):
    opened, closed = open_order(0), of_account(all_orders()[1], ACCOUNT_2)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(opened, closed))

    orders = client.get_all_open_option_orders()

    assert [order.raw for order in orders] == [opened]


def test_cancel_all_reads_and_cancels_only_the_given_accounts_orders(
    client: Client, http: HttpMock
):
    # Cancel-all reads the whole history: the account filter alone, with no bound.
    query = account_query(ACCOUNT_1)
    first, closed, second = (
        of_account(order, ACCOUNT_1) for order in (open_order(0), all_orders()[1], open_order(2))
    )
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=query, json=page(first, closed, second))
    for order in (first, second):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    orders = client.cancel_all_option_orders(account_number=ACCOUNT_1)

    assert [order.raw for order in orders] == [first, second]
    assert requests(http) == [
        LISTING_REQUEST,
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
    query = account_query(ACCOUNT_1)
    own = of_account(open_order(0), ACCOUNT_1)
    other = of_account(open_order(2), account)
    register_listing(http)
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
        f"unexpected answer: GET {OPTION_ORDERS_URL}: an open order names no account, or an"
        f" account not asked for; no order was cancelled; {ANSWER_CLAUSE}"
    )
    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, query)]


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
    query = account_query(ACCOUNT_1)
    own = of_account(open_order(0), ACCOUNT_1)
    other = of_account(open_order(2), ACCOUNT_2)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=query, json=page(own, uncancellable(kind), other))
    for order in (own, other):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_option_orders(account_number=ACCOUNT_1)

    assert raised.value.body == other
    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, query)]


def test_an_order_with_no_id_outside_the_account_refuses_the_run(client: Client, http: HttpMock):
    # An order that can't be cancelled by id still shows that Robinhood ignored the filter.
    query = account_query(ACCOUNT_1)
    own = of_account(open_order(0), ACCOUNT_1)
    other = of_account(open_order(2), ACCOUNT_2)
    del other["id"]
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=query, json=page(own, other))
    http.post(f"{OPTION_ORDERS_URL}{own['id']}/cancel/", json={})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_option_orders(account_number=ACCOUNT_1)

    assert raised.value.body == other
    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, query)]


@pytest.mark.parametrize("account", ELSEWHERE)
def test_a_closed_order_outside_the_account_given_leaves_the_run_alone(
    client: Client, http: HttpMock, account: str | None
):
    # Only open orders are cancelled, so only they are checked against the account.
    query = account_query(ACCOUNT_1)
    own = of_account(open_order(0), ACCOUNT_1)
    closed = of_account(all_orders()[1], account)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=query, json=page(own, closed))
    http.post(f"{OPTION_ORDERS_URL}{own['id']}/cancel/", json={})

    orders = client.cancel_all_option_orders(account_number=ACCOUNT_1)

    assert [order.raw for order in orders] == [own]
    assert requests(http) == [
        LISTING_REQUEST,
        ("GET", OPTION_ORDERS_URL, query),
        cancel_request(own["id"]),
    ]


def test_with_no_account_given_only_the_default_accounts_open_orders_are_cancelled(
    client: Client, http: HttpMock
):
    first, second = open_order(0), open_order(2)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=page(first, second))
    for order in (first, second):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    orders = client.cancel_all_option_orders()

    assert [order.raw for order in orders] == [first, second]
    assert requests(http) == [
        LISTING_REQUEST,
        ("GET", OPTION_ORDERS_URL, account_query()),
        cancel_request(first["id"]),
        cancel_request(second["id"]),
    ]


@pytest.mark.parametrize("account", ELSEWHERE)
def test_with_no_account_given_an_open_order_of_another_account_refuses_the_run(
    client: Client, http: HttpMock, account: str | None
):
    own, other = open_order(0), of_account(open_order(2), account)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=page(own, other))

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_option_orders()

    assert raised.value.body == other
    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, account_query())]


def test_cancel_all_of_several_accounts_reads_each_then_cancels_in_the_order_read(
    client: Client, http: HttpMock
):
    b_order, a_order = of_account(open_order(0), ACCOUNT_2), of_account(open_order(2), ACCOUNT_1)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_2), json=page(b_order))
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_1), json=page(a_order))
    for order in (b_order, a_order):
        http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    orders = client.cancel_all_option_orders(account_number=[ACCOUNT_2, ACCOUNT_1])

    assert [order.raw for order in orders] == [b_order, a_order]
    assert requests(http) == [
        LISTING_REQUEST,
        ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_2)),
        ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_1)),
        cancel_request(b_order["id"]),
        cancel_request(a_order["id"]),
    ]


def test_two_reads_answered_with_the_same_open_orders_refuse_the_run_before_any_cancel(
    client: Client, http: HttpMock
):
    # GIVEN Robinhood ignoring the filter: both accounts' reads answer ACCOUNT_1's open
    # order, so a guard against every account asked would cancel it and leave ACCOUNT_2's
    answered = of_account(open_order(0), ACCOUNT_1)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_1), json=page(answered))
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_2), json=page(answered))
    http.post(f"{OPTION_ORDERS_URL}{answered['id']}/cancel/", json={})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_option_orders(account_number=[ACCOUNT_1, ACCOUNT_2])

    assert raised.value.body == answered
    assert str(raised.value).endswith(
        f"or an account not asked for; no order was cancelled; {ANSWER_CLAUSE}"
    )
    assert requests(http) == [
        LISTING_REQUEST,
        ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_1)),
        ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_2)),
    ]


def test_a_failed_read_of_the_second_account_sends_no_cancel(client: Client, http: HttpMock):
    b_order = of_account(open_order(0), ACCOUNT_2)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_2), json=page(b_order))
    http.get(OPTION_ORDERS_URL, query=account_query(ACCOUNT_1), status=500, json={"detail": "x"})
    http.post(f"{OPTION_ORDERS_URL}{b_order['id']}/cancel/", json={})

    with pytest.raises(RequestRefusedError):
        client.cancel_all_option_orders(account_number=[ACCOUNT_2, ACCOUNT_1])

    assert requests(http) == [
        LISTING_REQUEST,
        ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_2)),
        ("GET", OPTION_ORDERS_URL, account_query(ACCOUNT_1)),
    ]


def test_a_failed_listing_read_raises_with_no_history_read_and_no_cancel(
    client: Client, http: HttpMock
):
    http.get(LISTING_URL, query=LISTING_QUERY, status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        client.cancel_all_option_orders()

    assert raised.value.status == 500
    assert requests(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(
    ("entries", "error"),
    [
        pytest.param(
            [
                listing_entry(ACCOUNT_1, is_default=False),
                listing_entry(ACCOUNT_2, is_default=False),
            ],
            DefaultAccountError,
            id="no-default",
        ),
        pytest.param(
            [listing_entry(ACCOUNT_1, is_default=False), {"is_default": "synthetic"}],
            UnreadableFieldError,
            id="unreadable-is-default",
        ),
    ],
)
def test_a_listing_that_names_no_default_raises_with_no_history_read_and_no_cancel(
    client: Client, http: HttpMock, entries: list[dict[str, Any]], error: type[Exception]
):
    register_listing(http, *entries)

    with pytest.raises(error):
        client.cancel_all_option_orders()

    assert requests(http) == [LISTING_REQUEST]


def test_an_unlisted_number_sends_no_history_read_and_no_cancel(client: Client, http: HttpMock):
    register_listing(http)

    with pytest.raises(ValueError, match=r"^account_number\[0\] isn't one of the accounts"):
        client.cancel_all_option_orders(account_number=["900000009"])

    assert requests(http) == [LISTING_REQUEST]
