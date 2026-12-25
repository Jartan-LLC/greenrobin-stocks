"""Cancel-all: one read of the whole history, then one cancel per open order, each tried
whatever the others' outcome.
"""

import asyncio
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    CancelAllError,
    Client,
    ConnectionFailedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    StockOrder,
    UnexpectedResponseError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request import install_session_hook
from greenrobin_stocks._sessions.state import SessionState
from greenrobin_stocks._stock_orders._cancels import routines
from tests.conftest import HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew
from tests.sessions import support as sessions
from tests.sessions.renewal_support import refresh_posts
from tests.stock_orders.cancels.support import (
    ACCOUNT,
    FULL_QUERY,
    LISTING_READ,
    ORDERS_URL,
    PAGE_2_URL,
    REFUSAL_BODY,
    UNREADABLE_CLOSED_FIELDS,
    UNREADABLE_FIELDS,
    cancel,
    cancel_answer,
    cancel_url,
    first_page,
    full_read,
    made_open,
    open_order_without_id,
    open_orders,
    orders,
    page,
    page_2_read,
    requests,
    second_page,
    with_value,
)
from tests.stock_orders.history.fixtures import answer_listing
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit


def test_each_open_order_is_cancelled_once_in_read_order_and_returned_as_read(
    client: Client, http: HttpMock
):
    first, second = open_orders(2)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, *orders(3)[2:], second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert type(cancelled) is list
    assert all(isinstance(order, StockOrder) for order in cancelled)
    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"]), cancel(second["id"])]


def test_no_open_order_sends_no_cancel(client: Client, http: HttpMock):
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(*orders(3)))

    assert client.cancel_all_stock_orders() == []

    assert requests(http) == [LISTING_READ, full_read()]


# Only the open orders are read into models: a closed one the model can't read doesn't stop
# the run; an open one is counted, not cancelled, and reported once the rest are cancelled


@pytest.mark.parametrize(("field", "value"), UNREADABLE_CLOSED_FIELDS)
def test_a_closed_order_the_model_cant_read_doesnt_stop_the_run(
    client: Client, http: HttpMock, field: str, value: object
):
    first, second = open_orders(2)
    closed = with_value(orders(3)[2], field, value)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, closed, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"]), cancel(second["id"])]


def test_an_order_whose_cancel_is_empty_counts_as_closed_and_isnt_read(
    client: Client, http: HttpMock
):
    (first,) = open_orders(1)
    closed = with_value(with_value(orders(2)[1], "cancel", ""), "quantity", ["synthetic"])
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, closed))
    http.post(cancel_url(first["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.raw for order in cancelled] == [first]
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"])]


def assert_uncancelled(error: CancelAllError, records: list[object]) -> None:
    """``error`` counts ``records`` as not cancelled, by a cause from the read that holds them."""
    assert error.uncancelled == len(records)
    cause = error.__cause__
    assert type(cause) is UnexpectedResponseError
    assert (cause.method, cause.url, cause.status, cause.body) == ("GET", ORDERS_URL, None, records)


@pytest.mark.parametrize(("field", "value"), UNREADABLE_FIELDS)
def test_an_open_order_the_model_cant_read_is_counted_once_the_rest_are_cancelled(
    client: Client, http: HttpMock, field: str, value: object
):
    one = first_page()
    first = made_open(one["results"][0])
    two = second_page()
    unreadable = with_value(made_open(two["results"][0]), field, value)
    second = made_open(two["results"][1])
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=one)
    http.get(PAGE_2_URL, json=two)
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    error = raised.value
    assert (error.cancelled_ids, error.failed_ids) == ((first["id"], second["id"]), ())
    assert_uncancelled(error, [unreadable])
    assert str(error) == (
        f"cancel-all failed: GET {ORDERS_URL}: 1 open order with an id or record that can't be"
        " read wasn't cancelled: cancel it in the Robinhood app"
    )
    assert requests(http) == [
        LISTING_READ,
        full_read(),
        page_2_read(),
        cancel(first["id"]),
        cancel(second["id"]),
    ]


@pytest.mark.parametrize(
    "item",
    [
        pytest.param("synthetic", id="not-an-object"),
        pytest.param(with_value(orders(1)[0], "cancel", 5), id="cancel-not-a-string"),
    ],
)
def test_an_item_not_known_to_be_closed_is_counted_as_unreadable_not_skipped(
    client: Client, http: HttpMock, item: object
):
    # Only an object whose cancel is absent, null or "" is skipped as closed; skipping anything
    # else could leave an open order working unseen and unreported.
    (first,) = open_orders(1)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json={"next": None, "results": [first, item]})
    http.post(cancel_url(first["id"]), json=cancel_answer())

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    assert raised.value.cancelled_ids == (first["id"],)
    assert_uncancelled(raised.value, [item])
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"])]


def test_an_open_order_whose_ref_id_isnt_a_uuid_is_cancelled(client: Client, http: HttpMock):
    first, second = open_orders(2)
    with_value(first, "ref_id", "synthetic-ref")
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.ref_id for order in cancelled] == ["synthetic-ref", second["ref_id"]]
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"]), cancel(second["id"])]


