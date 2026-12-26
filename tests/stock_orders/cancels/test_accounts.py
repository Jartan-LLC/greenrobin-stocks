"""The accounts the open-order read and cancel-all cover, on both clients.

Each lists the accounts first, then reads the orders of the accounts asked, at most 12 to a
request. The open-order read checks every open order it builds against them and groups them
by account in the order given; cancel-all refuses the run, before any cancel, when an open
order it can read is of an account not asked for, and cancels in the order read.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    RequestRefusedError,
    UnexpectedResponseError,
)
from tests.accounts.selection import support as selection
from tests.conftest import HttpMock
from tests.stock_orders.cancels.support import (
    ACCOUNT,
    BOUND,
    LISTING_READ,
    ORDERS_URL,
    Request,
    cancel,
    cancel_answer,
    cancel_url,
    made_open,
    orders,
    page,
    requests,
    with_value,
)
from tests.stock_orders.history.fixtures import (
    THIRTEEN,
    account_url,
    answer_listing,
    in_account,
    listed,
)
from tests.support import ANSWER_CLAUSE, LETTERED, edited

pytestmark = pytest.mark.unit

A = ACCOUNT
B = "900000002"
UNLISTED = "900000009"


def read_query(numbers: tuple[str, ...], *, bounded: bool) -> dict[str, str]:
    """The orders read's query for ``numbers``: with the open-order bound, or none (cancel-all)."""
    query = {"account_numbers": ",".join(numbers)}
    return {**query, "updated_at[gte]": BOUND} if bounded else query


def orders_read(numbers: tuple[str, ...], *, bounded: bool) -> Request:
    """The GET of the orders of ``numbers``, named in one request."""
    return ("GET", ORDERS_URL, read_query(numbers, bounded=bounded), b"")


def answer_orders(
    http: HttpMock, numbers: tuple[str, ...], *items: dict[str, Any], bounded: bool
) -> None:
    """Answer the orders read of ``numbers`` with one page of ``items``."""
    http.get(ORDERS_URL, query=read_query(numbers, bounded=bounded), json=page(*items))


def answer_entries(http: HttpMock, entries: list[dict[str, Any]]) -> None:
    """Answer the account listing with ``entries``, as given."""
    http.get(selection.ACCOUNTS, query=selection.LISTING_QUERY, json=selection.page(*entries))


def of_account(order: dict[str, Any], url: str | None) -> dict[str, Any]:
    """``order`` with ``account`` set to ``url`` as given."""
    order["account"] = url
    return order


def open_in(numbers: tuple[str, ...]) -> list[dict[str, Any]]:
    """One recorded order made open per number, each naming that account."""
    return [
        in_account(made_open(order), number)
        for order, number in zip(orders(len(numbers)), numbers, strict=True)
    ]


def raws(found: list[Any]) -> list[object]:
    return [order.raw for order in found]


# The open-order read


def test_open_orders_with_no_number_read_the_default_listed_second(client: Client, http: HttpMock):
    answer_entries(http, list(reversed(listed(A, B))))
    found_orders = open_in((A, A))
    answer_orders(http, (A,), *found_orders, bounded=True)

    found = client.get_all_open_stock_orders()

    assert raws(found) == found_orders
    assert requests(http) == [LISTING_READ, orders_read((A,), bounded=True)]


def test_open_orders_come_back_in_the_order_of_the_accounts_given(client: Client, http: HttpMock):
    # GIVEN one answer interleaving A's and the lettered account's open orders, one naming its
    # account in lower case, and a closed order the model can't read that names no account
    answer_listing(http, A, LETTERED)
    a1, l1, a2, l2 = open_in((A, LETTERED, A, LETTERED))
    of_account(l2, account_url(LETTERED.lower()))
    closed = of_account(with_value(orders(5)[4], "quantity", ["synthetic"]), None)
    answer_orders(http, (LETTERED, A), a1, l1, closed, a2, l2, bounded=True)

    found = client.get_all_open_stock_orders(account_number=[LETTERED, A])

    # THEN the closed order is never read for its account, and the lettered account's come first
    assert raws(found) == [l1, l2, a1, a2]
    assert requests(http) == [LISTING_READ, orders_read((LETTERED, A), bounded=True)]


