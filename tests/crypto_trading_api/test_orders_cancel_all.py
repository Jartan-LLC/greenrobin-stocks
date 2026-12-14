"""Cancel-all on both clients.

The account is read once, for its number; then the open orders, every page of v2's list on
that account; then each one the call can read and name is cancelled once, in the order read,
whatever the others' outcome. A failed cancel, or an open order with no usable id or that
can't be read, raises ``CancelAllError`` after the last cancel. Any other exception from a
cancel stops the run and is raised again with a note counting the orders cancelled, failed
and not attempted, naming no order id; so does a 401 to a cancel, which
``test_orders_failures.py`` covers with the other 401s.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    CancelAllError,
    Client,
    ConnectionFailedError,
    CryptoApiOrder,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    ACCOUNT_READ,
    ENDED_STATES,
    NOT_TEXT,
    ON_ACCOUNT,
    ORDER_ID,
    ORDERS,
    ORDERS_URL,
    UNREADABLE_FIELDS,
    UNREADABLE_OPEN,
    assert_signed_request,
    keyed,
    methods_sent,
    on_account,
    order,
    page,
    serve_account,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

PAGE_2 = f"{on_account(ORDERS_URL)}&cursor=synthetic-c2"
# The reads every run sends first: the account, then the first page of the open orders.
READ = [ACCOUNT_READ, ("GET", on_account(ORDERS))]
REFUSAL = {"type": "validation_error", "errors": [{"attr": None, "detail": "synthetic"}]}
ONE_UNCANCELLED = (
    "1 open order with an id or record that can't be read wasn't cancelled:"
    " cancel it in the Robinhood app"
)


def cancel_url(order_id: str) -> str:
    return f"{ORDERS_URL}{order_id}/cancel/"


def cancel_path(order_id: str) -> tuple[str, str]:
    return ("POST", f"{ORDERS}{order_id}/cancel/")


def assert_the_others_cancelled_and_one_counted(error: CancelAllError) -> None:
    assert (error.cancelled_ids, error.failed_ids, error.uncancelled) == (("A", "B"), (), 1)
    assert str(error).endswith(f": {ONE_UNCANCELLED}")
    assert (error.method, error.status, error.body) == ("GET", None, None)
    assert type(error.__cause__) is UnexpectedResponseError
    assert ORDER_ID not in str(error)


# Read, then one cancel per open order, in the order read


def test_cancel_all_reads_then_cancels_each_open_order_once_in_order(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    serve_account(http)
    http.get(
        ORDERS_URL,
        query=ON_ACCOUNT,
        json=page([order(id="A"), order(id="F", state="filled")], PAGE_2),
    )
    http.get(PAGE_2, json=page([order(id="B", state="partially_filled")]))
    http.post(cancel_url("A"), body="Cancel request has been submitted for order A")
    http.post(cancel_url("B"), json=order(id="B", state="canceled"))

    cancelled = keyed(client).cancel_all_crypto_api_orders()

    assert [o.id for o in cancelled] == ["A", "B"]
    assert all(isinstance(o, CryptoApiOrder) for o in cancelled)
    assert cancelled[1].state == "partially_filled"
    assert methods_sent(http) == [
        *READ,
        ("GET", f"{on_account(ORDERS)}&cursor=synthetic-c2"),
        cancel_path("A"),
        cancel_path("B"),
    ]
    for call in http.calls:
        assert call.request.content == b""
        assert_signed_request(call.request, harness_run.clock.now())


# A cancel answered with a JSON string, as v2 answers one it took, counts as cancelled


def test_cancel_all_counts_a_cancel_answered_with_a_json_string_as_cancelled(
    client: Client, http: HttpMock
):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A"), order(id="B")]))
    http.post(cancel_url("A"), json="synthetic")
    http.post(cancel_url("B"), json="")

    cancelled = keyed(client).cancel_all_crypto_api_orders()

    assert [o.id for o in cancelled] == ["A", "B"]
    assert methods_sent(http) == [*READ, cancel_path("A"), cancel_path("B")]


# An order read twice, as when it moves across a page boundary, is cancelled and returned once


def test_cancel_all_cancels_an_order_read_twice_once(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A"), order(id="B")], PAGE_2))
    http.get(PAGE_2, json=page([order(id="B"), order(id="C")]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), status=400, json=REFUSAL)
    http.post(cancel_url("C"), body="")

    with pytest.raises(CancelAllError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert (raised.value.cancelled_ids, raised.value.failed_ids) == (("A", "C"), ("B",))
    assert methods_sent(http) == [
        *READ,
        ("GET", f"{on_account(ORDERS)}&cursor=synthetic-c2"),
        cancel_path("A"),
        cancel_path("B"),
        cancel_path("C"),
    ]


def test_cancel_all_returns_an_order_read_twice_once_as_first_read(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A"), order(id="B")], PAGE_2))
    http.get(PAGE_2, json=page([order(id="A", state="partially_filled")]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), body="")

    cancelled = keyed(client).cancel_all_crypto_api_orders()

    assert [(o.id, o.state) for o in cancelled] == [("A", "open"), ("B", "open")]
    assert methods_sent(http) == [
        *READ,
        ("GET", f"{on_account(ORDERS)}&cursor=synthetic-c2"),
        cancel_path("A"),
        cancel_path("B"),
    ]


# Nothing open, nothing cancelled


@pytest.mark.parametrize(
    "results",
    [
        pytest.param([], id="no-order"),
        pytest.param([order(state="filled"), order(state="failed")], id="ended"),
    ],
)
def test_cancel_all_with_no_open_order_sends_no_cancel(
    client: Client, http: HttpMock, results: list[Any]
):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page(results))

    assert keyed(client).cancel_all_crypto_api_orders() == []
    assert methods_sent(http) == READ


# An order the model can't read: left out when ended, counted and not cancelled when open


@pytest.mark.parametrize("unreadable", UNREADABLE_FIELDS)
@pytest.mark.parametrize("ended", ENDED_STATES)
def test_cancel_all_leaves_out_an_ended_order_the_model_cant_read(
    client: Client, http: HttpMock, ended: str, unreadable: dict[str, Any]
):
    serve_account(http)
    http.get(
        ORDERS_URL,
        query=ON_ACCOUNT,
        json=page([order(id="A"), order(id="X", state=ended, **unreadable)], PAGE_2),
    )
    http.get(PAGE_2, json=page([order(id="B")]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), body="")

    cancelled = keyed(client).cancel_all_crypto_api_orders()

    assert [o.id for o in cancelled] == ["A", "B"]
    assert methods_sent(http) == [
        *READ,
        ("GET", f"{on_account(ORDERS)}&cursor=synthetic-c2"),
        cancel_path("A"),
        cancel_path("B"),
    ]


@pytest.mark.parametrize(("unreadable", "_field"), UNREADABLE_OPEN)
def test_cancel_all_cancels_the_rest_then_counts_an_open_order_the_model_cant_read(
    client: Client, http: HttpMock, unreadable: object, _field: str
):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A"), unreadable], PAGE_2))
    http.get(PAGE_2, json=page([order(id="B")]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), body="")

    with pytest.raises(CancelAllError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert_the_others_cancelled_and_one_counted(raised.value)
    assert methods_sent(http) == [
        *READ,
        ("GET", f"{on_account(ORDERS)}&cursor=synthetic-c2"),
        cancel_path("A"),
        cancel_path("B"),
    ]


# A failed read sends no cancel


@pytest.mark.parametrize(
    ("reply", "kind"),
    [
        pytest.param({"status": 500, "json": REFUSAL}, RequestRefusedError, id="500"),
        pytest.param({"json": {"next": None}}, UnexpectedResponseError, id="no-results"),
        pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="timeout"),
    ],
)
def test_cancel_all_raises_a_failed_read_and_sends_no_cancel(
    client: Client, http: HttpMock, reply: dict[str, Any], kind: type[Exception]
):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A")], PAGE_2))
    http.get(PAGE_2, **reply)

    with pytest.raises(kind):
        keyed(client).cancel_all_crypto_api_orders()

    assert all(call.request.method == "GET" for call in http.calls)


# Every open order is tried, then the failures are raised together


@pytest.mark.parametrize(
    ("reply", "kind", "status"),
    [
        pytest.param({"status": 400, "json": REFUSAL}, RequestRefusedError, 400, id="refused"),
        pytest.param({"status": 500, "json": REFUSAL}, RequestRefusedError, 500, id="5xx"),
        pytest.param(
            {"status": 429, "json": REFUSAL, "headers": {"Retry-After": "2"}},
            RetryLaterError,
            429,
            id="429",
        ),
        pytest.param(
            {"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, None, id="timeout"
        ),
        pytest.param(
            {"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, None, id="transport"
        ),
    ],
)
def test_cancel_all_tries_every_order_then_raises_the_failed_cancel(
    client: Client, http: HttpMock, reply: dict[str, Any], kind: type[Exception], status: int | None
):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A"), order(id="B"), order(id="C")]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), **reply)
    http.post(cancel_url("C"), body="")

    with pytest.raises(CancelAllError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.cancelled_ids == ("A", "C")
    assert raised.value.failed_ids == ("B",)
    assert raised.value.uncancelled == 0
    assert type(raised.value.__cause__) is kind
    assert raised.value.status == status
    if status is not None:
        assert raised.value.body == REFUSAL
    assert methods_sent(http) == [
        *READ,
        cancel_path("A"),
        cancel_path("B"),
        cancel_path("C"),
    ]


def test_cancel_all_chains_the_first_of_several_failed_cancels(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A"), order(id="B"), order(id="C")]))
    http.post(cancel_url("A"), body=httpx2.ReadTimeout("synthetic"))
    http.post(cancel_url("B"), body="")
    http.post(cancel_url("C"), status=400, json=REFUSAL)

    with pytest.raises(CancelAllError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.cancelled_ids == ("B",)
    assert raised.value.failed_ids == ("A", "C")
    assert type(raised.value.__cause__) is RequestTimeoutError
    assert raised.value.status is None
    assert str(raised.value).endswith("2 of 3 cancels failed, the first with RequestTimeoutError")
    assert len(http.calls) == 5


def test_cancel_all_names_an_order_whose_cancel_robinhood_refuses(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A"), order(id="B")]))
    http.post(cancel_url("A"), status=400, json=REFUSAL)
    http.post(cancel_url("B"), body="Cancel request has been submitted for order B")

    with pytest.raises(CancelAllError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.failed_ids == ("A",)
    assert raised.value.cancelled_ids == ("B",)
    assert isinstance(raised.value.__cause__, RequestRefusedError)
    assert raised.value.__cause__.body == REFUSAL


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(["synthetic"], id="list"),
        pytest.param(5, id="number"),
        pytest.param(order(id="A", filled_asset_quantity="synthetic"), id="unreadable-field"),
        pytest.param({"detail": "gateway"}, id="no-order-id"),
    ],
)
def test_cancel_all_counts_a_cancel_answer_the_one_order_cancel_refuses_as_failed(
    client: Client, http: HttpMock, answer: object
):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A"), order(id="B")]))
    http.post(cancel_url("A"), json=answer)
    http.post(cancel_url("B"), body="")

    with pytest.raises(CancelAllError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.failed_ids == ("A",)
    assert raised.value.cancelled_ids == ("B",)
    cause = raised.value.__cause__
    assert type(cause) is UnexpectedResponseError
    assert (cause.status, cause.body) == (200, answer)
    assert "the cancel may have been accepted" in str(cause)
    assert methods_sent(http) == [*READ, cancel_path("A"), cancel_path("B")]


@pytest.mark.parametrize(("content_type", "text"), NOT_TEXT)
def test_cancel_all_counts_a_cancel_answer_neither_json_nor_text_as_failed(
    client: Client, http: HttpMock, content_type: str, text: str
):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A"), order(id="B")]))
    http.post(cancel_url("A"), body=text, headers={"Content-Type": content_type})
    http.post(cancel_url("B"), body="Cancel request has been submitted for order B")

    with pytest.raises(CancelAllError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.failed_ids == ("A",)
    assert raised.value.cancelled_ids == ("B",)
    cause = raised.value.__cause__
    assert type(cause) is UnexpectedResponseError
    assert (cause.status, cause.body) == (200, text)
    assert "the cancel may have been accepted" in str(cause)
    assert methods_sent(http) == [*READ, cancel_path("A"), cancel_path("B")]


# Any other error stops the run at once, noting how many orders were cancelled, failed and
# not attempted, and how many open orders it couldn't cancel


class UnmappedError(Exception):
    """An exception the request path doesn't turn into a ``RequestFailedError``."""


