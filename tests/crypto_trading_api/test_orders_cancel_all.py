"""Cancel-all (ST-002 AC-002-3c to AC-002-3g; SD-8) on both clients.

The open orders are read first, every page; each open order's id is checked before any
cancel; then each is cancelled once, in the order read, and the first failure stops the rest.
"""

from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    CryptoApiOrder,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from tests.conftest import HttpMock
from tests.crypto_trading_api.test_orders_support import (
    ORDERS_URL,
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


# AC-002-3c: read, then one cancel per open order, in the order read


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


# AC-002-3d: nothing open, nothing cancelled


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


# AC-002-3e: a failed read sends no cancel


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


# AC-002-3f: the first failed cancel stops the rest


@pytest.mark.parametrize(
    ("reply", "kind", "status"),
    [
        pytest.param({"status": 400, "json": REFUSAL}, RequestRefusedError, 400, id="refused"),
        pytest.param({"status": 500, "json": REFUSAL}, RequestRefusedError, 500, id="5xx"),
        pytest.param(
            {"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, None, id="timeout"
        ),
        pytest.param(
            {"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, None, id="transport"
        ),
    ],
)
def test_cancel_all_stops_at_the_first_failed_cancel(
    client: Client, http: HttpMock, reply: dict[str, Any], kind: type[Exception], status: int | None
):
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A"), order(id="B"), order(id="C")]))
    http.post(cancel_url("A"), body="")
    http.post(cancel_url("B"), **reply)
    http.post(cancel_url("C"), body="")

    with pytest.raises(kind) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert type(raised.value) is kind
    assert getattr(raised.value, "status", None) == status
    if status is not None:
        assert getattr(raised.value, "body", None) == REFUSAL
    assert methods_sent(http) == [("GET", ORDERS), cancel_path("A"), cancel_path("B")]


# AC-002-3g: an open order whose id can't be cancelled by, before any cancel


@pytest.mark.parametrize(
    "unusable",
    [
        pytest.param({"id": None}, id="null"),
        pytest.param({"id": ""}, id="empty"),
        pytest.param({"id": "a/b"}, id="slash"),
        pytest.param({"id": ".."}, id="dot-dot"),
    ],
)
def test_cancel_all_refuses_an_unusable_id_before_any_cancel(
    client: Client, http: HttpMock, unusable: dict[str, Any]
):
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A"), order(**unusable)]))

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert str(raised.value).endswith(": open order's id field is absent or unusable")
    assert raised.value.method == "GET"
    assert raised.value.url == "https://trading.robinhood.com/api/{id}/crypto/trading/orders/"
    assert methods_sent(http) == [("GET", ORDERS)]


def test_cancel_all_refuses_an_absent_id_before_any_cancel(client: Client, http: HttpMock):
    without_id = {key: value for key, value in order().items() if key != "id"}
    http.get(ORDERS_URL, query=NO_QUERY, json=page([order(id="A"), without_id]))

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value.body == without_id
    assert methods_sent(http) == [("GET", ORDERS)]
