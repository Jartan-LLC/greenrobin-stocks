"""A Ctrl-C or a task cancellation that reaches cancel-all while a cancel's request is out (A-78).

``HttpMock`` raises the interrupt from the transport, where it reaches the driver: a
``KeyboardInterrupt`` for ``Client``, an ``asyncio.CancelledError`` for ``AsyncClient``.
"""

import asyncio

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.stock_orders.cancels.support import (
    FULL_QUERY,
    LISTING_READ,
    ORDERS_URL,
    REFUSAL_BODY,
    cancel,
    cancel_answer,
    cancel_url,
    full_read,
    open_orders,
    page,
    requests,
)
from tests.stock_orders.history.fixtures import answer_listing

pytestmark = pytest.mark.unit


def _interrupt(harness_run: HarnessRun) -> BaseException:
    return KeyboardInterrupt() if harness_run.kind == "Client" else asyncio.CancelledError()


def _note(counts: str) -> str:
    return (
        f"Cancel-all stopped during a cancel, which may have been accepted. {counts}"
        " Run cancel_all_stock_orders again with the same account_number to cancel the rest,"
        " or read get_all_stock_orders with the same account_number for the orders that still"
        " have a cancel URL."
        " That read raises UnreadableFieldError if any order in the account's history can't be"
        " read, and running cancel_all_stock_orders again still works then."
    )


@pytest.mark.parametrize(
    ("first_reply", "counts"),
    [
        ({"json": cancel_answer()}, "Cancelled: 1. Failed: 0. Not attempted: 1."),
        ({"status": 400, "json": REFUSAL_BODY}, "Cancelled: 0. Failed: 1. Not attempted: 1."),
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
    first, second, third = open_orders(3)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, json=page(first, second, third))
    http.post(cancel_url(first["id"]), **first_reply)
    http.post(cancel_url(second["id"]), body=interrupt)
    http.post(cancel_url(third["id"]), json=cancel_answer())

    with pytest.raises(type(interrupt)) as raised:
        client.cancel_all_stock_orders()

    assert raised.value is interrupt
    assert raised.value.__notes__ == [_note(counts)]
    assert requests(http) == [
        LISTING_READ,
        full_read(),
        cancel(first["id"]),
        cancel(second["id"]),
    ]


def test_an_interrupt_during_the_history_read_carries_no_note(
    client: Client, http: HttpMock, harness_run: HarnessRun
):
    interrupt = _interrupt(harness_run)
    answer_listing(http)
    http.get(ORDERS_URL, query=FULL_QUERY, body=interrupt)

    with pytest.raises(type(interrupt)) as raised:
        client.cancel_all_stock_orders()

    assert raised.value is interrupt
    assert not hasattr(raised.value, "__notes__")
    assert requests(http) == [LISTING_READ, full_read()]
