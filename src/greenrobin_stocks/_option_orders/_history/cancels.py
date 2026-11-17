"""The open option orders, the cancel and the cancel-all routines.

An order is open when its ``cancel_url`` is present; the URL is only read, never
requested: every cancel is a POST to ``OPTION_ORDERS_URL`` plus the order's checked id.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import IncompleteResponseError
from greenrobin_stocks._option_orders._history.models import OptionOrder
from greenrobin_stocks._option_orders._history.vocabulary import (
    OPTION_ORDERS_URL,
    build_option_order,
    check_option_order_id,
    list_option_orders,
)
from greenrobin_stocks._option_orders._history.window import open_window_start
from greenrobin_stocks._request import request


def list_open_option_orders(
    state: ClientState, *, account_number: str | None = None
) -> Routine[list[OptionOrder]]:
    """Read the open orders among those updated inside the open-order window.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.

    Returns:
        The orders whose ``cancel_url`` is present, in the order received.
    """
    start = open_window_start(state.clock.now())
    orders = yield from list_option_orders(state, account_number=account_number, start_date=start)
    return [order for order in orders if order.cancel_url is not None]


def cancel_one_option_order(state: ClientState, order_id: str) -> Routine[OptionOrder | None]:
    """Cancel one option order by its id, with one body-less POST.

    Args:
        state: The client's state.
        order_id: The order's id, checked before the POST.

    Returns:
        ``None`` for an empty answer, else the order Robinhood sent back.
    """
    checked = check_option_order_id(order_id)
    answer = yield from request(state, "POST", f"{OPTION_ORDERS_URL}{checked}/cancel/")
    if answer is None or answer == {}:
        return None
    return build_option_order(answer)


def cancel_open_option_orders(
    state: ClientState, *, account_number: str | None = None
) -> Routine[list[OptionOrder]]:
    """Cancel every open order by its id, in the order read; the first failure stops the rest.

    Every open order must have an id before the first POST is sent.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.

    Returns:
        The open orders, as read before cancelling.

    Raises:
        IncompleteResponseError: An open order has no id; nothing is cancelled.
    """
    orders = yield from list_open_option_orders(state, account_number=account_number)
    ids: list[str] = []
    for order in orders:
        if order.id is None:
            raise IncompleteResponseError("id")
        ids.append(order.id)
    for order_id in ids:
        yield from cancel_one_option_order(state, order_id)
    return orders
