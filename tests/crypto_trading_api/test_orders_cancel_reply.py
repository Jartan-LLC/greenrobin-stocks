"""How the official API's cancel reads its 2xx reply, on both clients.

A reply naming the order sent, its id in any letter case, is that order; one naming another
order raises. A 2xx ``text/plain`` reply raises as any other body that isn't JSON does, in the
one reply form with the cancel outcome, while a JSON string, as v2 answers a cancel it took, and
a reply with no body return ``None``. Cancel-all's cancels read their replies the same way;
``post_crypto_api_raw`` still takes a ``text/plain`` reply as no body.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    CancelAllError,
    Client,
    CryptoApiOrder,
    UnexpectedResponseError,
)
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._request.entries import CANCEL_OUTCOME, Answer, unreadable_reply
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
    page,
    serve_account,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

UPPER_ID = ORDER_ID.upper()
OTHER_ID = "cccccccc-0000-4000-8000-000000000001"
SUBMITTED = f"Cancel request has been submitted for order {ORDER_ID}"
TEXT_REPLIES = [
    pytest.param({}, id="text"),
    pytest.param({"Content-Type": "Text/Plain; charset=utf-8"}, id="text-with-charset"),
]


def cancel_url(order_id: str) -> str:
    return f"{ORDERS_URL}{order_id}/cancel/"


def cancel_requests(order_id: str) -> list[tuple[str, str]]:
    """The requests one cancel of ``order_id`` sends: the two reads, then the POST."""
    return [
        ACCOUNT_READ,
        ("GET", on_account(f"{ORDERS}{order_id}/")),
        ("POST", f"{ORDERS}{order_id}/cancel/"),
    ]


def serve_cancel(http: HttpMock, order_id: str, **reply: Any) -> None:
    """Answer the reads before the cancel of ``order_id``, then its POST with ``reply``."""
    serve_account(http)
    http.get(f"{ORDERS_URL}{order_id}/", query=ON_ACCOUNT, json=order(id=order_id))
    http.post(cancel_url(order_id), **reply)


def reply_form(order_id: str, reply: JSONValue, reason: str) -> str:
    """The message of a cancel reply that can't be read, as the one reply reader writes it."""
    error = unreadable_reply(
        Answer(status=200, value=reply),
        url=cancel_url(order_id),
        record="an order",
        reason=reason,
        outcome=CANCEL_OUTCOME,
    )
    return str(error)


# The id sent, in another letter case, names the same order


@pytest.mark.parametrize(
    ("sent", "answered"),
    [
        pytest.param(UPPER_ID, ORDER_ID, id="upper-case-sent"),
        pytest.param(ORDER_ID, UPPER_ID, id="upper-case-answered"),
    ],
)
def test_a_cancel_answered_with_its_id_in_another_case_returns_the_order(
    client: Client, http: HttpMock, sent: str, answered: str
):
    serve_cancel(http, sent, json=order(id=answered, state="canceled"))

    cancelled = keyed(client).cancel_crypto_api_order(sent)

    assert isinstance(cancelled, CryptoApiOrder)
    assert (cancelled.id, cancelled.state) == (answered, "canceled")
    assert methods_sent(http) == cancel_requests(sent)


def test_a_cancel_answered_with_another_orders_id_raises_in_the_reply_form(
    client: Client, http: HttpMock
):
    answer = order(id=OTHER_ID, state="canceled")
    serve_cancel(http, UPPER_ID, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).cancel_crypto_api_order(UPPER_ID)

    error = raised.value
    assert type(error) is UnexpectedResponseError
    assert (error.method, error.status, error.body) == ("POST", 200, answer)
    assert str(error) == reply_form(UPPER_ID, answer, "it names another order")
    assert str(error).endswith(f"(it names another order); {ANSWER_CLAUSE}; {CANCEL_OUTCOME}")
    assert OTHER_ID not in str(error)
    assert methods_sent(http) == cancel_requests(UPPER_ID)


# A text/plain reply raises; a JSON string or no body is a cancel taken


@pytest.mark.parametrize("headers", TEXT_REPLIES)
def test_a_text_plain_cancel_reply_raises_with_the_cancel_outcome(
    client: Client, http: HttpMock, headers: dict[str, str]
):
    serve_cancel(http, ORDER_ID, body=SUBMITTED, headers=headers)

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).cancel_crypto_api_order(ORDER_ID)

    error = raised.value
    assert type(error) is UnexpectedResponseError
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        "https://trading.robinhood.com/api/v2/crypto/trading/orders/{id}/cancel/",
        200,
        SUBMITTED,
    )
    assert str(error) == reply_form(ORDER_ID, SUBMITTED, "it isn't JSON")
    assert str(error).endswith(f"(it isn't JSON); {ANSWER_CLAUSE}; {CANCEL_OUTCOME}")
    assert type(error.__cause__) is UnexpectedResponseError
    assert methods_sent(http) == cancel_requests(ORDER_ID)


@pytest.mark.parametrize(
    "reply",
    [
        pytest.param({"json": "synthetic"}, id="json-string"),
        pytest.param({"json": ""}, id="empty-json-string"),
        pytest.param({"json": None}, id="null"),
        pytest.param({"json": {}}, id="empty-object"),
        pytest.param({"body": ""}, id="empty-text"),
    ],
)
def test_a_json_string_or_an_empty_cancel_reply_returns_none(
    client: Client, http: HttpMock, reply: dict[str, Any]
):
    serve_cancel(http, ORDER_ID, **reply)

    assert keyed(client).cancel_crypto_api_order(ORDER_ID) is None

    assert methods_sent(http) == cancel_requests(ORDER_ID)


def test_cancel_all_counts_a_text_plain_cancel_reply_as_failed(client: Client, http: HttpMock):
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id="A"), order(id="B")]))
    http.post(cancel_url("A"), body="Cancel request has been submitted for order A")
    http.post(cancel_url("B"), json="synthetic")

    with pytest.raises(CancelAllError) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert (raised.value.failed_ids, raised.value.cancelled_ids) == (("A",), ("B",))
    cause = raised.value.__cause__
    assert type(cause) is UnexpectedResponseError
    assert str(cause).endswith(f"(it isn't JSON); {ANSWER_CLAUSE}; {CANCEL_OUTCOME}")
    assert methods_sent(http) == [
        ACCOUNT_READ,
        ("GET", on_account(ORDERS)),
        ("POST", f"{ORDERS}A/cancel/"),
        ("POST", f"{ORDERS}B/cancel/"),
    ]


def test_a_raw_post_to_the_cancel_path_still_takes_a_text_plain_reply_as_no_body(
    client: Client, http: HttpMock
):
    http.post(cancel_url(ORDER_ID), body=SUBMITTED)

    assert keyed(client).post_crypto_api_raw(f"{ORDERS}{ORDER_ID}/cancel/") is None