def test_cancel_all_notes_the_counts_and_no_id_when_another_error_stops_it(
    client: Client, http: HttpMock
):
    ids = ["A", "B", "C", "D", "E"]
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id=i) for i in ids]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), status=400, json=REFUSAL)
    http.post(cancel_url("C"), body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 1. Failed: 1. Not attempted: 2."
        " Run cancel_all_crypto_api_orders again to cancel the rest, or read"
        " get_all_open_crypto_api_orders for the orders that still stand."
        " An order whose cancel was just taken may still read open for a few seconds,"
        " so read again after a moment."
    ]
    assert methods_sent(http) == [*READ, *(cancel_path(i) for i in "ABC")]


def test_cancel_all_notes_none_cancelled_when_another_error_stops_the_first_cancel(
    client: Client, http: HttpMock
):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A"), order(id="B")]))
    http.post(cancel_url("A"), body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 0. Failed: 0. Not attempted: 1."
        " Run cancel_all_crypto_api_orders again to cancel the rest, or read"
        " get_all_open_crypto_api_orders for the orders that still stand."
        " An order whose cancel was just taken may still read open for a few seconds,"
        " so read again after a moment."
    ]


def test_cancel_all_notes_the_uncancelled_orders_too_when_another_error_stops_it(
    client: Client, http: HttpMock
):
    serve_account(http)
    http.get(
        ORDERS_URL,
        query=ON_ACCOUNT,
        json=page([order(id="A"), order(id=None), order(id="B"), order(average_price="x")]),
    )
    http.post(cancel_url("A"), body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 0. Failed: 0. Not attempted: 1."
        " Run cancel_all_crypto_api_orders again to cancel the rest, or read"
        " get_all_open_crypto_api_orders for the orders that still stand."
        " An order whose cancel was just taken may still read open for a few seconds,"
        " so read again after a moment. 2 open orders with an id or record that can't be read"
        " weren't cancelled: cancel them in the Robinhood app."
    ]
    assert methods_sent(http) == [*READ, cancel_path("A")]


