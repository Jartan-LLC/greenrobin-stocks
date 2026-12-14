"""A Ctrl-C or a task cancellation that reaches official-API cancel-all while a cancel is out (A-78).

``HttpMock`` raises the interrupt from the transport, where it reaches the driver: a
``KeyboardInterrupt`` for ``Client``, an ``asyncio.CancelledError`` for ``AsyncClient``.
"""

import asyncio

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    ACCOUNT_READ,
    ON_ACCOUNT,
    ORDERS,
    ORDERS_URL,
    keyed,
    methods_sent,
    on_account,
    order,
    page,
    serve_account,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

REFUSAL = {"type": "validation_error", "errors": [{"attr": None, "detail": "synthetic"}]}


def _interrupt(harness_run: HarnessRun) -> BaseException:
    return KeyboardInterrupt() if harness_run.kind == "Client" else asyncio.CancelledError()


def _note(counts: str) -> str:
    return (
        f"Cancel-all stopped during a cancel, which may have been accepted. {counts}"
        " Run cancel_all_crypto_api_orders again to cancel the rest, or read"
        " get_all_open_crypto_api_orders for the orders that still stand."
        " An order whose cancel was just taken may still read open for a few seconds,"
        " so read again after a moment."
    )


def _cancel(order_id: str) -> tuple[str, str]:
    return ("POST", f"{ORDERS}{order_id}/cancel/")


@pytest.mark.parametrize(
    ("first_reply", "counts"),
    [
        ({"body": ""}, "Cancelled: 1. Failed: 0. Not attempted: 1."),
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
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, json=page([order(id=i) for i in "ABC"]))
    http.post(f"{ORDERS_URL}A/cancel/", **first_reply)
    http.post(f"{ORDERS_URL}B/cancel/", body=interrupt)
    http.post(f"{ORDERS_URL}C/cancel/", body="")

    with pytest.raises(type(interrupt)) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value is interrupt
    assert raised.value.__notes__ == [_note(counts)]
    assert methods_sent(http) == [
        ACCOUNT_READ,
        ("GET", on_account(ORDERS)),
        _cancel("A"),
        _cancel("B"),
    ]


def test_an_interrupt_during_the_open_order_read_carries_no_note(
    client: Client, http: HttpMock, harness_run: HarnessRun
):
    interrupt = _interrupt(harness_run)
    serve_account(http)
    http.get(ORDERS_URL, query=ON_ACCOUNT, body=interrupt)

    with pytest.raises(type(interrupt)) as raised:
        keyed(client).cancel_all_crypto_api_orders()

    assert raised.value is interrupt
    assert not hasattr(raised.value, "__notes__")
    assert methods_sent(http) == [ACCOUNT_READ, ("GET", on_account(ORDERS))]