ELSEWHERE: list[Any] = [
    pytest.param(account_url(B), id="another-listed-account"),
    pytest.param(f"{account_url(A)}positions/", id="not-an-account-url"),
    pytest.param(None, id="no-account"),
]


@pytest.mark.parametrize("account", ELSEWHERE)
def test_an_open_order_of_an_account_not_asked_for_raises_naming_no_account(
    client: Client, http: HttpMock, account: str | None
):
    answer_listing(http, A, B)
    first, other = open_in((A, A))
    of_account(other, account)
    answer_orders(http, (A,), first, other, bounded=True)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_all_open_stock_orders()

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("GET", ORDERS_URL, None, other)
    assert str(error) == (
        f"unexpected answer: GET {ORDERS_URL}: an order names no account, or an account"
        f" not asked for; {ANSWER_CLAUSE}"
    )


@pytest.mark.parametrize("account", ELSEWHERE)
def test_a_closed_order_of_an_account_not_asked_for_is_left_out_unread(
    client: Client, http: HttpMock, account: str | None
):
    answer_listing(http, A, B)
    (first,) = open_in((A,))
    closed = of_account(orders(2)[1], account)
    answer_orders(http, (A,), first, closed, bounded=True)

    assert raws(client.get_all_open_stock_orders()) == [first]


# Cancel-all


def test_cancel_all_with_no_number_cancels_the_default_listed_seconds_open_orders(
    client: Client, http: HttpMock
):
    answer_entries(http, list(reversed(listed(A, B))))
    first, second = open_in((A, A))
    answer_orders(http, (A,), first, second, bounded=False)
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert raws(cancelled) == [first, second]
    assert requests(http) == [
        LISTING_READ,
        orders_read((A,), bounded=False),
        cancel(first["id"]),
        cancel(second["id"]),
    ]


@pytest.mark.parametrize("account", ELSEWHERE)
def test_cancel_all_with_no_number_refuses_an_open_order_of_another_account(
    client: Client, http: HttpMock, account: str | None
):
    # The default's open order comes first, so a check made as each order is cancelled would
    # already have cancelled it.
    answer_listing(http, A, B)
    first, other = open_in((A, A))
    of_account(other, account)
    answer_orders(http, (A,), first, other, bounded=False)
    http.post(cancel_url(first["id"]), json=cancel_answer())

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_stock_orders()

    error = raised.value
    assert (error.method, error.url, error.body) == ("GET", ORDERS_URL, other)
    assert str(error) == (
        f"unexpected answer: GET {ORDERS_URL}: an open order names no account, or an account"
        f" not asked for; no order was cancelled; {ANSWER_CLAUSE}"
    )
    assert requests(http) == [LISTING_READ, orders_read((A,), bounded=False)]