def test_an_interrupt_during_a_cancel_propagates_unchanged_with_the_counting_note(
    client: Client, http: HttpMock
):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id=i) for i in "ABC"]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), body=KeyboardInterrupt())

    with pytest.raises(KeyboardInterrupt) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert type(raised.value) is KeyboardInterrupt
    assert raised.value.__notes__ == [
        "Cancel-all stopped during a cancel, which may have been accepted."
        " Cancelled: 1. Failed: 0. Not attempted: 1."
        " Run cancel_all_crypto_api_orders again to cancel the rest, or read"
        " get_all_open_crypto_api_orders for the orders that still stand."
        " An order whose cancel was just taken may still read open for a few seconds,"
        " so read again after a moment."
    ]
    assert methods_sent(http) == [*READ, cancel_path("A"), cancel_path("B")]


# An open order with no id it can be cancelled by: counted and not cancelled


@pytest.mark.parametrize(
    "without_id",
    [
        pytest.param({key: value for key, value in order().items() if key != "id"}, id="absent"),
        pytest.param(order(id=None), id="null"),
        pytest.param(order(id=""), id="empty"),
        pytest.param(order(id="a/b"), id="slash"),
        pytest.param(order(id=".."), id="dot-dot"),
        pytest.param(order(id="a\nb"), id="newline"),
        pytest.param(order(id="a\\b"), id="backslash"),
    ],
)
def test_cancel_all_cancels_the_rest_then_counts_an_open_order_with_no_usable_id(
    client: Client, http: HttpMock, without_id: dict[str, Any]
):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A"), without_id, order(id="B")]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), body="")

    with pytest.raises(CancelAllError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert_the_others_cancelled_and_one_counted(raised.value)
    assert methods_sent(http) == [*READ, cancel_path("A"), cancel_path("B")]


def test_an_open_order_cancel_all_cant_read_can_still_be_cancelled_by_its_id(
    client: Client, http: HttpMock
):
    unreadable = order(id=ORDER_ID, filled_asset_quantity="synthetic")
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([unreadable]))
    serve_account(http)
    http.get(f"{ORDERS_URL}{ORDER_ID}/", query=ON_ACCOUNT, json=unreadable)
    http.post(cancel_url(ORDER_ID), json="synthetic")
    keyed(client)

    with pytest.raises(CancelAllError) as raised:
        client.cancel_all_crypto_api_orders()
    assert raised.value.uncancelled == 1

    assert client.cancel_crypto_api_order(ORDER_ID) is None
    assert methods_sent(http)[-1] == cancel_path(ORDER_ID)


def test_cancel_all_counts_the_uncancelled_orders_beside_a_failed_cancel(
    client: Client, http: HttpMock
):
    serve_account(http)
    http.get(
        ORDERS_URL,
        query=ON_ACCOUNT,
        json=page([order(id="A"), order(id=None), order(id="B"), order(average_price="x")]),
    )
    http.post(cancel_url("A"), status=400, json=REFUSAL)
    http.post(cancel_url("B"), body="")

    with pytest.raises(CancelAllError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.cancelled_ids == ("B",)
    assert raised.value.failed_ids == ("A",)
    assert raised.value.uncancelled == 2
    assert type(raised.value.__cause__) is RequestRefusedError
    assert (raised.value.status, raised.value.body) == (400, REFUSAL)
    assert str(raised.value).endswith(
        ": 1 of 2 cancels failed, the first with RequestRefusedError; 2 open orders with an id"
        " or record that can't be read weren't cancelled: cancel them in the Robinhood app"
    )
    assert methods_sent(http) == [*READ, cancel_path("A"), cancel_path("B")]
