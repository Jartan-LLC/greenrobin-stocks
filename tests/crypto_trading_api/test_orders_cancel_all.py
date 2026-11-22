"""Cancel-all on both clients.

The open orders are read first, every page; each open order's id is checked before any
cancel; then each is cancelled once, in the order read, whatever the others' outcome, and a
failed cancel raises ``CancelAllError`` after the last one. Any other exception from a cancel
stops the run and is raised again with a note counting the orders cancelled, failed and
not attempted, naming no order id.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    CancelAllError,
    Client,
    ConnectionFailedError,
    CryptoApiOrder,
    IncompleteResponseError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    ENDED_STATES,
    NOT_V1_TEXT,
    ORDERS_URL,
    UNREADABLE_FIELDS,
    UNREADABLE_OPEN,
    assert_signed_request,
    keyed,
    methods_sent,
    order,
    page,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

ORDERS = "/api/v1/crypto/trading/orders/"
PAGE_2 = f"{ORDERS_URL}?cursor=synthetic-c2"
NO_QUERY: dict[str, str] = {}
REFUSAL = {"type": "validation_error", "errors": [{"attr": None, "detail": "synthetic"}]}


def cancel_url(order_id: str) -> str:
    return f"{ORDERS_URL}{order_id}/cancel/"


def cancel_path(order_id: str) -> tuple[str, str]:
    return ("POST", f"{ORDERS}{order_id}/cancel/")


# Read, then one cancel per open order, in the order read


def test_cancel_all_reads_then_cancels_each_open_order_once_in_order(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(
        ORDERS_URL,
        query=NO_QUERY,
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
        ("GET", ORDERS),
        ("GET", f"{ORDERS}?cursor=synthetic-c2"),
        cancel_path("A"),
        cancel_path("B"),
    ]
    for call in http.calls:
        assert call.request.content == b""
        assert_signed_request(call.request, harness_run.clock.now())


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
    http.get(ORDERS_URL, query=NO_QUERY, json=page(results))

    assert keyed(client).cancel_all_crypto_api_orders() == []
    assert methods_sent(http) == [("GET", ORDERS)]


# An order the model can't read: left out when ended, raised before any cancel when open


@pytest.mark.parametrize("unreadable", UNREADABLE_FIELDS)
@pytest.mark.parametrize("ended", ENDED_STATES)
def test_cancel_all_leaves_out_an_ended_order_the_model_cant_read(
    client: Client, http: HttpMock, ended: str, unreadable: dict[str, Any]
):
    http.get(
        ORDERS_URL,
        query=NO_QUERY,
        json=page([order(id="A"), order(id="X", state=ended, **unreadable)], PAGE_2),
    )
    http.get(PAGE_2, json=page([order(id="B")]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), body="")

    cancelled = keyed(client).cancel_all_crypto_api_orders()

    assert [o.id for o in cancelled] == ["A", "B"]
    assert methods_sent(http) == [
        ("GET", ORDERS),
        ("GET", f"{ORDERS}?cursor=synthetic-c2"),
        cancel_path("A"),
        cancel_path("B"),
    ]


@pytest.mark.parametrize(("unreadable", "field"), UNREADABLE_OPEN)
def test_cancel_all_raises_for_an_open_order_the_model_cant_read_before_any_cancel(
    client: Client, http: HttpMock, unreadable: object, field: str
):
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A"), unreadable], PAGE_2))
    http.get(PAGE_2, json=page([order(id="B")]))

    with pytest.raises(UnreadableFieldError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert str(raised.value).startswith(f"{field}: expected")
    assert methods_sent(http) == [("GET", ORDERS), ("GET", f"{ORDERS}?cursor=synthetic-c2")]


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
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A")], PAGE_2))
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
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A"), order(id="B"), order(id="C")]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), **reply)
    http.post(cancel_url("C"), body="")

    with pytest.raises(CancelAllError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.cancelled_ids == ("A", "C")
    assert raised.value.failed_ids == ("B",)
    assert type(raised.value.__cause__) is kind
    assert raised.value.status == status
    if status is not None:
        assert raised.value.body == REFUSAL
    assert methods_sent(http) == [
        ("GET", ORDERS),
        cancel_path("A"),
        cancel_path("B"),
        cancel_path("C"),
    ]


def test_cancel_all_chains_the_first_of_several_failed_cancels(client: Client, http: HttpMock):
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A"), order(id="B"), order(id="C")]))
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
    assert len(http.calls) == 4


def test_cancel_all_names_an_order_that_filled_between_the_read_and_its_cancel(
    client: Client, http: HttpMock
):
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A"), order(id="B")]))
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
        pytest.param("synthetic", id="string"),
        pytest.param(order(id="A", filled_asset_quantity="synthetic"), id="unreadable-field"),
        pytest.param({"detail": "gateway"}, id="no-order-id"),
    ],
)
def test_cancel_all_counts_a_cancel_answer_the_one_order_cancel_refuses_as_failed(
    client: Client, http: HttpMock, answer: object
):
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A"), order(id="B")]))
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
    assert methods_sent(http) == [("GET", ORDERS), cancel_path("A"), cancel_path("B")]


@pytest.mark.parametrize(("content_type", "text"), NOT_V1_TEXT)
def test_cancel_all_counts_a_cancel_answer_neither_json_nor_v1s_text_as_failed(
    client: Client, http: HttpMock, content_type: str, text: str
):
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A"), order(id="B")]))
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
    assert methods_sent(http) == [("GET", ORDERS), cancel_path("A"), cancel_path("B")]


# Any other error stops the run at once, noting how many orders were cancelled, failed and
# not attempted


class UnmappedError(Exception):
    """An exception the request path doesn't turn into a ``RequestFailedError``."""


