"""The open-orders read, the cancel and cancel-all, as routines both clients run.

Requests leave only through history's ``list_order_items`` and the request path's
``exchange``. Every caller input is checked before the routine's first request. Both cancels
send through :func:`send_cancel`, which reads a success reply with history's
``order_of_reply``: one that holds no order with an id raises ``UnexpectedResponseError``,
since the cancel may have been accepted. Only cancel-all catches an exception: an open order
the model can't read, or whose id fails the id check, which it counts as not cancelled; a
failed cancel's, so it can try the rest; any other a cancel raises, to note how many orders
were cancelled, failed, not attempted and not named before raising it again; and an open
order's ``account`` URL that ``httpx2`` can't parse, which its account check then refuses.
Every other request or page failure propagates as the request path raised it.
"""

from collections.abc import Iterable

import httpx2

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import UnreadableFieldError
from greenrobin_stocks._request import (
    CancelAllError,
    JSONValue,
    RequestFailedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request.entries import exchange
from greenrobin_stocks._request.errors import uncancelled_text
from greenrobin_stocks._stock_orders._cancels.window import window_start
from greenrobin_stocks._stock_orders._history import (
    ORDERS_URL,
    StockOrder,
    build_stock_order,
    check_order_id,
    list_order_items,
    order_of_reply,
)

_CANCELLED_OUTCOME = "the cancel may have been accepted"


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
        UnreadableFieldError: An open order holds a field the model can't read.
    """
    start = window_start(state.clock.now())
    items = yield from list_order_items(state, account_number=account_number, start_date=start)
    return [build_stock_order(item) for item in items if is_open(item)]


def is_open(item: JSONValue) -> bool:
    """Tell whether a listed order is open: Robinhood still gives it a ``cancel`` URL.

    The open-order read and cancel-all both judge with it, so they agree on which orders are
    open, and a closed order the model can't read stops neither. Only an object whose
    ``cancel`` is absent, null or ``""`` is closed. Anything else counts as open, such as an
    item that isn't an object or a ``cancel`` that isn't a string: the open-order read refuses
    one the model can't read, and cancel-all counts it as an open order it couldn't cancel.
    An open order skipped as closed would stay working unseen.
    """
    return not isinstance(item, dict) or item.get("cancel") not in (None, "")


def cancel_order(state: ClientState, order_id: str) -> Routine[StockOrder | None]:
    """Check a stock order's id, then cancel it with one POST, resent only after a 401.

    Args:
        state: The client's state.
        order_id: The order's id.

    Returns:
        ``None`` when Robinhood answers with no body or ``{}``; otherwise the order it sent.

    Raises:
        TypeError: ``order_id`` isn't a ``str``; nothing is sent.
        ValueError: ``order_id`` is empty or holds a character other than an ASCII
            letter, a digit or ``-``; nothing is sent.
        RequestFailedError: The cancel failed; only a 401 resends it. A success reply that holds
            no order with an id raises ``UnexpectedResponseError``.
    """
    checked = check_order_id(order_id)
    return (yield from send_cancel(state, checked))


def send_cancel(state: ClientState, order_id: str) -> Routine[StockOrder | None]:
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


def cancel_all(state: ClientState, account_number: str | None) -> Routine[list[StockOrder]]:
    """Cancel every open order it can name, in the order read, each once, whatever the others do.

    The orders are read from the whole history, every page before the first cancel, with no
    open-order window, so an open order last updated before the window starts is cancelled too.
    Only the orders :func:`is_open` finds open are built into models. An open order the model
    can't read, with no id, or with an id that fails ``check_order_id`` can't be named in a
    cancel: it is counted, not cancelled, and the run goes on with the rest. Given an
    ``account_number``, every open order the model reads, one with no usable id included, must
    then name that account, or nothing is cancelled. An order the history lists more than once
    is cancelled, counted and returned once. Each cancel is sent with :func:`send_cancel`, so a
    failed request and a success reply that holds no order with an id both count as a failed
    cancel. Any other exception stops the run at once and propagates with a note saying the
    cancel it stopped may have been accepted and counting the orders cancelled, failed, not
    attempted and not cancellable. Only an ``Exception`` is noted: a ``KeyboardInterrupt`` or a task
    cancellation mostly arrives while a request is out, where the driver sees it and closes the
    routine, so it carries no note.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.

    Returns:
        The open orders, as read before cancelling, when every cancel succeeded and every
        open order could be named.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        UnexpectedResponseError: Given an ``account_number``, an open order's ``account``
            isn't that account's URL; ``body`` holds the order, and nothing is cancelled.
        CancelAllError: At least one cancel raised a ``RequestFailedError``, an
            ``UnexpectedResponseError`` for a reply that holds no order with an id included,
            or an open order wasn't cancelled because its id or record can't be read; it is
            raised after the last cancel, chained to the first failed cancel, or with none,
            to an ``UnexpectedResponseError`` whose ``body`` holds the records not cancelled.
        RequestFailedError: A page's request failed; nothing is cancelled.
    """
    items = yield from list_order_items(state, account_number=account_number)
    open_by_id, readable, uncancelled_records = _sort_open_orders(items)
    if account_number is not None:
        _refuse_other_accounts(readable, account_number)
    cancelled: list[str] = []
    failed: list[str] = []
    first_failure: RequestFailedError | None = None
    order_ids = list(open_by_id)
    for position, order_id in enumerate(order_ids):
        try:
            yield from send_cancel(state, order_id)
        except RequestFailedError as error:
            failed.append(order_id)
            if first_failure is None:
                first_failure = error
        except Exception as error:
            error.add_note(
                _stopped_note(
                    len(cancelled),
                    len(failed),
                    len(order_ids) - position - 1,
                    len(uncancelled_records),
                )
            )
            raise
        else:
            cancelled.append(order_id)
    if first_failure is None and uncancelled_records:
        first_failure = UnexpectedResponseError(
            method="GET",
            url=ORDERS_URL,
            body=uncancelled_records,
            detail="open orders that can't be cancelled",
        )
    if first_failure is not None:
        raise CancelAllError(
            cancelled_ids=cancelled,
            failed_ids=failed,
            first_failure=first_failure,
            uncancelled=len(uncancelled_records),
        )
    return list(open_by_id.values())


def _sort_open_orders(
    items: Iterable[JSONValue],
) -> tuple[dict[str, StockOrder], list[StockOrder], list[JSONValue]]:
    """Sort the open orders listed into those cancel-all can name and those it can't.

    Paging over a history that changes during the read may list an order twice: it is kept
    once, since a second cancel would be refused and report a cancelled order as failed, and
    a record kept twice would be counted twice.

    Returns:
        The open orders by checked id, in the order read; every open order the model reads,
        one with no usable id included, for the account check; and the records of the open
        orders the model can't read, with no id, or with an id ``check_order_id`` refuses.
    """
    by_id: dict[str, StockOrder] = {}
    readable: list[StockOrder] = []
    unnamed: list[JSONValue] = []
    for item in items:
        if not is_open(item):
            continue
        try:
            order = build_stock_order(item)
        except UnreadableFieldError:
            order = None
        else:
            readable.append(order)
        if order is not None and (order_id := _usable_id(order)) is not None:
            by_id.setdefault(order_id, order)
        elif item not in unnamed:
            unnamed.append(item)
    return by_id, readable, unnamed


def _usable_id(order: StockOrder) -> str | None:
    """Return the id an open order is cancelled by, or ``None`` when it has none it can use.

    An id is usable when ``check_order_id`` accepts it, as ``cancel_order`` checks one.
    """
    if order.id is None:
        return None
    try:
        return check_order_id(order.id)
    except ValueError:
        return None


def _stopped_note(cancelled: int, failed: int, untried: int, uncancelled: int) -> str:
    """Count, for an error that stopped cancel-all during a cancel, the orders of each outcome.

    The note names no order id: it is printed with the traceback, and exception messages keep
    order ids out, as ``CancelAllError``'s does.
    """
    note = (
        "Cancel-all stopped during a cancel, which may have been accepted."
        f" Cancelled: {cancelled}. Failed: {failed}. Not attempted: {untried}."
        " Run cancel_all_stock_orders again to cancel the rest, or read get_all_stock_orders"
        " for the orders that still have a cancel URL."
    )
    if uncancelled:
        note += f" {uncancelled_text(uncancelled)}."
    return note


def _refuse_other_accounts(orders: Iterable[StockOrder], account_number: str) -> None:
    """Refuse the run when an open order isn't in the account its orders were read for.

    The read asks Robinhood for that account's orders only; were it to ignore the filter, the
    run would cancel another account's orders. An order whose ``account`` isn't an
    ``/accounts/<number>/`` URL can't be shown to be in the account, so it is refused too. The
    message names no account number.

    Raises:
        UnexpectedResponseError: An order isn't in the account; ``body`` holds the order.
    """
    for order in orders:
        if _account_number(order) != account_number:
            raise UnexpectedResponseError(
                method="GET",
                url=ORDERS_URL,
                body=order.raw,
                detail="an open order isn't in the account asked for; no order was cancelled",
            )


def _account_number(order: StockOrder) -> str | None:
    """The number in an order's ``account`` URL when its path is ``/accounts/<number>/``."""
    try:
        path = "" if order.account is None else httpx2.URL(order.account).path
    except httpx2.InvalidURL:
        return None
    match [segment for segment in path.split("/") if segment]:
        case ["accounts", number]:
            return number
        case _:
            return None


def _cancel_url(order_id: str) -> str:
    return f"{ORDERS_URL}{order_id}/cancel/"
