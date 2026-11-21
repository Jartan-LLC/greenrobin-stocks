"""The open-orders read, the cancel and cancel-all, as routines both clients run.

Requests leave only through history's ``list_stock_orders`` and the request path's
``request``. Every caller input is checked before the routine's first request, and no
request or page failure is caught: each propagates as the request path raised it.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import IncompleteResponseError
from greenrobin_stocks._request import request
from greenrobin_stocks._stock_orders._cancels.window import window_start
from greenrobin_stocks._stock_orders._history import (
    ORDERS_URL,
    StockOrder,
    build_stock_order,
    check_order_id,
    list_stock_orders,
)


def open_orders(state: ClientState, account_number: str | None) -> Routine[list[StockOrder]]:
    """Read the orders updated inside the open-order window that can still be cancelled.

    Args:
        state: The client's state; its clock gives the window's start.
        account_number: Only this account's orders; every account's when ``None``.

    Returns:
        The orders whose ``cancel`` is set, in the order read; ``[]`` for none.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        RequestFailedError: A page's request failed; no partial list is returned.
        UnreadableFieldError: An order holds a field the model can't read.
    """
    start = window_start(state.clock.now())
    orders = yield from list_stock_orders(state, account_number=account_number, start_date=start)
    return [order for order in orders if order.cancel is not None]


def cancel_order(state: ClientState, order_id: str) -> Routine[StockOrder | None]:
    """Cancel one stock order with one POST, sent once, after checking its id.

    Args:
        state: The client's state.
        order_id: The order's id.

    Returns:
        ``None`` when Robinhood answers with no body or ``{}``; otherwise the order it sent.

    Raises:
        TypeError: ``order_id`` isn't a ``str``; nothing is sent.
        ValueError: ``order_id`` is empty, holds ``/``, ``?`` or ``#``, or is ``.`` or ``..``;
            nothing is sent.
        RequestFailedError: The cancel failed; it isn't resent.
        UnreadableFieldError: The answer isn't an object, or holds a field the model can't
            read.
    """
    checked = check_order_id(order_id)
    value = yield from request(state, "POST", f"{ORDERS_URL}{checked}/cancel/")
    if value is None or value == {}:
        return None
    return build_stock_order(value)


def cancel_all(state: ClientState, account_number: str | None) -> Routine[list[StockOrder]]:
    """Cancel every open order in the window, one at a time in the order read.

    Every open order's id is checked to be present before the first cancel, so an order
    that can't be cancelled by id stops the run before anything is cancelled.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.

    Returns:
        The open orders, as read before cancelling.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        IncompleteResponseError: An open order has no ``id``; nothing is cancelled.
        RequestFailedError: The read, or a cancel, failed; no later cancel is sent.
        UnreadableFieldError: An order or a cancel's answer holds a value the model can't
            read.
    """
    orders = yield from open_orders(state, account_number)
    ids: list[str] = []
    for order in orders:
        if order.id is None:
            raise IncompleteResponseError("id", subject=ORDERS_URL)
        ids.append(order.id)
    for order_id in ids:
        yield from cancel_order(state, order_id)
    return orders
