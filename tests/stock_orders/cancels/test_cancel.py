"""The cancel: one body-less POST, sent once, its answer read once."""

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    StockOrder,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.stock_orders.cancels.support import (
    REFUSAL_BODY,
    cancel,
    cancel_answer,
    cancel_url,
    requests,
    resting_order,
)

pytestmark = pytest.mark.unit

ORDER_ID: str = resting_order()["id"]
REFUSED_VALUES = [
    pytest.param("", id="empty"),
    pytest.param("a/b", id="slash"),
    pytest.param("..\\x", id="backslash"),
    pytest.param("a?b", id="question-mark"),
    pytest.param("a#b", id="hash"),
    pytest.param("a\tb", id="tab"),
    pytest.param("a\nb", id="newline"),
    pytest.param("a\x00b", id="nul"),
    pytest.param("a b", id="space"),
    pytest.param(".", id="dot"),
    pytest.param("..", id="dot-dot"),
    pytest.param("a.b", id="inner-dot"),
    pytest.param("%2e%2e", id="percent-encoded"),
    pytest.param("a\u00e9", id="non-ascii-letter"),
]
REFUSED_TYPES = [pytest.param(1, id="int"), pytest.param(None, id="None")]


def test_the_baseline_cancel_sends_one_body_less_post_and_returns_none(
    client: Client, http: HttpMock
):
    http.post(cancel_url(ORDER_ID), json=cancel_answer())

    assert client.cancel_stock_order(ORDER_ID) is None

    assert requests(http) == [cancel(ORDER_ID)]
    assert "content-type" not in http.calls[0].request.headers


@pytest.mark.parametrize("status", [200, 204])
def test_an_answer_with_no_body_returns_none(client: Client, http: HttpMock, status: int):
    http.post(cancel_url(ORDER_ID), status=status)

    assert client.cancel_stock_order(ORDER_ID) is None

    assert requests(http) == [cancel(ORDER_ID)]


def test_an_order_sent_back_is_returned_as_a_stock_order(client: Client, http: HttpMock):
    http.post(cancel_url(ORDER_ID), json=resting_order())

    order = client.cancel_stock_order(ORDER_ID)

    assert isinstance(order, StockOrder)
    assert order.id == ORDER_ID
    assert order.raw == resting_order()
    assert requests(http) == [cancel(ORDER_ID)]


def test_an_answer_that_isnt_an_object_raises(client: Client, http: HttpMock):
    http.post(cancel_url(ORDER_ID), json=[])

    with pytest.raises(UnreadableFieldError):
        client.cancel_stock_order(ORDER_ID)

    assert requests(http) == [cancel(ORDER_ID)]


# #45: each failure raises after the one POST


def test_a_refused_cancel_raises_with_its_status_and_body_after_one_post(
    client: Client, http: HttpMock
):
    http.post(cancel_url(ORDER_ID), status=400, json=REFUSAL_BODY)

    with pytest.raises(RequestRefusedError) as raised:
        client.cancel_stock_order(ORDER_ID)

    assert raised.value.status == 400
    assert raised.value.body == REFUSAL_BODY
    assert requests(http) == [cancel(ORDER_ID)]


def test_a_server_error_raises_with_its_status_and_body_after_one_post(
    client: Client, http: HttpMock
):
    http.post(cancel_url(ORDER_ID), status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client.cancel_stock_order(ORDER_ID)

    assert raised.value.status == 500
    assert raised.value.body == {"detail": "synthetic"}
    assert requests(http) == [cancel(ORDER_ID)]


def test_a_timeout_raises_after_one_post(client: Client, http: HttpMock):
    http.post(cancel_url(ORDER_ID), body=httpx2.ReadTimeout("synthetic"))

    with pytest.raises(RequestTimeoutError) as raised:
        client.cancel_stock_order(ORDER_ID)

    assert (raised.value.status, raised.value.body) == (None, None)
    assert requests(http) == [cancel(ORDER_ID)]


def test_a_503_is_not_retried(client: Client, http: HttpMock, harness_run: HarnessRun):
    http.post(cancel_url(ORDER_ID), status=503, json={"detail": "synthetic"})

    with pytest.raises(RetryLaterError) as raised:
        client.cancel_stock_order(ORDER_ID)

    assert raised.value.status == 503
    assert requests(http) == [cancel(ORDER_ID)]
    assert harness_run.clock.waits == []


# A refused order_id sends nothing


@pytest.mark.parametrize("order_id", REFUSED_VALUES)
def test_an_order_id_that_would_change_the_path_is_refused_before_sending(
    client: Client, http: HttpMock, order_id: str
):
    with pytest.raises(ValueError, match=r"^order_id ") as raised:
        client.cancel_stock_order(order_id)

    assert http.calls == []
    if order_id:
        assert order_id not in str(raised.value)


@pytest.mark.parametrize("order_id", REFUSED_TYPES)
def test_an_order_id_that_isnt_a_string_is_refused_before_sending(
    client: Client, http: HttpMock, order_id: object
):
    with pytest.raises(TypeError, match=r"^order_id must be a string$"):
        client.cancel_stock_order(order_id)  # pyright: ignore[reportArgumentType]

    assert http.calls == []
