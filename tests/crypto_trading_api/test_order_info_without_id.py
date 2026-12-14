"""The official API's order read on both clients refuses a 2xx answer with no order id (A-99)."""

from typing import Any

import pytest

from greenrobin_stocks import Client, UnexpectedResponseError, UnreadableFieldError
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    ACCOUNT_READ,
    ON_ACCOUNT,
    ORDER_ID,
    ORDERS,
    ORDERS_URL,
    keyed,
    methods_sent,
    on_account,
    order,
    serve_account,
)

pytestmark = pytest.mark.unit

ORDER_URL = f"{ORDERS_URL}{ORDER_ID}/"
# The end of the order URL as the error shows it: its id redacted and no account number. The
# version segment before it is left out, since how it is redacted isn't this rule's.
SHOWN_PATH_END = "/crypto/trading/orders/{id}/"
SENT = [ACCOUNT_READ, ("GET", on_account(f"{ORDERS}{ORDER_ID}/"))]


def _without_id() -> dict[str, Any]:
    answer = order()
    del answer["id"]
    return answer


@pytest.mark.parametrize(
    "answer", [pytest.param({}, id="empty"), pytest.param(_without_id(), id="without-id")]
)
def test_an_answer_with_no_order_id_raises_unexpected_response(
    client: Client, http: HttpMock, answer: dict[str, Any]
):
    serve_account(http)
    http.get(ORDER_URL, query=ON_ACCOUNT, status=200, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).get_crypto_api_order_info(ORDER_ID)

    error = raised.value
    assert type(error) is UnexpectedResponseError
    assert (error.method, error.status) == ("GET", 200)
    assert error.url.startswith("https://trading.robinhood.com/api/")
    assert error.url.endswith(SHOWN_PATH_END)
    assert error.body == answer
    assert str(error).endswith(": the answer has no order id")
    assert methods_sent(http) == SENT


@pytest.mark.parametrize("answer", [pytest.param([], id="list"), pytest.param("x", id="str")])
def test_an_answer_that_isnt_an_object_raises_unreadable_field(
    client: Client, http: HttpMock, answer: object
):
    serve_account(http)
    http.get(ORDER_URL, query=ON_ACCOUNT, status=200, json=answer)

    with pytest.raises(UnreadableFieldError):
        keyed(client).get_crypto_api_order_info(ORDER_ID)

    assert methods_sent(http) == SENT
