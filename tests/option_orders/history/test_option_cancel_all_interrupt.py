"""A Ctrl-C or a task cancellation that reaches option cancel-all while a cancel is out (A-78).

``HttpMock`` raises the interrupt from the transport, where it reaches the driver: a
``KeyboardInterrupt`` for ``Client``, an ``asyncio.CancelledError`` for ``AsyncClient``.
"""

import asyncio

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.harness import HarnessRun
from tests.option_orders.history.fixtures import (
    LISTING_REQUEST,
    OPTION_ORDERS_URL,
    REFUSAL,
    account_query,
    cancel_request,
    open_order,
    page,
    register_listing,
    requests,
)

pytestmark = pytest.mark.unit

WHOLE_READ: tuple[str, str, dict[str, str]] = ("GET", OPTION_ORDERS_URL, account_query())


def _interrupt(harness_run: HarnessRun) -> BaseException:
    return KeyboardInterrupt() if harness_run.kind == "Client" else asyncio.CancelledError()


def _note(counts: str) -> str:
    return (
        f"Cancel-all stopped during a cancel, which may have been accepted. {counts}"
        " Run cancel_all_option_orders again with the same account_number to cancel the rest,"
        " or read get_all_option_orders with the same account_number for the orders that still"
        " have a cancel_url."
        " That read raises UnreadableFieldError if any order in the account's history can't be"
        " read, and running cancel_all_option_orders again still works then."
    )


def _cancel_url(order_id: str) -> str:
    return f"{OPTION_ORDERS_URL}{order_id}/cancel/"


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
    orders = [open_order(n) for n in (0, 2, 4)]
    first, second, third = (order["id"] for order in orders)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), json=page(*orders))
    http.post(_cancel_url(first), **first_reply)
    http.post(_cancel_url(second), body=interrupt)
    http.post(_cancel_url(third), json={})

    with pytest.raises(type(interrupt)) as raised:
        client.cancel_all_option_orders()

    assert raised.value is interrupt
    assert raised.value.__notes__ == [_note(counts)]
    assert requests(http) == [
        LISTING_REQUEST,
        WHOLE_READ,
        cancel_request(first),
        cancel_request(second),
    ]


def test_an_interrupt_during_the_history_read_carries_no_note(
    client: Client, http: HttpMock, harness_run: HarnessRun
):
    interrupt = _interrupt(harness_run)
    register_listing(http)
    http.get(OPTION_ORDERS_URL, query=account_query(), body=interrupt)

    with pytest.raises(type(interrupt)) as raised:
        client.cancel_all_option_orders()

    assert raised.value is interrupt
    assert not hasattr(raised.value, "__notes__")
    assert requests(http) == [LISTING_REQUEST, WHOLE_READ]