def test_cancel_all_notes_the_counts_and_no_id_when_another_error_stops_it(
    client: Client, http: HttpMock
):
    ids = ["A", "B", "C", "D", "E"]
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id=i) for i in ids]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), status=400, json=REFUSAL)
    http.post(cancel_url("C"), body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.__notes__ == [
        "Cancel-all stopped during an order's cancel, which may have been accepted."
        " Cancelled: 1. Failed: 1. Not attempted: 2. List the open orders with"
        " get_all_open_crypto_api_orders() to see which still stand."
    ]
    assert methods_sent(http) == [("GET", ORDERS), *(cancel_path(i) for i in "ABC")]


def test_cancel_all_notes_none_cancelled_when_another_error_stops_the_first_cancel(
    client: Client, http: HttpMock
):
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A"), order(id="B")]))
    http.post(cancel_url("A"), body=UnmappedError("synthetic"))

    with pytest.raises(UnmappedError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.__notes__ == [
        "Cancel-all stopped during an order's cancel, which may have been accepted."
        " Cancelled: 0. Failed: 0. Not attempted: 1. List the open orders with"
        " get_all_open_crypto_api_orders() to see which still stand."
    ]


def test_an_interrupt_during_a_cancel_stops_cancel_all_and_propagates_unchanged(
    client: Client, http: HttpMock
):
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id=i) for i in "ABC"]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), body=KeyboardInterrupt())

    with pytest.raises(KeyboardInterrupt) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert type(raised.value) is KeyboardInterrupt
    assert not hasattr(raised.value, "__notes__")
    assert methods_sent(http) == [("GET", ORDERS), cancel_path("A"), cancel_path("B")]


# An open order whose id can't be cancelled by, before any cancel


@pytest.mark.parametrize(
    "unusable",
    [
        pytest.param({"id": "a/b"}, id="slash"),
        pytest.param({"id": ".."}, id="dot-dot"),
        pytest.param({"id": "a\nb"}, id="newline"),
        pytest.param({"id": "a\\b"}, id="backslash"),
    ],
)
def test_cancel_all_refuses_an_unusable_id_before_any_cancel(
    client: Client, http: HttpMock, unusable: dict[str, Any]
):
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A"), order(**unusable)]))

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert str(raised.value).endswith(": open order's id can't name an order")
    assert raised.value.method == "GET"
    assert raised.value.url == "https://trading.robinhood.com/api/{id}/crypto/trading/orders/"
    assert raised.value.status is None
    assert raised.value.body == order(**unusable)
    assert methods_sent(http) == [("GET", ORDERS)]


@pytest.mark.parametrize(
    "without_id",
    [
        pytest.param({key: value for key, value in order().items() if key != "id"}, id="absent"),
        pytest.param(order(id=None), id="null"),
        pytest.param(order(id=""), id="empty"),
    ],
)
def test_cancel_all_refuses_an_order_with_no_id_before_any_cancel(
    client: Client, http: HttpMock, without_id: dict[str, Any]
):
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A"), without_id]))

    with pytest.raises(IncompleteResponseError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.field == "id"
    assert raised.value.subject == ORDERS_URL
    assert methods_sent(http) == [("GET", ORDERS)]
