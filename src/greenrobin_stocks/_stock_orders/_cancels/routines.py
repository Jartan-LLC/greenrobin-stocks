"""The open-orders read, the cancel and cancel-all, as routines both clients run.

Requests leave only through the accounts slot's ``read_accounts_asked``, history's
``list_order_items`` and the request path's ``exchange``. Every caller input is checked before
the routine's first request. The single cancel sends through ``_orders``' ``noted_cancel``, so
a failure Robinhood may have acted on carries the cancel note; cancel-all's cancels go through
:func:`send_cancel`, bare, since the run counts their failures. Both read a success reply with
history's ``order_of_reply``: one that holds no order with an id raises
``UnexpectedResponseError``, since the cancel may have been accepted. Cancel-all reads the
whole history, names its open orders with :func:`_sort_open_orders` and hands them to
``_orders.cancel_all``'s run, which checks their accounts, sends each cancel and notes how many
orders were cancelled, failed, not attempted and not named on an exception that stops it. Every
other request or page failure propagates as the request path raised it.
"""

from collections.abc import Iterable

from greenrobin_stocks._accounts import (
    AccountsAsked,
    account_url_number,
    checked_account_numbers,
    read_accounts_asked,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._orders.cancel_all import (
    CancelAllNames,
    CancelAllProgress,
    OpenOrders,
    run,
    sort_open_orders,
)
from greenrobin_stocks._orders.cancels import cancel_reply, noted_cancel
from greenrobin_stocks._orders.ids import check_order_id
from greenrobin_stocks._orders.window import open_window_start
from greenrobin_stocks._request import JSONValue
from greenrobin_stocks._request.entries import exchange
from greenrobin_stocks._stock_orders._history import (
    ORDERS_URL,
    StockOrder,
    build_stock_order,
    by_account_asked,
    in_listed_spelling,
    list_order_items,
    order_of_reply,
    order_url,
)

_CANCEL_ALL = CancelAllNames(
    method="cancel_all_stock_orders",
    account_number=True,
    read="get_all_stock_orders",
    still_open="still have a cancel URL",
    caveat="history",
    orders_url=ORDERS_URL,
)


def open_orders(state: ClientState, account_number: object) -> Routine[list[StockOrder]]:
    """Read the orders updated inside the open-order window that can still be cancelled.

    Args:
        state: The client's state; its clock gives the window's start.
        account_number: ``None`` for the default account, one number, or a sequence of them.

    Returns:
        The orders whose ``cancel`` is set, in the order of the accounts given, each account's
        records in Robinhood's order; ``[]`` for none.

    Raises:
        TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; nothing is sent.
        ValueError: A number isn't ASCII letters and digits, or the sequence is empty, and nothing
            is sent; or a number isn't one of the listed accounts, or matches two of them only when
            letter case is ignored.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        RequestFailedError: A request failed.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts, or an open order is of an account not asked for, or names none.
        UnreadableFieldError: An open order holds a field the model can't read, or the listing
            holds an entry ``read_accounts_asked`` can't read.
    """
    numbers = checked_account_numbers(account_number)
    start = open_window_start(state.clock.now())
    accounts = yield from read_accounts_asked(state, numbers)
    items = yield from list_order_items(state, accounts.asked, start_date=start)
    return by_account_asked(
        [
            (sent, in_listed_spelling(build_stock_order(item), accounts))
            for sent, item in items
            if is_open(item)
        ],
        accounts,
    )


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
        RequestFailedError: The cancel failed; only a 401 resends it. Once the POST was sent,
            a failure other than a 4xx refusal (a 408 and a 409 included) carries the note that
            the cancel may have been accepted.
        UnexpectedResponseError: As ``cancel_reply`` raises it, with no note.
    """
    url = _cancel_url(check_order_id(order_id))
    post = exchange(state, "POST", url, params=None, json=None, data=None, hooked=True)
    return (yield from noted_cancel(post, url, order_of_reply))


def send_cancel(state: ClientState, order_id: str) -> Routine[StockOrder | None]:
    """Send cancel-all's cancel of a checked order id with one body-less POST, and read its reply.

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
            cancelled the order, and ``body`` holds the reply.
    """
    url = _cancel_url(order_id)
    answer = yield from exchange(state, "POST", url, params=None, json=None, data=None, hooked=True)
    return cancel_reply(answer, url, order_of_reply)


def cancel_all(
    state: ClientState, account_number: object, *, progress: CancelAllProgress
) -> Routine[list[StockOrder]]:
    """Cancel every open order it can name, in the order read, each once, whatever the others do.

    The account listing is read, then the whole history of every account asked, every page,
    before the first cancel, with no open-order window. An open order the model can't read,
    with no id, or with an id ``check_order_id`` refuses is counted, not cancelled. Every open
    order the model reads must be of an account asked for, or nothing is cancelled. A cancel
    that raises a ``RequestFailedError`` counts as failed; any other ``Exception`` from a
    cancel stops the run and propagates with a note counting each outcome. A
    ``KeyboardInterrupt`` or a task cancellation gets the same note from the method's guard
    around this routine, which reads ``progress``.

    Args:
        state: The client's state.
        account_number: ``None`` for the default account, one number, or a sequence of them.
        progress: The call's progress, which the run updates around each cancel.

    Returns:
        The open orders, as read before cancelling, when every cancel succeeded and every
        open order could be named.

    Raises:
        TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; nothing is sent.
        ValueError: A number isn't ASCII letters and digits, or the sequence is empty, and nothing
            is sent; or a number isn't one of the listed accounts, or matches two of them only when
            letter case is ignored, and nothing is cancelled.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several
            and marks none or several as the default; nothing is cancelled.
        UnreadableFieldError: The listing holds an entry ``read_accounts_asked`` can't
            read; nothing is cancelled.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or an open order is of an account not asked for, or names none, and
            ``body`` holds the order. Nothing is cancelled.
        CancelAllError: A cancel raised a ``RequestFailedError``, or an open order couldn't be
            named; raised after the last cancel, chained to the first failed cancel, or with
            none, to an ``UnexpectedResponseError`` whose ``body`` holds the records not
            cancelled.
        RequestFailedError: A page's request failed; nothing is cancelled.
    """
    numbers = checked_account_numbers(account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    items = yield from list_order_items(state, accounts.asked)
    open_orders = _sort_open_orders(items, accounts)
    return (yield from run(state, open_orders, send_cancel, _CANCEL_ALL, progress))


def _sort_open_orders(
    items: Iterable[tuple[tuple[str, ...], JSONValue]], accounts: AccountsAsked
) -> OpenOrders[StockOrder]:
    """Sort the open orders listed into those cancel-all can name and those it can't.

    Returns:
        The open orders by usable id, in the order read, each once; the account of every open
        order the model reads, one with no usable id included, for the account check; and the
        records of the open orders the model can't read, with no id, or with an id
        ``sort_open_orders`` refuses, each once.
    """
    return sort_open_orders(
        ((sent, item) for sent, item in items if is_open(item)),
        build=lambda item: in_listed_spelling(build_stock_order(item), accounts),
        order_id=lambda order: order.id,
        account=lambda order: account_url_number(order.account),
        listed=accounts.listed,
    )


def _cancel_url(order_id: str) -> str:
    return order_url(order_id) + "cancel/"