FAILURES: list[Any] = [
    pytest.param({"status": 400, "json": REFUSAL_BODY}, RequestRefusedError, id="400"),
    pytest.param({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError, id="500"),
    pytest.param({"body": "<html>"}, UnexpectedResponseError, id="not-json"),
    pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
    pytest.param({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, id="connect"),
]
# The request path names a URL with every id segment redacted.
REDACTED_CANCEL_URL = f"{ORDERS_URL}{{id}}/cancel/"


# A failed cancel doesn't stop the rest; CancelAllError names both lists


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_a_failed_cancel_is_named_after_every_cancel_is_sent(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    first, second, third = open_orders(3)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, third))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), **reply)
    http.post(cancel_url(third["id"]), json=cancel_answer())

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    assert (raised.value.cancelled_ids, raised.value.failed_ids) == (
        (first["id"], third["id"]),
        (second["id"],),
    )
    assert type(raised.value.__cause__) is error
    assert requests(http) == [
        LISTING_READ,
        full_read(),
        cancel(first["id"]),
        cancel(second["id"]),
        cancel(third["id"]),
    ]


def test_an_order_filled_between_the_read_and_its_cancel_is_named_failed(
    client: Client, http: HttpMock
):
    # Robinhood refuses the cancel of an order that filled after the open orders were read.
    first, second, third = open_orders(3)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, third))
    http.post(cancel_url(first["id"]), status=400, json=REFUSAL_BODY)
    http.post(cancel_url(second["id"]), json=cancel_answer())
    http.post(cancel_url(third["id"]))

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    error = raised.value
    assert isinstance(error, RequestFailedError)
    assert not isinstance(error, RequestRefusedError)
    assert (error.cancelled_ids, error.failed_ids) == ((second["id"], third["id"]), (first["id"],))
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        400,
        REFUSAL_BODY,
    )
    assert str(error) == (
        f"cancel-all failed: POST {REDACTED_CANCEL_URL}, status 400: "
        "1 of 3 cancels failed, the first with RequestRefusedError"
    )
    for order in (first, second, third):
        assert order["id"] not in str(error)
    assert requests(http) == [
        LISTING_READ,
        full_read(),
        cancel(first["id"]),
        cancel(second["id"]),
        cancel(third["id"]),
    ]


def test_the_first_of_several_failed_cancels_is_the_cause(client: Client, http: HttpMock):
    first, second, third = open_orders(3)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, third))
    http.post(cancel_url(first["id"]), body=httpx2.ReadTimeout("synthetic"))
    http.post(cancel_url(second["id"]), status=400, json=REFUSAL_BODY)
    http.post(cancel_url(third["id"]), json=cancel_answer())

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    error = raised.value
    assert (error.cancelled_ids, error.failed_ids) == ((third["id"],), (first["id"], second["id"]))
    assert type(error.__cause__) is RequestTimeoutError
    assert (error.status, error.body) == (None, None)
    assert str(error).endswith("2 of 3 cancels failed, the first with RequestTimeoutError")
    assert requests(http) == [
        LISTING_READ,
        full_read(),
        cancel(first["id"]),
        cancel(second["id"]),
        cancel(third["id"]),
    ]


class UnmappedError(Exception):
    """An exception the request path doesn't turn into a ``RequestFailedError``."""


def test_an_error_that_isnt_a_request_failure_stops_the_run_at_once(client: Client, http: HttpMock):
    first, second, third = open_orders(3)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, third))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), body=UnmappedError("synthetic"))
    http.post(cancel_url(third["id"]), json=cancel_answer())

    with pytest.raises(UnmappedError):
        client.cancel_all_stock_orders()

    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"]), cancel(second["id"])]


