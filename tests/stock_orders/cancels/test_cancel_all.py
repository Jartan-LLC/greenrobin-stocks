"""Cancel-all: one read of the whole history, then one cancel per open order, each tried whatever the others' outcome."""

import asyncio
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    CancelAllError,
    Client,
    ConnectionFailedError,
    IncompleteResponseError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    StockOrder,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._request import install_session_hook
from greenrobin_stocks._stock_orders._cancels import routines
from tests.conftest import HttpMock
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew
from tests.stock_orders.cancels.support import (
    ACCOUNT,
    FULL_QUERY,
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

pytestmark = pytest.mark.unit


def test_each_open_order_is_cancelled_once_in_read_order_and_returned_as_read(
    client: Client, http: HttpMock
):
    first, second = open_orders(2)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, *orders(3)[2:], second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert type(cancelled) is list
    assert all(isinstance(order, StockOrder) for order in cancelled)
    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [full_read(), cancel(first["id"]), cancel(second["id"])]


def test_no_open_order_sends_no_cancel(client: Client, http: HttpMock):
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(*orders(3)))

    assert client.cancel_all_stock_orders() == []

    assert requests(http) == [full_read()]


# Only the open orders are read into models: a closed one the model can't read doesn't stop
# the run, an open one does, before any cancel


@pytest.mark.parametrize(("field", "value"), UNREADABLE_CLOSED_FIELDS)
def test_a_closed_order_the_model_cant_read_doesnt_stop_the_run(
    client: Client, http: HttpMock, field: str, value: object
):
    first, second = open_orders(2)
    closed = with_value(orders(3)[2], field, value)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, closed, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [full_read(), cancel(first["id"]), cancel(second["id"])]


def test_an_order_whose_cancel_is_empty_counts_as_closed_and_isnt_read(
    client: Client, http: HttpMock
):
    (first,) = open_orders(1)
    closed = with_value(with_value(orders(2)[1], "cancel", ""), "quantity", ["synthetic"])
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, closed))
    http.post(cancel_url(first["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.raw for order in cancelled] == [first]
    assert requests(http) == [full_read(), cancel(first["id"])]


@pytest.mark.parametrize(("field", "value"), UNREADABLE_FIELDS)
def test_an_open_order_the_model_cant_read_raises_after_every_page_and_before_any_cancel(
    client: Client, http: HttpMock, field: str, value: object
):
    one = first_page()
    made_open(one["results"][0])
    two = second_page()
    with_value(made_open(two["results"][0]), field, value)
    http.get(ORDERS_URL, query=FULL_QUERY, json=one)
    http.get(PAGE_2_URL, json=two)
    http.post(cancel_url(one["results"][0]["id"]), json=cancel_answer())

    with pytest.raises(UnreadableFieldError) as raised:
        client.cancel_all_stock_orders()

    assert str(raised.value).startswith(f"StockOrder.{field}:")
    assert requests(http) == [full_read(), page_2_read()]


@pytest.mark.parametrize(
    "item",
    [
        pytest.param("synthetic", id="not-an-object"),
        pytest.param(with_value(orders(1)[0], "cancel", 5), id="cancel-not-a-string"),
    ],
)
def test_an_item_not_known_to_be_closed_is_read_and_refused_before_any_cancel(
    client: Client, http: HttpMock, item: object
):
    # Only an object whose cancel is absent, null or "" is skipped as closed; skipping anything
    # else could leave an open order working unseen.
    (first,) = open_orders(1)
    http.get(ORDERS_URL, query=FULL_QUERY, json={"next": None, "results": [first, item]})
    http.post(cancel_url(first["id"]), json=cancel_answer())

    with pytest.raises(UnreadableFieldError):
        client.cancel_all_stock_orders()

    assert requests(http) == [full_read()]


def test_an_open_order_whose_ref_id_isnt_a_uuid_is_cancelled(client: Client, http: HttpMock):
    first, second = open_orders(2)
    with_value(first, "ref_id", "synthetic-ref")
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.ref_id for order in cancelled] == ["synthetic-ref", second["ref_id"]]
    assert requests(http) == [full_read(), cancel(first["id"]), cancel(second["id"])]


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
        f"Cancel-all failed: POST {REDACTED_CANCEL_URL}, status 400: "
        "1 of 3 cancels failed, the first with RequestRefusedError"
    )
    for order in (first, second, third):
        assert order["id"] not in str(error)
    assert requests(http) == [
        full_read(),
        cancel(first["id"]),
        cancel(second["id"]),
        cancel(third["id"]),
    ]


def test_the_first_of_several_failed_cancels_is_the_cause(client: Client, http: HttpMock):
    first, second, third = open_orders(3)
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
        full_read(),
        cancel(first["id"]),
        cancel(second["id"]),
        cancel(third["id"]),
    ]


