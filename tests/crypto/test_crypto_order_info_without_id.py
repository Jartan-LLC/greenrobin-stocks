"""The crypto order details read on both clients refuses a 2xx answer with no order id."""

from typing import Any

import pytest

from greenrobin_stocks import Client, UnexpectedResponseError, UnreadableFieldError
from tests.conftest import HttpMock
from tests.crypto.support import ORDER_ID_A, order_url, recorded_order
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

# The order URL as the error shows it, its id redacted.
SHOWN_URL = "https://nummus.robinhood.com/orders/{id}/"


def _without_id() -> dict[str, Any]:
    order = recorded_order()
    del order["id"]
    return order


def _sent(http: HttpMock) -> list[tuple[str, str]]:
    return [(call.request.method, str(call.request.url)) for call in http.calls]


@pytest.mark.parametrize(
    "answer", [pytest.param({}, id="empty"), pytest.param(_without_id(), id="without-id")]
)
def test_an_answer_with_no_order_id_raises_unexpected_response(
    client: Client, http: HttpMock, answer: dict[str, Any]
):
    http.get(order_url(ORDER_ID_A), status=200, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_crypto_order_info(ORDER_ID_A)

    error = raised.value
    assert (error.method, error.url, error.status) == ("GET", SHOWN_URL, 200)
    assert error.body == answer
    assert str(error).endswith(f": the answer has no order id; {ANSWER_CLAUSE}")
    assert _sent(http) == [("GET", order_url(ORDER_ID_A))]


@pytest.mark.parametrize("answer", [pytest.param([], id="list"), pytest.param("x", id="str")])
def test_an_answer_that_isnt_an_object_raises_unreadable_field(
    client: Client, http: HttpMock, answer: object
):
    http.get(order_url(ORDER_ID_A), status=200, json=answer)

    with pytest.raises(UnreadableFieldError):
        client.get_crypto_order_info(ORDER_ID_A)

    assert _sent(http) == [("GET", order_url(ORDER_ID_A))]
