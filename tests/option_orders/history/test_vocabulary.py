"""The option-order vocabulary other code calls and the cancel routines, on both drivers.

The vocabulary names are imported from the module that defines them, since the package
re-exports only what another package imports, and the order-id check from ``_orders``, where
the option orders import it.
Every routine runs through the harness's ``run_routine``, so on the ``AsyncClient`` run the
awaiting driver runs it.
"""

import re

import pytest

from greenrobin_stocks import (
    Client,
    OptionOrder,
    RequestRefusedError,
    UnreadableFieldError,
)
from greenrobin_stocks._option_orders._cancels.routines import (
    cancel_one_option_order,
    cancel_open_option_orders,
    list_open_option_orders,
)
from greenrobin_stocks._option_orders._history.vocabulary import (
    OPTION_ORDERS_URL,
    build_option_order,
    read_option_order,
    read_option_orders,
)
from greenrobin_stocks._orders.cancel_all import CancelAllProgress
from greenrobin_stocks._orders.ids import check_order_id
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.option_orders.history import fixtures
from tests.option_orders.history.fixtures import (
    ACCOUNT_2,
    LISTING_REQUEST,
    NON_STRING_IDS,
    ONE_ORDER_URL,
    ORDER_ID,
    REFUSED_IDS,
    account_query,
    all_orders,
    cancel_request,
    cancelled_answer,
    of_account,
    one_order,
    open_order,
    page,
    page_requests,
    register_listing,
    register_two_pages,
    requests,
    two_pages,
)
from tests.support import ANSWER_CLAUSE, order_id_refusal

pytestmark = pytest.mark.unit

BOUNDED = account_query(**{"updated_at[gte]": "2022-11-14T10:13:20Z"})


def test_the_option_orders_url():
    assert OPTION_ORDERS_URL == "https://api.robinhood.com/options/orders/"
    assert OPTION_ORDERS_URL == fixtures.OPTION_ORDERS_URL


# read_option_orders


@pytest.mark.parametrize(
    ("arguments", "query"),
    [
        pytest.param({}, account_query(), id="default-account"),
        pytest.param(
            {"start_date": "2026-03-04"},
            account_query(**{"updated_at[gte]": "2026-03-04"}),
            id="start-date",
        ),
    ],
)
def test_the_list_reads_the_listing_then_every_page_with_the_exact_query(
    client: Client, http: HttpMock, arguments: dict[str, str], query: dict[str, str]
):
    register_listing(http)
    register_two_pages(http, query)

    orders = run_routine(client, read_option_orders(client._state, **arguments))

    assert all(isinstance(order, OptionOrder) for order in orders)
    assert [order.raw for order in orders] == all_orders()
    assert requests(http) == [LISTING_REQUEST, *page_requests(query)]


def test_the_list_reads_each_account_given_with_its_filter(client: Client, http: HttpMock):
    first, second = (of_account(order, ACCOUNT_2) for order in all_orders()[:2])
    query = account_query(ACCOUNT_2, **{"updated_at[gte]": "2026-03-04"})
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=query, json=page(first, second))

    orders = run_routine(
        client,
        read_option_orders(client._state, account_number=(ACCOUNT_2,), start_date="2026-03-04"),
    )

    assert [order.raw for order in orders] == [first, second]
    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, query)]


@pytest.mark.parametrize(
    ("arguments", "error", "message"),
    [
        pytest.param(
            {"account_number": ""},
            ValueError,
            "account_number must be one or more ASCII letters and digits; the value isn't shown",
            id="empty-account",
        ),
        pytest.param(
            {"account_number": 5},
            TypeError,
            "account_number must be a string of ASCII letters and digits, or a sequence of them, "
            "not int",
            id="account-not-str",
        ),
        pytest.param(
            {"start_date": 5},
            TypeError,
            "start_date must be a datetime with a time zone, a datetime.date or a str, not int",
            id="date-not-str",
        ),
        pytest.param(
            {"start_date": ""}, ValueError, "start_date must not be empty or blank", id="empty-date"
        ),
    ],
)
def test_a_refused_filter_raises_naming_it_and_sends_nothing(
    client: Client,
    http: HttpMock,
    arguments: dict[str, object],
    error: type[Exception],
    message: str,
):
    with pytest.raises(error) as raised:
        run_routine(client, read_option_orders(client._state, **arguments))  # pyright: ignore[reportArgumentType]

    assert str(raised.value) == message
    assert http.calls == []