def test_an_error_that_stops_the_run_notes_how_many_orders_had_each_outcome(
    client: Client, http: HttpMock
):
    cancelled, failed, stopped, untried, last = open_orders(5)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(cancelled, failed, stopped, untried, last))
    http.post(cancel_url(cancelled["id"]), json=cancel_answer())
    http.post(cancel_url(failed["id"]), status=400, json=REFUSAL_BODY)
    http.post(cancel_url(stopped["id"]), body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        client.cancel_all_stock_orders()

    assert raised.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 1. Failed: 1. Not attempted: 2."
        " Run cancel_all_stock_orders again with the same account_number to cancel the rest,"
        " or read get_all_stock_orders with the same account_number for the orders that still"
        " have a cancel URL."
        " That read raises UnreadableFieldError if any order in the account's history can't be"
        " read, and running cancel_all_stock_orders again still works then."
    ]


def test_an_error_on_the_first_cancel_notes_none_cancelled(client: Client, http: HttpMock):
    first, second = open_orders(2)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        client.cancel_all_stock_orders()

    assert raised.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 0. Failed: 0. Not attempted: 1."
        " Run cancel_all_stock_orders again with the same account_number to cancel the rest,"
        " or read get_all_stock_orders with the same account_number for the orders that still"
        " have a cancel URL."
        " That read raises UnreadableFieldError if any order in the account's history can't be"
        " read, and running cancel_all_stock_orders again still works then."
    ]


# A 401 to a cancel gets one resend once the session is renewed, as the one-order cancel's


def test_a_cancel_answered_401_is_resent_once_and_the_run_goes_on(client: Client, http: HttpMock):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    first, second = open_orders(2)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), status=401, json={"detail": "synthetic"})
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [
        LISTING_READ,
        full_read(),
        cancel(first["id"]),
        cancel(first["id"]),
        cancel(second["id"]),
    ]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert http.calls[3].request.headers["Authorization"] == RENEWED_AUTHORIZATION


def test_a_cancel_answered_401_twice_is_named_failed_after_two_posts(
    client: Client, http: HttpMock
):
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))
    first, second = open_orders(2)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), status=401, json={"detail": "synthetic"})
    http.post(cancel_url(first["id"]), status=401, json={"detail": "synthetic"})
    http.post(cancel_url(first["id"]), json=cancel_answer())  # answers only a third POST
    http.post(cancel_url(second["id"]), json=cancel_answer())

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    assert (raised.value.cancelled_ids, raised.value.failed_ids) == (
        (second["id"],),
        (first["id"],),
    )
    assert raised.value.status == 401
    assert requests(http) == [
        LISTING_READ,
        full_read(),
        cancel(first["id"]),
        cancel(first["id"]),
        cancel(second["id"]),
    ]


# A refresh answered 429 holds the session's renewals off: the later cancels are refused
# before sending, and every cancel fails


def test_a_refresh_answered_429_is_sent_once_and_every_cancel_fails(
    harness_run: HarnessRun, logged_out_client: Client, http: HttpMock
):
    # GIVEN a client logged in from a stored session, its token inside its lifetime
    settings = harness_run.client._state.get(SessionState).settings
    record = sessions.saved_record(issued_at=harness_run.clock.now(), expires_in=3600)
    sessions.write_session_file(settings.session_file, record)
    sessions.accept_check(http)
    logged_out_client.login()
    http.reset()
    # AND three open orders whose cancels are answered 401, and a refresh answered 429
    first, second, third = open_orders(3)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, third))
    for order in (first, second, third):
        http.post(cancel_url(order["id"]), status=401, json={"detail": "synthetic"})
    http.post(
        sessions.TOKEN_URL, status=429, headers={"Retry-After": "30"}, json={"detail": "later"}
    )

    # WHEN every open order is cancelled
    with pytest.raises(CancelAllError) as raised:
        logged_out_client.cancel_all_stock_orders()

    # THEN the first cancel's renewal sent the one refresh, and each later one was held off
    assert len(refresh_posts(http.calls)) == 1
    error = raised.value
    assert (error.cancelled_ids, error.failed_ids) == ((), (first["id"], second["id"], third["id"]))
    assert type(error.__cause__) is RetryLaterError
    assert [request for request in requests(http) if request[1] != sessions.TOKEN_URL] == [
        LISTING_READ,
        full_read(),
        cancel(first["id"]),
    ]


