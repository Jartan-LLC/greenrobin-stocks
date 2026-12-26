"""Crypto order ids: an order's ``id`` and ``currency_pair_id`` are hyphenated UUIDs.

Every crypto order Robinhood has returned carries both as lower-case hyphenated UUIDs, as every
other order id is read. A read holding any other text raises ``UnreadableFieldError``; a reply
to an order or cancel POST holding it raises ``UnexpectedResponseError`` with what Robinhood may
have done, after the one POST; cancel-all counts such an open order and sends no cancel for it.
"""

import re
from typing import Any

import pytest

from greenrobin_stocks import (
    CancelAllError,
    Client,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.crypto.support import (
    ORDER_ID_A,
    ORDER_ID_B,
    ORDER_ID_C,
    ORDERS_URL,
    history_order,
    open_order,
    order_cancel_url,
    order_reply,
    order_url,
    page,
    posted_body,
    register_crypto_account,
    register_order_reads,
    sent_requests,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

# Text an order id check lets through (ASCII letters, digits and '-') that isn't a UUID.
NOT_A_UUID = "Ab-09-z"
# Each id field, with a value that isn't a hyphenated UUID.
NON_UUID_FIELDS: list[Any] = [
    pytest.param("id", NOT_A_UUID, id="id"),
    pytest.param("currency_pair_id", "synthetic-pair", id="currency_pair_id"),
]
# The outcomes an unreadable reply's message ends with, written out apart from the library; an
# order's is followed by the ref_id it was sent with.
PLACED_OUTCOME = (
    "the order may have been placed, so read the open orders and the recent order history "
    "before placing it again"
)
CANCEL_OUTCOME = (
    "the cancel may have been accepted, so read the order back before cancelling it again"
)


def posts(http: HttpMock) -> list[str]:
    return [url for method, url in sent_requests(http) if method == "POST"]


def unreadable(field: str) -> str:
    """The ``UnreadableFieldError`` message for ``CryptoOrder.<field>`` holding a non-UUID."""
    return f"CryptoOrder.{field}: expected a hyphenated UUID"


# A read holding a non-UUID id raises, naming the field


@pytest.mark.parametrize(("field", "value"), NON_UUID_FIELDS)
def test_an_order_read_by_id_with_a_non_uuid_id_field_is_unreadable(
    client: Client, http: HttpMock, field: str, value: str
):
    http.get(order_url(ORDER_ID_A), json=open_order(ORDER_ID_A, **{field: value}))

    with pytest.raises(
        UnreadableFieldError, match=f"^{re.escape(unreadable(field))}; {re.escape(ANSWER_CLAUSE)}$"
    ):
        client.get_crypto_order_info(ORDER_ID_A)

    assert sent_requests(http) == [("GET", order_url(ORDER_ID_A))]


@pytest.mark.parametrize(("field", "value"), NON_UUID_FIELDS)
def test_the_order_history_with_a_non_uuid_id_field_is_unreadable(
    client: Client, http: HttpMock, field: str, value: str
):
    register_crypto_account(http)
    http.get(ORDERS_URL, query={}, json=page(history_order(ORDER_ID_A, **{field: value})))

    with pytest.raises(
        UnreadableFieldError, match=f"^{re.escape(unreadable(field))}; {re.escape(ANSWER_CLAUSE)}$"
    ):
        client.get_all_crypto_orders()


# A reply to an order or cancel POST holding a non-UUID id is a request failure, after the
# one POST: Robinhood may have acted on it


@pytest.mark.parametrize(("field", "value"), NON_UUID_FIELDS)
def test_an_order_reply_with_a_non_uuid_id_field_is_a_request_failure(
    client: Client, http: HttpMock, field: str, value: str
):
    register_order_reads(http)
    reply = order_reply(**{field: value})
    http.post(ORDERS_URL, status=201, json=reply)

    with pytest.raises(UnexpectedResponseError) as caught:
        client.order_buy_crypto_limit("DOGE", "10", "0.010000")

    error = caught.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, 201, reply)
    assert str(error).endswith(
        f"the reply can't be read as an order ({unreadable(field)}); {ANSWER_CLAUSE}; {PLACED_OUTCOME}"
        f"; its ref_id is {posted_body(http)['ref_id']}"
    )
    assert type(error.__cause__) is UnreadableFieldError
    assert posts(http) == [ORDERS_URL]


@pytest.mark.parametrize(("field", "value"), NON_UUID_FIELDS)
def test_a_cancel_reply_with_a_non_uuid_id_field_is_a_request_failure(
    client: Client, http: HttpMock, field: str, value: str
):
    reply = history_order(ORDER_ID_A, state="canceled", **{field: value})
    http.post(order_cancel_url(ORDER_ID_A), json=reply)

    with pytest.raises(UnexpectedResponseError) as caught:
        client.cancel_crypto_order(ORDER_ID_A)

    error = caught.value
    assert (error.method, error.status, error.body) == ("POST", 200, reply)
    assert str(error).endswith(
        f"the reply can't be read as an order ({unreadable(field)}); {ANSWER_CLAUSE}; "
        f"{CANCEL_OUTCOME}"
    )
    assert type(error.__cause__) is UnreadableFieldError
    assert posts(http) == [order_cancel_url(ORDER_ID_A)]


# Cancel-all sends no cancel for an open order holding a non-UUID id, and counts it


@pytest.mark.parametrize(
    "unreadable",
    [
        pytest.param(open_order(NOT_A_UUID), id="id"),
        pytest.param(
            open_order(ORDER_ID_B, currency_pair_id="synthetic-pair"), id="currency_pair_id"
        ),
    ],
)
def test_cancel_all_counts_an_open_order_with_a_non_uuid_id_field_and_sends_it_no_cancel(
    client: Client, http: HttpMock, unreadable: dict[str, Any]
):
    register_crypto_account(http)
    read = [open_order(ORDER_ID_A), unreadable, open_order(ORDER_ID_C)]
    http.get(ORDERS_URL, query={}, json=page(*read))
    http.post(order_cancel_url(ORDER_ID_A), json={})
    http.post(order_cancel_url(ORDER_ID_C), json={})

    with pytest.raises(CancelAllError) as caught:
        client.cancel_all_crypto_orders()

    error = caught.value
    assert (error.cancelled_ids, error.failed_ids, error.uncancelled) == (
        (ORDER_ID_A, ORDER_ID_C),
        (),
        1,
    )
    assert (error.method, error.url, error.status, error.body) == (
        "GET",
        ORDERS_URL,
        None,
        [unreadable],
    )
    assert posts(http) == [order_cancel_url(ORDER_ID_A), order_cancel_url(ORDER_ID_C)]
