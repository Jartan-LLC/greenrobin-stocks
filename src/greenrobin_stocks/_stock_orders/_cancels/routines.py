"""The open-orders read, the cancel and cancel-all, as routines both clients run.

Requests leave only through history's ``list_stock_orders`` and the request path's
``request``. Every caller input is checked before the routine's first request. Only
cancel-all catches an exception, a failed cancel's, so it can try the rest; every other
request or page failure propagates as the request path raised it.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import IncompleteResponseError
from greenrobin_stocks._request import (
    CancelAllError,
    RequestFailedError,
    request,
)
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
    return [order for order in orders if is_open(order)]


def is_open(order: StockOrder) -> bool:
    """Tell whether an order is open: Robinhood still gives it a ``cancel`` URL.

    The open-orders read and cancel-all both filter with it, so they agree on which orders
    are open.
    """
    return order.cancel is not None


def cancel_order(state: ClientState, order_id: str) -> Routine[StockOrder | None]:
    """Cancel one stock order with one POST, sent once, after checking its id.

    Args:
        state: The client's state.
        order_id: The order's id.

    Returns:
        ``None`` when Robinhood answers with no body or ``{}``; otherwise the order it sent.

    Raises:
        TypeError: ``order_id`` isn't a ``str``; nothing is sent.
        ValueError: ``order_id`` is empty or holds a character other than an ASCII
            letter, a digit or ``-``; nothing is sent.
        RequestFailedError: The cancel failed; it isn't resent.
        UnreadableFieldError: The cancel was accepted, but the answer isn't an object, or
            holds a field the model can't read.
    """
    checked = check_order_id(order_id)
    value = yield from request(state, "POST", _cancel_url(checked))
    if value is None or value == {}:
        return None
    return build_stock_order(value)


def cancel_all(state: ClientState, account_number: str | None) -> Routine[list[StockOrder]]:
    """Cancel every open order by its id, in the order read, each once, whatever the others do.

    The open orders are read from the whole history, with no open-order window, so an open
    order last updated before the window starts is cancelled too. Every open order's id is
    checked with ``check_order_id`` before the first cancel. An order the history lists more
    than once is cancelled and returned once. A cancel's answer is not read, so only a failed
    request counts as a failed cancel. Any other exception propagates at once, without the
    ids cancelled so far.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.

    Returns:
        The open orders, as read before cancelling, when every cancel succeeded.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits, and nothing is sent;
            or an open order's id fails ``check_order_id``, and nothing is cancelled.
        IncompleteResponseError: An open order has no ``id``; nothing is cancelled.
        CancelAllError: At least one cancel raised a ``RequestFailedError``; it is raised
            after the last cancel, chained to the first failure.
        RequestFailedError: A page's request failed; nothing is cancelled.
        UnreadableFieldError: An order holds a value the model can't read.
    """
    history = yield from list_stock_orders(state, account_number=account_number)
    # Paging over a history that changes during the read may list an order twice; a second
    # cancel would be refused and report a cancelled order as failed.
    open_by_id: dict[str, StockOrder] = {}
    for order in history:
        if is_open(order):
            open_by_id.setdefault(_open_order_id(order), order)
    cancelled: list[str] = []
    failed: list[str] = []
    first_failure: RequestFailedError | None = None
    for order_id in open_by_id:
        try:
            yield from request(state, "POST", _cancel_url(order_id))
        except RequestFailedError as error:
            failed.append(order_id)
            if first_failure is None:
                first_failure = error
        else:
            cancelled.append(order_id)
    if first_failure is not None:
        raise CancelAllError(
            cancelled_ids=cancelled, failed_ids=failed, first_failure=first_failure
        )
    return list(open_by_id.values())


def _open_order_id(order: StockOrder) -> str:
    """Return the id an open order is cancelled by, checked as ``cancel_order`` checks one.

    Raises:
        IncompleteResponseError: The order has no id.
        ValueError: The id holds a character other than an ASCII letter, a digit or ``-``.
    """
    if order.id is None:
        raise IncompleteResponseError("id", subject=ORDERS_URL)
    return check_order_id(order.id)


def _cancel_url(order_id: str) -> str:
    return f"{ORDERS_URL}{order_id}/cancel/"