def test_cancel_all_cancels_the_accounts_given_in_the_order_read(client: Client, http: HttpMock):
    # One of the lettered account's orders names it in lower case: it is still that account's.
    answer_listing(http, A, B, LETTERED)
    a1, l1, a2 = open_in((A, LETTERED, A))
    of_account(l1, account_url(LETTERED.lower()))
    answer_orders(http, (LETTERED, A), a1, l1, a2, bounded=False)
    for order in (a1, l1, a2):
        http.post(cancel_url(order["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders(account_number=(LETTERED, A))

    assert raws(cancelled) == [a1, l1, a2]
    assert requests(http) == [
        LISTING_READ,
        orders_read((LETTERED, A), bounded=False),
        cancel(a1["id"]),
        cancel(l1["id"]),
        cancel(a2["id"]),
    ]


def test_cancel_all_refuses_an_open_order_of_a_listed_account_not_given(
    client: Client, http: HttpMock
):
    answer_listing(http, A, B, LETTERED)
    first, other = open_in((A, B))
    answer_orders(http, (LETTERED, A), first, other, bounded=False)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_stock_orders(account_number=[LETTERED, A])

    assert raised.value.body == other
    assert requests(http) == [LISTING_READ, orders_read((LETTERED, A), bounded=False)]


def test_cancel_all_sends_no_cancel_when_reading_the_second_request_fails(
    client: Client, http: HttpMock
):
    answer_listing(http, *THIRTEEN)
    answer_orders(http, THIRTEEN[:12], *open_in(THIRTEEN[:2]), bounded=False)
    http.get(
        ORDERS_URL,
        query=read_query(THIRTEEN[12:], bounded=False),
        status=500,
        json={"detail": "synthetic"},
    )

    with pytest.raises(RequestRefusedError) as raised:
        client.cancel_all_stock_orders(account_number=list(THIRTEEN))

    assert raised.value.status == 500
    assert requests(http) == [
        LISTING_READ,
        orders_read(THIRTEEN[:12], bounded=False),
        orders_read(THIRTEEN[12:], bounded=False),
    ]


def test_cancel_all_refuses_a_second_request_answered_with_the_first_ones_open_orders(
    client: Client, http: HttpMock
):
    # GIVEN Robinhood ignoring the filter: the thirteenth account's request answers the
    # first account's open orders, so a guard against every account asked would cancel them
    # and leave the thirteenth's
    answered = open_in(THIRTEEN[:1] * 2)
    answer_listing(http, *THIRTEEN)
    answer_orders(http, THIRTEEN[:12], *answered, bounded=False)
    answer_orders(http, THIRTEEN[12:], *answered, bounded=False)
    for order in answered:
        http.post(cancel_url(order["id"]), json=cancel_answer())

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_stock_orders(account_number=list(THIRTEEN))

    assert raised.value.body == answered[0]
    assert str(raised.value).endswith(
        f"or an account not asked for; no order was cancelled; {ANSWER_CLAUSE}"
    )
    assert requests(http) == [
        LISTING_READ,
        orders_read(THIRTEEN[:12], bounded=False),
        orders_read(THIRTEEN[12:], bounded=False),
    ]


def test_cancel_all_raises_on_a_failed_listing_read_with_nothing_else_sent(
    client: Client, http: HttpMock
):
    http.get(
        selection.ACCOUNTS,
        query=selection.LISTING_QUERY,
        status=500,
        json={"detail": "synthetic"},
    )

    with pytest.raises(RequestRefusedError):
        client.cancel_all_stock_orders()

    assert requests(http) == [LISTING_READ]


def test_cancel_all_raises_on_a_malformed_listing_page_with_nothing_else_sent(
    client: Client, http: HttpMock
):
    http.get(selection.ACCOUNTS, query=selection.LISTING_QUERY, json={"results": "synthetic"})

    with pytest.raises(UnexpectedResponseError):
        client.cancel_all_stock_orders()

    assert requests(http) == [LISTING_READ]


@pytest.mark.parametrize(
    ("given", "message"),
    [
        pytest.param(
            UNLISTED,
            "account_number isn't one of the accounts Robinhood lists for this login",
            id="bare-number",
        ),
        pytest.param(
            [A, UNLISTED],
            "account_number[1] isn't one of the accounts Robinhood lists for this login",
            id="list-entry",
        ),
    ],
)
def test_cancel_all_refuses_an_unlisted_number_after_the_listing_only(
    client: Client, http: HttpMock, given: object, message: str
):
    answer_listing(http, A, B)

    with pytest.raises(ValueError, match=r"isn't one of the accounts") as raised:
        client.cancel_all_stock_orders(account_number=given)  # pyright: ignore[reportArgumentType] -- the sequence form

    assert str(raised.value) == message
    assert requests(http) == [LISTING_READ]


def test_cancel_all_raises_with_no_default_marked_after_the_listing_only(
    client: Client, http: HttpMock
):
    answer_entries(http, [edited(entry, is_default=False) for entry in listed(A, B)])

    with pytest.raises(DefaultAccountError):
        client.cancel_all_stock_orders()

    assert requests(http) == [LISTING_READ]


@pytest.mark.parametrize(
    ("given", "error"),
    [
        pytest.param({A}, TypeError, id="set"),
        pytest.param([], ValueError, id="empty-list"),
    ],
)
@pytest.mark.parametrize("name", ["get_all_open_stock_orders", "cancel_all_stock_orders"])
def test_a_refused_form_of_account_number_sends_nothing(
    client: Client, http: HttpMock, name: str, given: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must (be|name) .*(sequence)"):
        getattr(client, name)(account_number=given)

    assert http.calls == []