def interrupting(
    http: HttpMock, interrupt: BaseException
) -> Callable[[ClientState], Routine[None]]:
    """A pre-request call that raises ``interrupt`` once the reads and the first cancel are sent."""

    def call(state: ClientState) -> Routine[None]:
        if len(http.calls) == 3:  # the listing, the orders read and the first cancel
            raise interrupt
        yield from ()

    return call


def test_an_interrupt_raised_inside_the_routine_stops_the_run_with_the_counting_note(
    client: Client, http: HttpMock, harness_run: HarnessRun
):
    # The interrupt is raised inside the routine, before the second cancel is sent, where the
    # run's handler sees it and lets it pass to the method's guard, which adds the note.
    interrupt = KeyboardInterrupt() if harness_run.kind == "Client" else asyncio.CancelledError()
    install_session_hook(client._state, RecordingHook(http, before=interrupting(http, interrupt)))
    first, second = open_orders(2)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    with pytest.raises(type(interrupt)) as raised:
        client.cancel_all_stock_orders()

    assert raised.value is interrupt
    assert raised.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 1. Failed: 0. Not attempted: 0."
        " Run cancel_all_stock_orders again with the same account_number to cancel the rest,"
        " or read get_all_stock_orders with the same account_number for the orders that still"
        " have a cancel URL."
        " That read raises UnreadableFieldError if any order in the account's history can't be"
        " read, and running cancel_all_stock_orders again still works then."
    ]
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"])]


def test_every_cancel_failed_names_none_cancelled(client: Client, http: HttpMock):
    first, second = open_orders(2)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), status=400, json=REFUSAL_BODY)
    http.post(cancel_url(second["id"]), status=400, json=REFUSAL_BODY)

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    assert (raised.value.cancelled_ids, raised.value.failed_ids) == (
        (),
        (first["id"], second["id"]),
    )


def test_a_cancel_answered_with_its_order_counts_as_cancelled(client: Client, http: HttpMock):
    first, second = open_orders(2)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), json=dict(first, state="cancelled"))
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"]), cancel(second["id"])]


def without_id(order: dict[str, Any]) -> dict[str, Any]:
    """``order`` with its ``id`` removed."""
    del order["id"]
    return order


def with_unreadable_quantity(order: dict[str, Any]) -> dict[str, Any]:
    """``order`` with a ``quantity`` no decimal field reads."""
    order["quantity"] = ["synthetic"]
    return order


# Each is a success reply that holds no order with an id, and isn't one that signals an
# accepted cancel: no body, or {}.
UNREADABLE_REPLIES = [
    pytest.param(with_unreadable_quantity(open_orders(2)[1]), id="unreadable-field"),
    pytest.param([], id="list"),
    pytest.param("synthetic", id="string"),
    pytest.param({"detail": "synthetic"}, id="object-without-id"),
    pytest.param(without_id(open_orders(2)[1]), id="order-without-id"),
]


@pytest.mark.parametrize("reply", UNREADABLE_REPLIES)
def test_a_cancel_whose_reply_holds_no_order_with_an_id_is_named_failed(
    client: Client, http: HttpMock, reply: object
):
    first, second, third = open_orders(3)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, third))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=reply)
    http.post(cancel_url(third["id"]))

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    error = raised.value
    assert (error.cancelled_ids, error.failed_ids) == ((first["id"], third["id"]), (second["id"],))
    cause = error.__cause__
    assert type(cause) is UnexpectedResponseError
    assert (cause.method, cause.url, cause.status, cause.body) == (
        "POST",
        REDACTED_CANCEL_URL,
        200,
        reply,
    )
    assert str(cause).endswith(
        "; the cancel may have been accepted, so read the order back before cancelling it again; "
        f"{ANSWER_CLAUSE}"
    )
    assert requests(http) == [
        LISTING_READ,
        full_read(),
        cancel(first["id"]),
        cancel(second["id"]),
        cancel(third["id"]),
    ]


def test_a_failed_read_raises_and_sends_no_cancel(client: Client, http: HttpMock):
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client.cancel_all_stock_orders()

    assert raised.value.status == 500
    assert requests(http) == [LISTING_READ, full_read()]


