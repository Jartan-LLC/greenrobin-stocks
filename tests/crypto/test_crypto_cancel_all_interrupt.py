"""A Ctrl-C or a task cancellation that reaches crypto cancel-all while a cancel is out (A-78).

``HttpMock`` raises the interrupt from the transport, where it reaches the driver: a
``KeyboardInterrupt`` for ``Client``, an ``asyncio.CancelledError`` for ``AsyncClient``.
"""

import asyncio

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.crypto.support import (
    ACCOUNTS_URL,
    ORDER_ID_A,
    ORDER_ID_B,
    ORDER_ID_C,
    ORDERS_URL,
    open_order,
    order_cancel_url,
    page,
    register_crypto_account,
    sent_requests,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

REFUSAL = {"detail": "Order cannot be cancelled."}


def _interrupt(harness_run: HarnessRun) -> BaseException:
    return KeyboardInterrupt() if harness_run.kind == "Client" else asyncio.CancelledError()


def _note(counts: str) -> str:
    return (
        f"Cancel-all stopped during a cancel, which may have been accepted. {counts}"
        " Run cancel_all_crypto_orders again to cancel the rest, or read"
        " get_all_open_crypto_orders for the orders that still stand."
    )


@pytest.mark.parametrize(
    ("first_reply", "counts"),
    [
        ({"json": {}}, "Cancelled: 1. Failed: 0. Not attempted: 1."),
        ({"status": 400, "json": REFUSAL}, "Cancelled: 0. Failed: 1. Not attempted: 1."),
    ],
    ids=["first-cancelled", "first-failed"],
)
def test_an_interrupt_while_the_second_cancel_is_out_propagates_with_the_counting_note(
    client: Client,
    http: HttpMock,
    harness_run: HarnessRun,
    first_reply: dict[str, object],
    counts: str,
):
    interrupt = _interrupt(harness_run)
    register_crypto_account(http)
    ids = (ORDER_ID_A, ORDER_ID_B, ORDER_ID_C)
    http.get(ORDERS_URL, query={}, json=page(*map(open_order, ids)))
    http.post(order_cancel_url(ORDER_ID_A), **first_reply)
    http.post(order_cancel_url(ORDER_ID_B), body=interrupt)
    http.post(order_cancel_url(ORDER_ID_C), json={})

    with pytest.raises(type(interrupt)) as raised:
        client.cancel_all_crypto_orders()

    assert raised.value is interrupt
    assert raised.value.__notes__ == [_note(counts)]
    assert sent_requests(http) == [
        ("GET", ACCOUNTS_URL),
        ("GET", ORDERS_URL),
        ("POST", order_cancel_url(ORDER_ID_A)),
        ("POST", order_cancel_url(ORDER_ID_B)),
    ]


def test_an_interrupt_during_the_history_read_carries_no_note(
    client: Client, http: HttpMock, harness_run: HarnessRun
):
    interrupt = _interrupt(harness_run)
    register_crypto_account(http)
    http.get(ORDERS_URL, query={}, body=interrupt)

    with pytest.raises(type(interrupt)) as raised:
        client.cancel_all_crypto_orders()

    assert raised.value is interrupt
    assert not hasattr(raised.value, "__notes__")
    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", ORDERS_URL)]
