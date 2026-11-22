"""The open option orders, the cancel and the cancel-all routines.

An order is open when its ``cancel_url`` is present; the URL is only read, never
requested: every cancel is a POST to ``OPTION_ORDERS_URL`` plus the order's checked id.
Both cancels send through :func:`send_cancel`, which reads a success reply with the
vocabulary's ``order_of_reply``: one that holds no order with an id raises
``UnexpectedResponseError``, since the cancel may have been accepted. Only cancel-all catches
an exception: a failed cancel's, so it can try the rest, and any other a cancel raises, to
note how far the run got before raising it again. Cancel-all reads the whole history, while
the open-order read keeps to the window. Given an account, cancel-all raises before any cancel
when an open order read isn't in that account.
"""

from collections.abc import Iterable

from greenrobin_stocks._accounts import check_order_id
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import IncompleteResponseError
from greenrobin_stocks._option_orders._history.models import OptionOrder
from greenrobin_stocks._option_orders._history.vocabulary import (
    OPTION_ORDERS_URL,
    list_option_orders,
    order_of_reply,
)
from greenrobin_stocks._option_orders._history.window import open_window_start
from greenrobin_stocks._request import CancelAllError, RequestFailedError, UnexpectedResponseError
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
    return [order for order in orders if is_open(order)]


def is_open(order: OptionOrder) -> bool:
    """Tell whether an order is open: Robinhood still gives it a ``cancel_url``.

    The open-orders read and cancel-all both filter with it, so they agree on which orders
    are open.
    """
    return order.cancel_url is not None


def cancel_one_option_order(state: ClientState, order_id: str) -> Routine[OptionOrder | None]:
    """Check an option order's id, then cancel it with :func:`send_cancel`.

    Args:
        state: The client's state.
        order_id: The order's id, checked before the POST.

    Returns:
        ``None`` when Robinhood answers with no body or ``{}``; otherwise the order it sent.
    """
    checked = check_order_id(order_id)
    return (yield from send_cancel(state, checked))


def send_cancel(state: ClientState, order_id: str) -> Routine[OptionOrder | None]:
    """Send the cancel of a checked order id with one body-less POST and read its reply.

    Args:
        state: The client's state.
        order_id: The order's id, checked with ``check_order_id``.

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
    each id present is a UUID. An order the history lists more than once is cancelled and
    returned once. Each cancel is sent with :func:`send_cancel`, so a failed
    request and a success reply that holds no order with an id both count as a failed
    cancel. Any other exception stops the run at once and propagates with a note saying the
    cancel it stopped may have been accepted and counting the orders cancelled, failed and not
    attempted. Only an ``Exception`` is noted: a ``KeyboardInterrupt`` or a task
    cancellation mostly arrives while a request is out, where the driver sees it and closes
    the routine, so it carries no note.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.

    Returns:
        The open orders, as read before cancelling, when every cancel succeeded.

    Raises:
        IncompleteResponseError: An open order has no id; nothing is cancelled.
        UnexpectedResponseError: Given an ``account_number``, an open order's
            ``account_number`` isn't that one; ``body`` holds the order, and nothing is
            cancelled.
        CancelAllError: At least one cancel raised a ``RequestFailedError``, an
            ``UnexpectedResponseError`` for a reply that holds no order with an id included;
            it is raised after the last cancel, chained to the first failure.
    """
    orders = yield from list_option_orders(state, account_number=account_number)
    # Paging over a history that changes during the read may list an order twice; a second
    # cancel would be refused and report a cancelled order as failed.
    open_by_id: dict[str, OptionOrder] = {}
    for order in orders:
        if not is_open(order):
            continue
        if order.id is None:
            raise IncompleteResponseError("id", subject=OPTION_ORDERS_URL)
        open_by_id.setdefault(order.id, order)
    if account_number is not None:
        _refuse_other_accounts(open_by_id.values(), account_number)
    ids = list(open_by_id)
    cancelled: list[str] = []
    failed: list[str] = []
    first_failure: RequestFailedError | None = None
    for position, order_id in enumerate(ids):
        try:
            yield from send_cancel(state, order_id)
        except RequestFailedError as error:
            failed.append(order_id)
            if first_failure is None:
                first_failure = error
        except Exception as error:
            error.add_note(_stopped_note(len(cancelled), len(failed), len(ids) - position - 1))
            raise
        else:
            cancelled.append(order_id)
    if first_failure is not None:
        raise CancelAllError(
            cancelled_ids=cancelled, failed_ids=failed, first_failure=first_failure
        )
    return list(open_by_id.values())


def _refuse_other_accounts(orders: Iterable[OptionOrder], account_number: str) -> None:
    """Refuse the run when an open order isn't in the account its orders were read for.

    The read asks Robinhood for that account's orders only; were it to ignore the filter, the
    run would cancel another account's orders. An order with no ``account_number`` can't be
    shown to be in the account, so it is refused too. The message names no account number.

    Raises:
        UnexpectedResponseError: An order isn't in the account; ``body`` holds the order.
    """
    for order in orders:
        if order.account_number != account_number:
            raise UnexpectedResponseError(
                method="GET",
                url=OPTION_ORDERS_URL,
                body=order.raw,
                detail="an open order isn't in the account asked for; no order was cancelled",
            )


def _stopped_note(cancelled: int, failed: int, untried: int) -> str:
    """Count, for an error that stopped cancel-all during a cancel, the orders of each outcome.

    The note names no order id: it is printed with the traceback, and exception messages keep
    order ids out, as ``CancelAllError``'s does.
    """
    return (
        "Cancel-all stopped during a cancel, which may have been accepted."
        f" Cancelled: {cancelled}. Failed: {failed}. Not attempted: {untried}."
        " Read the open orders (get_all_open_option_orders) to see which still stand."
    )


def _cancel_url(order_id: str) -> str:
    return f"{OPTION_ORDERS_URL}{order_id}/cancel/"