def test_an_open_order_without_id_is_counted_once_the_rest_are_cancelled(
    client: Client, http: HttpMock
):
    # An order with no id can't be named in a cancel; it is listed after the first open order
    # so a run refusing at it would already have cancelled nothing.
    first, second = open_orders(2)
    without_id = open_order_without_id()
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, without_id, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    error = raised.value
    assert (error.cancelled_ids, error.failed_ids) == ((first["id"], second["id"]), ())
    assert_uncancelled(error, [without_id])
    assert str(error) == (
        f"cancel-all failed: GET {ORDERS_URL}: 1 open order with an id or record that can't be"
        " read wasn't cancelled: cancel it in the Robinhood app"
    )
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"]), cancel(second["id"])]


def test_open_orders_it_cant_cancel_are_added_to_a_failed_cancels_error(
    client: Client, http: HttpMock
):
    first, second = open_orders(2)
    without_id = open_order_without_id()
    unreadable = with_value(made_open(orders(4)[3]), "quantity", ["synthetic"])
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, without_id, second, unreadable))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), status=400, json=REFUSAL_BODY)

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    error = raised.value
    assert (error.cancelled_ids, error.failed_ids) == ((first["id"],), (second["id"],))
    assert error.uncancelled == 2
    assert type(error.__cause__) is RequestRefusedError
    assert (error.method, error.url, error.status) == ("POST", REDACTED_CANCEL_URL, 400)
    assert str(error) == (
        f"cancel-all failed: POST {REDACTED_CANCEL_URL}, status 400: "
        "1 of 2 cancels failed, the first with RequestRefusedError; 2 open orders with an id"
        " or record that can't be read weren't cancelled: cancel them in the Robinhood app"
    )
    for order in (first, second, unreadable):
        assert order["id"] not in str(error)
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"]), cancel(second["id"])]


def test_only_open_orders_it_cant_cancel_send_no_cancel_and_are_counted(
    client: Client, http: HttpMock
):
    without_id = open_order_without_id()
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(*orders(2), without_id))

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    assert (raised.value.cancelled_ids, raised.value.failed_ids) == ((), ())
    assert_uncancelled(raised.value, [without_id])
    assert requests(http) == [LISTING_READ, full_read()]


def test_an_order_it_cant_cancel_listed_twice_is_counted_once(client: Client, http: HttpMock):
    (first,) = open_orders(1)
    without_id = open_order_without_id()
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(without_id, first, dict(without_id)))
    http.post(cancel_url(first["id"]), json=cancel_answer())

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    assert_uncancelled(raised.value, [without_id])
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"])]


def test_an_error_that_stops_the_run_notes_the_open_orders_it_couldnt_cancel(
    client: Client, http: HttpMock
):
    first, second = open_orders(2)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, open_order_without_id(), second))
    http.post(cancel_url(first["id"]), body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        client.cancel_all_stock_orders()

    assert raised.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 0. Failed: 0. Not attempted: 1."
        " Run cancel_all_stock_orders again with the same account_number to cancel the rest,"
        " or read get_all_stock_orders with the same account_number for the orders that still"
        " have a cancel URL."
        " That read raises UnreadableFieldError if any order in the account's history can't be"
        " read, and running cancel_all_stock_orders again still works then."
        " 1 open order with an id or record that can't be read wasn't cancelled:"
        " cancel it in the Robinhood app."
    ]


def test_an_order_listed_twice_is_cancelled_and_returned_once(client: Client, http: HttpMock):
    first, second = open_orders(2)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, dict(first)))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"]), cancel(second["id"])]


def test_an_order_listed_twice_is_named_once_when_its_cancel_fails(client: Client, http: HttpMock):
    first, second = open_orders(2)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, dict(first)))
    http.post(cancel_url(first["id"]), status=400, json=REFUSAL_BODY)
    http.post(cancel_url(second["id"]), json=cancel_answer())

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    assert (raised.value.cancelled_ids, raised.value.failed_ids) == (
        (second["id"],),
        (first["id"],),
    )
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"]), cancel(second["id"])]


def test_an_open_order_id_the_order_id_check_refuses_is_counted_the_rest_are_cancelled(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    # The model reads only a UUID as an id; this case gives an order an id the model would
    # refuse, so the run's own check is what keeps it out of a cancel's path.
    build = routines.build_stock_order
    built: list[StockOrder] = []

    def build_with_an_unsafe_id(payload: object) -> StockOrder:
        order = build(payload)
        built.append(order)
        if len(built) == 2:
            object.__setattr__(order, "id", "%2e%2e")
        return order

    monkeypatch.setattr(routines, "build_stock_order", build_with_an_unsafe_id)
    first, second, third = open_orders(3)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, third))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(third["id"]), json=cancel_answer())

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    error = raised.value
    assert (error.cancelled_ids, error.failed_ids) == ((first["id"], third["id"]), ())
    assert_uncancelled(error, [second])
    assert requests(http) == [LISTING_READ, full_read(), cancel(first["id"]), cancel(third["id"])]


