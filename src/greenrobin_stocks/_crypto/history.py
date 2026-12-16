"""The crypto order history, open-order, details and cancel routines.

Each read or cancel is a routine over a client's ``ClientState``, composed with
``yield from``. :func:`read_orders` reads the whole history; an order's
``currency_pair_id`` is the ``id`` of a pair ``greenrobin_stocks._crypto.reads.read_pairs``
returns. A history field reads ``None`` whether Robinhood left it out or sent ``null``.

An order is open when its ``cancel_url`` is set, whatever its ``state``; the URL is only
read, never requested. The package docstring states what no routine does. The single cancel
sends through ``_orders``' ``noted_cancel``, so a failure Robinhood may have acted on carries the
cancel note; cancel-all's cancels go through :func:`send_cancel`, bare. Every cancel reads its
reply with ``order_of_reply``: one it can't read, or a non-empty object with no order id, is a
request failure, since Robinhood may have cancelled the order. :func:`cancel_open_orders` reads
and names the open orders and hands them to ``_orders.cancel_all``'s run, which says how
cancel-all handles a failed cancel, an open order it can't read and an exception that stops it.
The history, open-order and cancel-all routines read the crypto account listing first, which
refuses a login with several crypto accounts.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto.models import CryptoOrder
from greenrobin_stocks._crypto.orders import (
    ORDERS_URL,
    order_cancel_url,
    order_of_reply,
    order_url,
)
from greenrobin_stocks._crypto.reads import read_account_entries
from greenrobin_stocks._models.base import build
from greenrobin_stocks._orders.cancel_all import (
    CancelAllNames,
    CancelAllProgress,
    run,
    sort_open_orders,
)
from greenrobin_stocks._orders.cancels import cancel_reply, noted_cancel
from greenrobin_stocks._orders.ids import check_order_id
from greenrobin_stocks._orders.reads import order_of_read
from greenrobin_stocks._request import JSONValue, paginate
from greenrobin_stocks._request.entries import exchange

_CANCEL_ALL = CancelAllNames(
    method="cancel_all_crypto_orders",
    account_number=False,
    read="get_all_open_crypto_orders",
    still_open="still stand",
    caveat=None,
    orders_url=ORDERS_URL,
)


def read_orders(state: ClientState) -> Routine[list[CryptoOrder]]:
    """Read the crypto account listing, then every crypto order, in Robinhood's order."""
    yield from read_account_entries(state)
    items = yield from paginate(state, ORDERS_URL)
    return [build(CryptoOrder, item) for item in items]


def read_open_orders(state: ClientState) -> Routine[list[CryptoOrder]]:
    """Read the orders whose ``cancel_url`` is set, in order, from every page of the history.

    Only the items that may be open are built, so a closed order a field can't read is
    skipped; one that may be open and can't be read raises, once every page is read.
    """
    yield from read_account_entries(state)
    items = yield from paginate(state, ORDERS_URL)
    return [build(CryptoOrder, item) for item in items if _may_be_open(item)]


def _may_be_open(item: JSONValue) -> bool:
    """Tell whether a history item may be an open order, before it is built.

    An item is closed when it is an object whose ``cancel_url`` is absent, ``null`` or
    ``""``, the values the model reads as ``None``. Any other item may be open: one that
    isn't an object, or whose ``cancel_url`` isn't text, is built so that it raises rather
    than skip what may be an open order.
    """
    return not isinstance(item, dict) or item.get("cancel_url") not in (None, "")


def read_order(state: ClientState, order_id: object) -> Routine[CryptoOrder]:
    """Read one order by its id, checked before the request.

    Raises:
        UnexpectedResponseError: Robinhood answered with an object that has no order id, as
            ``order_of_read`` says.
    """
    url = order_url(check_order_id(order_id))
    answer = yield from exchange(state, "GET", url, params=None, json=None, data=None)
    return order_of_read(answer, lambda value: build(CryptoOrder, value), url=url)


def send_cancel(state: ClientState, order_id: str) -> Routine[CryptoOrder | None]:
    """Send cancel-all's cancel of the order ``order_id``, already checked, with one body-less POST.

    Returns:
        The order Robinhood sends back; ``None`` for an empty answer: no body, or ``{}``.

    Raises:
        UnexpectedResponseError: The reply can't be read as an order, or is a non-empty
            object with no order id. Robinhood may have cancelled it, and ``body`` holds the
            reply.
    """
    url = order_cancel_url(order_id)
    answer = yield from exchange(state, "POST", url, params=None, json=None, data=None, hooked=True)
    return cancel_reply(answer, url, order_of_reply)


def cancel_order(state: ClientState, order_id: object) -> Routine[CryptoOrder | None]:
    """Cancel one order by its id, checked before the request, with one body-less POST.

    Returns:
        The order Robinhood sends back; ``None`` for an empty answer: no body, or ``{}``.

    Raises:
        RequestFailedError: The cancel failed; only a 401 resends it. Once the POST was sent,
            a failure carries the note that the cancel may have been accepted unless it is a 4xx
            refusal other than a 408 or a 409.
        UnexpectedResponseError: As ``cancel_reply`` raises it, with no note.
    """
    url = order_cancel_url(check_order_id(order_id))
    post = exchange(state, "POST", url, params=None, json=None, data=None, hooked=True)
    return (yield from noted_cancel(post, url, order_of_reply))


def cancel_open_orders(
    state: ClientState, *, progress: CancelAllProgress
) -> Routine[list[CryptoOrder]]:
    """Cancel every open order it can name, once each, carrying on past a failed cancel.

    An open order whose record can't be built, or whose id can't name an order, is counted
    and not cancelled; an id read twice is cancelled once. A ``RequestFailedError`` from
    ``send_cancel`` is a failed cancel; any other ``Exception`` stops the run and propagates
    with a note counting each outcome. A ``KeyboardInterrupt`` or a task cancellation gets the
    same note from the method's guard around this routine, which reads ``progress``.

    Args:
        state: The client's state.
        progress: The call's progress, which the run updates around each cancel.

    Returns:
        The open orders read before cancelling, each once, as first read, when every open
        order was cancelled.

    Raises:
        CancelAllError: At least one cancel raised a ``RequestFailedError``, or at least one
            open order was counted; it is raised after the last cancel, chained to the first
            failed cancel or, when none failed, to an ``UnexpectedResponseError`` for the
            open-order read whose ``body`` holds the records of the orders counted.
        MultipleProductAccountsError: The crypto account listing holds more than one account;
            no cancel is sent.
    """
    yield from read_account_entries(state)
    items = yield from paginate(state, ORDERS_URL)
    open_orders = sort_open_orders(
        (((), item) for item in items if _may_be_open(item)),
        build=lambda item: build(CryptoOrder, item),
        order_id=lambda order: order.id,
    )
    return (yield from run(state, open_orders, send_cancel, _CANCEL_ALL, progress))