def test_the_list_raises_on_a_failed_page_with_no_list(client: Client, http: HttpMock):
    first, _ = two_pages()
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=first)
    http.get(OPTION_ORDERS_URL, query={"cursor": "synthetic-2"}, status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        run_routine(client, read_option_orders(client._state))

    assert raised.value.status == 500
    assert requests(http) == [LISTING_REQUEST, *page_requests(account_query())]


# read_option_order


def test_one_order_is_read_with_one_get(client: Client, http: HttpMock):
    http.get(ONE_ORDER_URL, query={}, json=one_order())

    order = run_routine(client, read_option_order(client._state, one_order()["id"]))

    assert isinstance(order, OptionOrder)
    assert order.raw == one_order()
    assert requests(http) == [("GET", ONE_ORDER_URL, {})]


@pytest.mark.parametrize("order_id", REFUSED_IDS)
def test_a_refused_order_id_sends_nothing(client: Client, http: HttpMock, order_id: str):
    with pytest.raises(ValueError, match=r"^order_id "):
        run_routine(client, read_option_order(client._state, order_id))

    assert http.calls == []


@pytest.mark.parametrize("order_id", NON_STRING_IDS, ids=["None", "int"])
def test_an_order_id_that_isnt_a_string_sends_nothing(
    client: Client, http: HttpMock, order_id: object
):
    with pytest.raises(TypeError, match=r"^order_id "):
        run_routine(client, read_option_order(client._state, order_id))  # pyright: ignore[reportArgumentType]

    assert http.calls == []


# check_order_id


@pytest.mark.parametrize("order_id", [one_order()["id"], "A-1", ORDER_ID])
def test_an_accepted_order_id_is_returned_as_the_same_object(order_id: str):
    assert check_order_id(order_id) is order_id


@pytest.mark.parametrize("order_id", REFUSED_IDS)
def test_an_order_id_that_could_change_the_path_raises_showing_the_value(order_id: str):
    with pytest.raises(ValueError, match=r"^order_id ") as raised:
        check_order_id(order_id)

    assert str(raised.value) == order_id_refusal(order_id)


@pytest.mark.parametrize(
    ("order_id", "type_name"),
    [(None, "NoneType"), (123, "int"), (b"abc", "bytes")],
    ids=["None", "int", "bytes"],
)
def test_an_order_id_that_isnt_a_string_raises_naming_its_type(order_id: object, type_name: str):
    with pytest.raises(TypeError) as raised:
        check_order_id(order_id)

    assert str(raised.value) == f"order_id must be a str, not {type_name}"


# build_option_order


def test_a_cancel_answer_object_builds():
    payload = cancelled_answer()

    order = build_option_order(payload)

    assert isinstance(order, OptionOrder)
    assert order.state == "cancelled"
    assert order.raw is payload


@pytest.mark.parametrize("payload", [[], "an order"], ids=["list", "str"])
def test_a_payload_that_isnt_an_object_raises_naming_the_model(payload: object):
    with pytest.raises(
        UnreadableFieldError,
        match=rf"^OptionOrder: expected a JSON object; {re.escape(ANSWER_CLAUSE)}$",
    ):
        build_option_order(payload)


# The cancel routines, package-private to _history


def test_the_open_orders_routine_reads_the_bounded_list(client: Client, http: HttpMock):
    order = open_order(0)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=BOUNDED, json=page(order, all_orders()[1]))

    orders = run_routine(client, list_open_option_orders(client._state))

    assert [o.raw for o in orders] == [order]
    assert requests(http) == [LISTING_REQUEST, ("GET", OPTION_ORDERS_URL, BOUNDED)]


def test_the_cancel_routine_posts_once(client: Client, http: HttpMock):
    http.post(f"{OPTION_ORDERS_URL}{ORDER_ID}/cancel/", json={})

    assert run_routine(client, cancel_one_option_order(client._state, ORDER_ID)) is None
    assert requests(http) == [cancel_request(ORDER_ID)]


def test_the_cancel_all_routine_reads_the_whole_history_and_cancels_each_open_order(
    client: Client, http: HttpMock
):
    order = open_order(0)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=page(order))
    http.post(f"{OPTION_ORDERS_URL}{order['id']}/cancel/", json={})

    orders = run_routine(
        client, cancel_open_option_orders(client._state, progress=CancelAllProgress())
    )

    assert [o.raw for o in orders] == [order]
    assert requests(http) == [
        LISTING_REQUEST,
        ("GET", OPTION_ORDERS_URL, account_query()),
        cancel_request(order["id"]),
    ]