class UnmappedError(Exception):
    """An exception the request path doesn't turn into a ``RequestFailedError``."""


def test_an_error_that_isnt_a_request_failure_stops_the_run_at_once(client: Client, http: HttpMock):
    first, second, third = open_orders(3)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, third))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), body=UnmappedError("synthetic"))
    http.post(cancel_url(third["id"]), json=cancel_answer())

    with pytest.raises(UnmappedError):
        client.cancel_all_stock_orders()

    assert requests(http) == [full_read(), cancel(first["id"]), cancel(second["id"])]


def test_an_error_that_stops_the_run_notes_how_many_orders_had_each_outcome(
    client: Client, http: HttpMock
):
    cancelled, failed, stopped, untried, last = open_orders(5)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(cancelled, failed, stopped, untried, last))
    http.post(cancel_url(cancelled["id"]), json=cancel_answer())
    http.post(cancel_url(failed["id"]), status=400, json=REFUSAL_BODY)
    http.post(cancel_url(stopped["id"]), body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        client.cancel_all_stock_orders()

    assert raised.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 1. Failed: 1. Not attempted: 2."
        " Read the open orders (get_all_open_stock_orders) to see which still stand."
    ]


def test_an_error_on_the_first_cancel_notes_none_cancelled(client: Client, http: HttpMock):
    first, second = open_orders(2)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        client.cancel_all_stock_orders()

    assert raised.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 0. Failed: 0. Not attempted: 1."
        " Read the open orders (get_all_open_stock_orders) to see which still stand."
    ]


# A 401 to a cancel gets one resend once the session is renewed, as the one-order cancel's


def test_a_cancel_answered_401_is_resent_once_and_the_run_goes_on(client: Client, http: HttpMock):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    first, second = open_orders(2)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), status=401, json={"detail": "synthetic"})
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [
        full_read(),
        cancel(first["id"]),
        cancel(first["id"]),
        cancel(second["id"]),
    ]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert http.calls[2].request.headers["Authorization"] == RENEWED_AUTHORIZATION


def test_a_cancel_answered_401_twice_is_named_failed_after_two_posts(
    client: Client, http: HttpMock
):
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))
    first, second = open_orders(2)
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
        full_read(),
        cancel(first["id"]),
        cancel(first["id"]),
        cancel(second["id"]),
    ]


def interrupting(
    http: HttpMock, interrupt: BaseException
) -> Callable[[ClientState], Routine[None]]:
    """A pre-request call that raises ``interrupt`` once the read and the first cancel are sent."""

    def call(state: ClientState) -> Routine[None]:
        if len(http.calls) == 2:  # the read and the first cancel
            raise interrupt
        yield from ()

    return call


def test_an_interrupt_during_a_cancel_stops_the_run_with_no_note(
    client: Client, http: HttpMock, harness_run: HarnessRun
):
    # The interrupt is raised inside the routine, before the second cancel is sent, where
    # cancel-all's handler would see it: one raised while a request is out closes the
    # routine instead.
    interrupt = KeyboardInterrupt() if harness_run.kind == "Client" else asyncio.CancelledError()
    install_session_hook(client._state, RecordingHook(http, before=interrupting(http, interrupt)))
    first, second = open_orders(2)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    with pytest.raises(type(interrupt)) as raised:
        client.cancel_all_stock_orders()

    assert raised.value is interrupt
    assert not hasattr(raised.value, "__notes__")
    assert requests(http) == [full_read(), cancel(first["id"])]