# With an account_number, every open order read must name that account before any cancel

OTHER_ACCOUNT = "900000002"
ACCOUNT_URL = f"https://api.robinhood.com/accounts/{ACCOUNT}/"


def in_account(order: dict[str, Any], account: str | None) -> dict[str, Any]:
    """``order`` with its ``account`` URL set to ``account``."""
    order["account"] = account
    return order


def test_open_orders_in_the_account_given_are_cancelled(client: Client, http: HttpMock):
    first, second = (in_account(order, ACCOUNT_URL) for order in open_orders(2))
    query = {"account_numbers": ACCOUNT}
    answer_listing(http)
    http.get(ORDERS_URL, query=query, json=page(first, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders(account_number=ACCOUNT)

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [
        LISTING_READ,
        full_read(query),
        cancel(first["id"]),
        cancel(second["id"]),
    ]


ELSEWHERE: list[Any] = [
    pytest.param(f"https://api.robinhood.com/accounts/{OTHER_ACCOUNT}/", id="another-account"),
    pytest.param(f"https://api.robinhood.com/accounts/{ACCOUNT}1/", id="a-longer-number"),
    pytest.param(f"{ACCOUNT_URL}positions/", id="not-an-account-url"),
    pytest.param(None, id="no-account"),
]


@pytest.mark.parametrize("account", ELSEWHERE)
def test_an_open_order_outside_the_account_given_refuses_the_run_before_any_cancel(
    client: Client, http: HttpMock, account: str | None
):
    # Robinhood is asked for one account's orders; were it to ignore the filter, the run
    # would cancel another account's orders. The order in the account given comes first,
    # so a check made only as each order is cancelled would already have cancelled it.
    first, second = open_orders(2)
    in_account(first, ACCOUNT_URL)
    in_account(second, account)
    query = {"account_numbers": ACCOUNT}
    answer_listing(http)
    http.get(ORDERS_URL, query=query, json=page(first, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_stock_orders(account_number=ACCOUNT)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("GET", ORDERS_URL, None, second)
    assert str(error) == (
        f"unexpected answer: GET {ORDERS_URL}: an open order is of an account not asked for,"
        f" or names none; no order was cancelled; {ANSWER_CLAUSE}"
    )
    assert requests(http) == [LISTING_READ, full_read(query)]


@pytest.mark.parametrize("account", ELSEWHERE)
def test_an_order_with_no_id_outside_the_account_given_refuses_the_run(
    client: Client, http: HttpMock, account: str | None
):
    # An order with no id is still read, so its account is checked too: one in another
    # account shows the filter was ignored, whatever else the run would cancel.
    (first,) = open_orders(1)
    in_account(first, ACCOUNT_URL)
    without_id = in_account(open_order_without_id(), account)
    query = {"account_numbers": ACCOUNT}
    answer_listing(http)
    http.get(ORDERS_URL, query=query, json=page(first, without_id))
    http.post(cancel_url(first["id"]), json=cancel_answer())

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_stock_orders(account_number=ACCOUNT)

    assert type(raised.value) is UnexpectedResponseError
    assert raised.value.body == without_id
    assert requests(http) == [LISTING_READ, full_read(query)]


def test_an_order_outside_the_account_refuses_the_run_beside_one_it_cant_read(
    client: Client, http: HttpMock
):
    first, second = (in_account(order, ACCOUNT_URL) for order in open_orders(2))
    unreadable = with_value(in_account(made_open(orders(4)[3]), ACCOUNT_URL), "quantity", [1])
    elsewhere = in_account(made_open(orders(5)[4]), f"{ACCOUNT_URL[:-1]}1/")
    query = {"account_numbers": ACCOUNT}
    answer_listing(http)
    http.get(ORDERS_URL, query=query, json=page(first, unreadable, second, elsewhere))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_stock_orders(account_number=ACCOUNT)

    assert type(raised.value) is UnexpectedResponseError
    assert raised.value.body == elsewhere
    assert requests(http) == [LISTING_READ, full_read(query)]
