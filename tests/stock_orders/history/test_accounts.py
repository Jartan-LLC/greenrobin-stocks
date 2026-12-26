"""The accounts the history reads cover, on both clients: the default, one number or several.

Each read lists the accounts first, then sends ``orders/?account_numbers=`` naming the
accounts asked, at most 12 to a request, checks every order it builds against them and groups
the orders by account in the order given. Every argument is checked before the first request.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client, DefaultAccountError, UnexpectedResponseError
from tests.accounts.selection import support as selection
from tests.conftest import HttpMock
from tests.stock_orders.history.fixtures import (
    INSTRUMENTS_URL,
    LISTING_REQUEST,
    ORDERS_URL,
    RECORDED_ACCOUNT,
    THIRTEEN,
    account_url,
    answer_listing,
    first_page,
    googl_page,
    in_account,
    listed,
    page,
    requests,
)
from tests.support import ANSWER_CLAUSE, LETTERED, edited

pytestmark = pytest.mark.unit

A = RECORDED_ACCOUNT
B = "900000002"
UNLISTED = "900000009"

READS = [
    pytest.param("get_all_stock_orders", id="get_all_stock_orders"),
    pytest.param("find_stock_orders", id="find_stock_orders"),
]
INSTRUMENT_READ = ("GET", INSTRUMENTS_URL, {"symbol": "GOOGL"})


def orders_read(*numbers: str) -> tuple[str, str, dict[str, str]]:
    """The GET of the orders of ``numbers``, named in one request."""
    return ("GET", ORDERS_URL, {"account_numbers": ",".join(numbers)})


def answer_orders(http: HttpMock, numbers: tuple[str, ...], *orders: dict[str, Any]) -> None:
    """Answer the orders read of ``numbers`` with one page of ``orders``."""
    http.get(ORDERS_URL, query={"account_numbers": ",".join(numbers)}, json=page(*orders))


def answer_entries(http: HttpMock, entries: list[dict[str, Any]]) -> None:
    """Answer the account listing with ``entries``, as given."""
    http.get(selection.ACCOUNTS, query=selection.LISTING_QUERY, json=selection.page(*entries))


def recorded(count: int) -> list[dict[str, Any]]:
    """The first ``count`` recorded orders of page 1, each of the recorded account."""
    return first_page()["results"][:count]


def of_account(order: dict[str, Any], url: str | None) -> dict[str, Any]:
    """``order`` with ``account`` set to ``url`` as given."""
    order["account"] = url
    return order


def raws(orders: list[Any]) -> list[object]:
    return [order.raw for order in orders]


# The accounts read


def test_with_no_number_the_default_listed_second_is_the_account_read(
    client: Client, http: HttpMock
):
    answer_entries(http, list(reversed(listed(A, B))))
    orders = recorded(2)
    answer_orders(http, (A,), *orders)

    found = client.get_all_stock_orders()

    assert raws(found) == orders
    assert requests(http) == [LISTING_REQUEST, orders_read(A)]


def test_a_number_in_another_letter_case_sends_the_listing_spelling(client: Client, http: HttpMock):
    answer_listing(http, A, LETTERED)
    orders = [in_account(order, LETTERED) for order in recorded(2)]
    answer_orders(http, (LETTERED,), *orders)

    found = client.get_all_stock_orders(account_number=LETTERED.lower())

    assert raws(found) == orders
    assert requests(http) == [LISTING_REQUEST, orders_read(LETTERED)]


@pytest.mark.parametrize("given", [B, [B], (B,)], ids=["str", "list", "tuple"])
def test_one_number_alone_or_in_a_list_or_tuple_sends_the_same_requests(
    client: Client, http: HttpMock, given: object
):
    answer_listing(http, A, B)
    orders = [in_account(order, B) for order in recorded(2)]
    answer_orders(http, (B,), *orders)

    found = client.get_all_stock_orders(account_number=given)  # pyright: ignore[reportArgumentType] -- the sequence forms

    assert raws(found) == orders
    assert requests(http) == [LISTING_REQUEST, orders_read(B)]


@pytest.mark.parametrize("name", READS)
def test_two_accounts_go_in_one_request_and_come_back_in_the_order_given(
    client: Client, http: HttpMock, name: str
):
    # GIVEN one answer that interleaves A's and the lettered account's orders, one of the
    # latter naming its account in lower case
    answer_listing(http, A, B, LETTERED)
    a1, a2, l1, l2 = recorded(4)
    in_account(l1, LETTERED)
    of_account(l2, account_url(LETTERED.lower()))
    answer_orders(http, (LETTERED, A), a1, l1, a2, l2)

    # WHEN the lettered account is given first
    found = getattr(client, name)(account_number=[LETTERED, A])

    # THEN its orders come first, each account's in the answer's order
    assert raws(found) == [l1, l2, a1, a2]
    assert requests(http) == [LISTING_REQUEST, orders_read(LETTERED, A)]


def test_a_repeated_account_is_sent_once(client: Client, http: HttpMock):
    answer_listing(http, A, LETTERED)
    orders = [in_account(order, LETTERED) for order in recorded(2)]
    answer_orders(http, (LETTERED,), *orders)

    found = client.get_all_stock_orders(account_number=[LETTERED, LETTERED.lower()])

    assert raws(found) == orders
    assert requests(http) == [LISTING_REQUEST, orders_read(LETTERED)]


def test_thirteen_accounts_send_twelve_then_one_merged_in_the_order_given(
    client: Client, http: HttpMock
):
    # GIVEN the first request's answer holds the second account's order before the first's
    answer_listing(http, *THIRTEEN)
    first, second, last = (
        in_account(order, number)
        for order, number in zip(recorded(3), (THIRTEEN[0], THIRTEEN[1], THIRTEEN[12]), strict=True)
    )
    answer_orders(http, THIRTEEN[:12], second, first)
    answer_orders(http, THIRTEEN[12:], last)

    found = client.get_all_stock_orders(account_number=list(THIRTEEN))

    assert raws(found) == [first, second, last]
    assert requests(http) == [
        LISTING_REQUEST,
        orders_read(*THIRTEEN[:12]),
        orders_read(THIRTEEN[12]),
    ]


def test_a_second_request_answered_with_the_first_ones_orders_raises_and_never_returns_them_twice(
    client: Client, http: HttpMock
):
    # GIVEN Robinhood ignoring the filter: the thirteenth account's request answers the
    # first account's orders
    answer_listing(http, *THIRTEEN)
    first, second = (in_account(order, THIRTEEN[0]) for order in recorded(2))
    answer_orders(http, THIRTEEN[:12], first, second)
    answer_orders(http, THIRTEEN[12:], first, second)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_all_stock_orders(account_number=list(THIRTEEN))

    assert raised.value.body == first
    assert str(raised.value) == (
        f"unexpected answer: GET {ORDERS_URL}: an order names no account, or an account"
        f" not asked for; {ANSWER_CLAUSE}"
    )
    assert requests(http) == [
        LISTING_REQUEST,
        orders_read(*THIRTEEN[:12]),
        orders_read(THIRTEEN[12]),
    ]


# Checks before the first request


def test_a_refused_start_date_with_a_listed_number_sends_nothing(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^start_date must not be empty or blank"):
        client.get_all_stock_orders(account_number=[A], start_date=" ")

    assert http.calls == []


REFUSED_FORMS: list[Any] = [
    pytest.param(
        {A},
        TypeError,
        "account_number must be a string of ASCII letters and digits, or a sequence of them, "
        "not set",
        id="set",
    ),
    pytest.param(
        (number for number in [A]),
        TypeError,
        "account_number must be a string of ASCII letters and digits, or a sequence of them, "
        "not generator",
        id="generator",
    ),
    pytest.param(
        [],
        ValueError,
        "account_number must name at least one account when it is a sequence",
        id="empty-list",
    ),
    pytest.param(
        [A, "9-1"],
        ValueError,
        "account_number[1] must be one or more ASCII letters and digits; the value isn't shown",
        id="malformed-entry",
    ),
]


@pytest.mark.parametrize(("account_number", "error", "message"), REFUSED_FORMS)
def test_a_refused_form_of_account_number_sends_nothing(
    client: Client, http: HttpMock, account_number: object, error: type[Exception], message: str
):
    with pytest.raises(error) as raised:
        client.get_all_stock_orders(account_number=account_number)  # pyright: ignore[reportArgumentType] -- refused input

    assert str(raised.value) == message
    assert http.calls == []


@pytest.mark.parametrize(("account_number", "error", "message"), REFUSED_FORMS)
def test_matching_refuses_a_form_of_account_number_before_the_symbol_is_read(
    client: Client, http: HttpMock, account_number: object, error: type[Exception], message: str
):
    with pytest.raises(error) as raised:
        client.find_stock_orders(account_number=account_number, symbol="GOOGL")  # pyright: ignore[reportArgumentType] -- refused input

    assert str(raised.value) == message
    assert http.calls == []


# Refused after the listing read, before any orders read


@pytest.mark.parametrize(
    ("given", "label"),
    [
        pytest.param([A, UNLISTED], "account_number[1]", id="list-entry"),
        pytest.param(UNLISTED, "account_number", id="bare-number"),
    ],
)
def test_an_unlisted_number_is_refused_by_its_label_after_the_listing_only(
    client: Client, http: HttpMock, given: object, label: str
):
    answer_listing(http, A, B)

    with pytest.raises(ValueError, match=r"isn't one of the accounts") as raised:
        client.get_all_stock_orders(account_number=given)  # pyright: ignore[reportArgumentType] -- the sequence form

    assert str(raised.value) == f"{label} isn't one of the accounts Robinhood lists for this login"
    for number in (A, B, UNLISTED):
        assert number not in str(raised.value)
    assert requests(http) == [LISTING_REQUEST]


def test_matching_reads_the_symbol_then_the_listing_before_refusing_an_unlisted_number(
    client: Client, http: HttpMock
):
    http.get(INSTRUMENTS_URL, query={"symbol": "GOOGL"}, json=googl_page())
    answer_listing(http, A, B)

    with pytest.raises(ValueError, match=r"^account_number isn't one of the accounts"):
        client.find_stock_orders(account_number=UNLISTED, symbol="GOOGL")

    assert requests(http) == [INSTRUMENT_READ, LISTING_REQUEST]


@pytest.mark.parametrize("name", READS)
def test_no_default_marked_among_several_raises_after_the_listing_only(
    client: Client, http: HttpMock, name: str
):
    answer_entries(http, [edited(entry, is_default=False) for entry in listed(A, B)])

    with pytest.raises(DefaultAccountError):
        getattr(client, name)()

    assert requests(http) == [LISTING_REQUEST]


def test_a_malformed_listing_page_raises_with_nothing_else_sent(client: Client, http: HttpMock):
    http.get(selection.ACCOUNTS, query=selection.LISTING_QUERY, json={"results": "synthetic"})

    with pytest.raises(UnexpectedResponseError):
        client.get_all_stock_orders()

    assert requests(http) == [LISTING_REQUEST]


# Every order built is of an account asked for


ELSEWHERE: list[Any] = [
    pytest.param(account_url(B), id="another-listed-account"),
    pytest.param(account_url(UNLISTED), id="an-unlisted-account"),
    pytest.param(f"{account_url(A)}positions/", id="not-an-account-url"),
    pytest.param(None, id="no-account"),
]


@pytest.mark.parametrize("account", ELSEWHERE)
@pytest.mark.parametrize("name", READS)
def test_an_order_of_an_account_not_asked_for_raises_naming_no_account(
    client: Client, http: HttpMock, name: str, account: str | None
):
    answer_listing(http, A, B)
    first, other = recorded(2)
    of_account(other, account)
    answer_orders(http, (A,), first, other)

    with pytest.raises(UnexpectedResponseError) as raised:
        getattr(client, name)()

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("GET", ORDERS_URL, None, other)
    assert str(error) == (
        f"unexpected answer: GET {ORDERS_URL}: an order names no account, or an account"
        f" not asked for; {ANSWER_CLAUSE}"
    )
    assert requests(http) == [LISTING_REQUEST, orders_read(A)]