def test_every_cancel_failed_names_none_cancelled(client: Client, http: HttpMock):
    first, second = open_orders(2)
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
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), json=dict(first, state="cancelled"))
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [full_read(), cancel(first["id"]), cancel(second["id"])]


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
    assert str(cause).endswith("; the cancel may have been accepted")
    assert requests(http) == [
        full_read(),
        cancel(first["id"]),
        cancel(second["id"]),
        cancel(third["id"]),
    ]


def test_a_failed_read_raises_and_sends_no_cancel(client: Client, http: HttpMock):
    http.get(ORDERS_URL, query=FULL_QUERY, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client.cancel_all_stock_orders()

    assert raised.value.status == 500
    assert requests(http) == [full_read()]


def test_an_open_order_without_id_refuses_the_whole_run_before_any_cancel(
    client: Client, http: HttpMock
):
    (with_id,) = open_orders(1)
    without_id = open_order_without_id()
    query = {"account_numbers": ACCOUNT}
    http.get(ORDERS_URL, query=query, json=page(with_id, without_id))
    http.post(cancel_url(with_id["id"]), json=cancel_answer())

    with pytest.raises(IncompleteResponseError) as raised:
        client.cancel_all_stock_orders(account_number=ACCOUNT)

    assert raised.value.field == "id"
    assert raised.value.subject == ORDERS_URL
    assert requests(http) == [full_read(query)]
    message = str(raised.value)
    assert with_id["id"] not in message
    assert ACCOUNT not in message
    assert with_id["account"] not in message


def test_an_order_listed_twice_is_cancelled_and_returned_once(client: Client, http: HttpMock):
    first, second = open_orders(2)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, dict(first)))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [full_read(), cancel(first["id"]), cancel(second["id"])]


def test_an_order_listed_twice_is_named_once_when_its_cancel_fails(client: Client, http: HttpMock):
    first, second = open_orders(2)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, dict(first)))
    http.post(cancel_url(first["id"]), status=400, json=REFUSAL_BODY)
    http.post(cancel_url(second["id"]), json=cancel_answer())

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_stock_orders()

    assert (raised.value.cancelled_ids, raised.value.failed_ids) == (
        (second["id"],),
        (first["id"],),
    )
    assert requests(http) == [full_read(), cancel(first["id"]), cancel(second["id"])]


def test_an_open_order_id_the_order_id_check_refuses_stops_the_run_before_any_cancel(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    # The model reads only a UUID as an id; this case gives an order an id the model would
    # refuse, so the run's own check is what refuses it.
    read = routines.read_open_orders

    def read_with_an_unsafe_id(
        state: ClientState, *, account_number: str | None, start_date: str | None = None
    ) -> Routine[list[StockOrder]]:
        found = yield from read(state, account_number=account_number, start_date=start_date)
        object.__setattr__(found[1], "id", "%2e%2e")
        return found

    monkeypatch.setattr(routines, "read_open_orders", read_with_an_unsafe_id)
    first, second = open_orders(2)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())

    with pytest.raises(ValueError, match="order_id must be one or more ASCII letters"):
        client.cancel_all_stock_orders()

    assert requests(http) == [full_read()]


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
    http.get(ORDERS_URL, query=query, json=page(first, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders(account_number=ACCOUNT)

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [full_read(query), cancel(first["id"]), cancel(second["id"])]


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
    http.get(ORDERS_URL, query=query, json=page(first, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    with pytest.raises(UnexpectedResponseError) as raised:
        client.cancel_all_stock_orders(account_number=ACCOUNT)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("GET", ORDERS_URL, None, second)
    assert str(error) == (
        f"Unexpected answer: GET {ORDERS_URL}: an open order isn't in the account asked for;"
        " no order was cancelled"
    )
    assert requests(http) == [full_read(query)]


def test_with_no_account_given_open_orders_of_every_account_are_cancelled(
    client: Client, http: HttpMock
):
    first, second = open_orders(2)
    in_account(first, ACCOUNT_URL)
    in_account(second, f"https://api.robinhood.com/accounts/{OTHER_ACCOUNT}/")
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second))
    http.post(cancel_url(first["id"]), json=cancel_answer())
    http.post(cancel_url(second["id"]), json=cancel_answer())

    cancelled = client.cancel_all_stock_orders()

    assert [order.raw for order in cancelled] == [first, second]
    assert requests(http) == [full_read(), cancel(first["id"]), cancel(second["id"])]
