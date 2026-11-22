"""The open option orders, the cancel and the cancel-all routines.

An order is open when its ``cancel_url`` is present; the URL is only read, never
requested: every cancel is a POST to ``OPTION_ORDERS_URL`` plus the order's checked id.
Only cancel-all catches a request failure: a failed cancel's, so it can try the rest.
Cancel-all reads the whole history, while the open-order read keeps to the window.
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
from greenrobin_stocks._request import CancelAllError, RequestFailedError, request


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
    answer = yield from request(state, "POST", _cancel_url(checked))
    if answer is None or answer == {}:
        return None
    return build_option_order(answer)


def cancel_open_option_orders(
    state: ClientState, *, account_number: str | None = None
) -> Routine[list[OptionOrder]]:
    """Cancel every open order by its id, in order, each once, whatever the others' outcome.

    The open orders are read from the whole history, not the open-order window. Every open
    order must have an id before the first POST is sent; the model has already checked that
    each id present is a UUID. A cancel's answer is not read, so only a failed request
    counts as a failed cancel.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.

    Returns:
        The open orders, as read before cancelling, when every cancel succeeded.

    Raises:
        IncompleteResponseError: An open order has no id; nothing is cancelled.
        CancelAllError: At least one cancel raised a ``RequestFailedError``; it is raised
            after the last cancel, chained to the first failure.
    """
    orders = yield from list_option_orders(state, account_number=account_number)
    open_orders = [order for order in orders if order.cancel_url is not None]
    ids: list[str] = []
    for order in open_orders:
        if order.id is None:
            raise IncompleteResponseError("id", subject=OPTION_ORDERS_URL)
        ids.append(order.id)
    cancelled: list[str] = []
    failed: list[str] = []
    first_failure: RequestFailedError | None = None
    for order_id in ids:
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
    return open_orders


def _cancel_url(order_id: str) -> str:
    return f"{OPTION_ORDERS_URL}{order_id}/cancel/"
