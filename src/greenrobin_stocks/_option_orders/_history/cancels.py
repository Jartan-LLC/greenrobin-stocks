"""The open option orders, the cancel and the cancel-all routines.

An order is open when its ``cancel_url`` is present; the URL is only read, never
requested: every cancel is a POST to ``OPTION_ORDERS_URL`` plus the order's checked id.
Both cancels send through :func:`send_cancel`, which reads a success reply with the
vocabulary's ``order_of_reply``: one that holds no order with an id raises
``UnexpectedResponseError``, since the cancel may have been accepted. Only cancel-all catches
a failed cancel, so that it can try the rest. Cancel-all reads the whole history, while the
open-order read keeps to the window.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import IncompleteResponseError
from greenrobin_stocks._option_orders._history.models import OptionOrder
from greenrobin_stocks._option_orders._history.vocabulary import (
    OPTION_ORDERS_URL,
    check_option_order_id,
    list_option_orders,
    order_of_reply,
)
from greenrobin_stocks._option_orders._history.window import open_window_start
from greenrobin_stocks._request import CancelAllError, RequestFailedError
from greenrobin_stocks._request.entries import exchange

_CANCELLED_OUTCOME = "the cancel may have been accepted"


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
    """Check an option order's id, then cancel it with :func:`send_cancel`.

    Args:
        state: The client's state.
        order_id: The order's id, checked before the POST.

    Returns:
        ``None`` when Robinhood answers with no body or ``{}``; otherwise the order it sent.
    """
    checked = check_option_order_id(order_id)
    return (yield from send_cancel(state, checked))


def send_cancel(state: ClientState, order_id: str) -> Routine[OptionOrder | None]:
    """Send the cancel of a checked order id with one body-less POST and read its reply.

    Args:
        state: The client's state.
        order_id: The order's id, checked with ``check_option_order_id``.

    Returns:
        ``None`` when Robinhood answers with no body or ``{}``, its reply to an accepted
        cancel; otherwise the order it sent.

    Raises:
        RequestFailedError: The cancel failed; only a 401 resends it.
        UnexpectedResponseError: The success reply isn't a JSON object, holds a value a field
            can't read, or is a non-empty object with no order id. Robinhood may have
            cancelled the order, so this is a ``RequestFailedError``, and ``body`` holds the
            reply.
    """
    url = _cancel_url(order_id)
    answer = yield from exchange(state, "POST", url, params=None, json=None, data=None, hooked=True)
    if answer.value is None or answer.value == {}:
        return None
    return order_of_reply(answer, url=url, outcome=_CANCELLED_OUTCOME)


def cancel_open_option_orders(
    state: ClientState, *, account_number: str | None = None
) -> Routine[list[OptionOrder]]:
    """Cancel every open order by its id, in order, each once, whatever the others' outcome.

    The open orders are read from the whole history, not the open-order window. Every open
    order must have an id before the first POST is sent; the model has already checked that
    each id present is a UUID. Each cancel is sent with :func:`send_cancel`, so a failed
    request and a success reply that holds no order with an id both count as a failed
    cancel.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.

    Returns:
        The open orders, as read before cancelling, when every cancel succeeded.

    Raises:
        IncompleteResponseError: An open order has no id; nothing is cancelled.
        CancelAllError: At least one cancel raised a ``RequestFailedError``, an
            ``UnexpectedResponseError`` for a reply that holds no order with an id included;
            it is raised after the last cancel, chained to the first failure.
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
            yield from send_cancel(state, order_id)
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
