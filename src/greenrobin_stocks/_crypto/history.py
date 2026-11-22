"""The crypto order history, open-order, details and cancel routines, and the id check.

Each read or cancel is a routine over a client's ``ClientState``, composed with
``yield from``. :func:`read_orders` reads the whole history; an order's
``currency_pair_id`` is the ``id`` of a pair ``greenrobin_stocks._crypto.reads.read_pairs``
returns. A history field reads ``None`` whether Robinhood left it out or sent ``null``;
whether ``fees`` was absent or ``null`` is ``"fees" in order.raw``.

An order is open when its ``cancel_url`` is set, whatever its ``state``; the URL is only
read, never requested. No routine reads the crypto account, logs, retries or remembers an
answer. Two catch an exception: cancel-all a failed cancel's, so it can try the rest, and the
one-order cancel a reply it can't read, which becomes a request failure since Robinhood may
have cancelled the order.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto.models import CryptoOrder
from greenrobin_stocks._crypto.placement import ORDERS_URL
from greenrobin_stocks._crypto.reads import is_path_segment
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._request import (
    CancelAllError,
    RequestFailedError,
    UnexpectedResponseError,
    paginate,
    request,
)
from greenrobin_stocks._request.entries import exchange


def order_url(order_id: str) -> str:
    """Return the URL of the order ``order_id``."""
    return f"{ORDERS_URL}{order_id}/"


def order_cancel_url(order_id: str) -> str:
    """Return the URL that cancels the order ``order_id``."""
    return f"{ORDERS_URL}{order_id}/cancel/"


def checked_order_id(order_id: object) -> str:
    """Return ``order_id`` unchanged when it can name one order.

    Raises:
        TypeError: ``order_id`` isn't a ``str``.
        ValueError: ``order_id`` is empty or holds a character other than an ASCII letter,
            a digit or ``-``.
    """
    if not isinstance(order_id, str):
        msg = f"order_id must be a str, not {type(order_id).__name__}"
        raise TypeError(msg)
    if not is_path_segment(order_id):
        msg = f"order_id must be a Robinhood order id, not {order_id!r}"
        raise ValueError(msg)
    return order_id


def open_order_id(order: CryptoOrder) -> str:
    """Return the id an open order is cancelled by.

    Raises:
        UnexpectedResponseError: The order has no id, or one that can't name an order.
    """
    if order.id is None or not is_path_segment(order.id):
        raise UnexpectedResponseError(
            method="GET", url=ORDERS_URL, body=order.raw, detail="open order has no usable id"
        )
    return order.id


def read_orders(state: ClientState) -> Routine[list[CryptoOrder]]:
    """Read every crypto order, from every page, in Robinhood's order."""
    items = yield from paginate(state, ORDERS_URL)
    return [build(CryptoOrder, item) for item in items]


def read_open_orders(state: ClientState) -> Routine[list[CryptoOrder]]:
    """Read the orders whose ``cancel_url`` is set, in order, from the whole history."""
    orders = yield from read_orders(state)
    return [order for order in orders if order.cancel_url is not None]


def read_order(state: ClientState, order_id: object) -> Routine[CryptoOrder]:
    """Read one order by its id, checked before the request."""
    checked = checked_order_id(order_id)
    answer = yield from request(state, "GET", order_url(checked))
    return build(CryptoOrder, answer)


def cancel_order(state: ClientState, order_id: object) -> Routine[CryptoOrder | None]:
    """Cancel one order by its id with one body-less POST; ``None`` for an empty answer.

    Raises:
        UnexpectedResponseError: The reply can't be read as an order. Robinhood may have
            cancelled it, so this is a ``RequestFailedError`` and ``body`` holds the reply.
    """
    checked = checked_order_id(order_id)
    url = order_cancel_url(checked)
    answer = yield from exchange(state, "POST", url, params=None, json=None, data=None, hooked=True)
    if answer.value is None or answer.value == {}:
        return None
    try:
        return build(CryptoOrder, answer.value)
    except UnreadableFieldError as error:
        raise UnexpectedResponseError(
            method="POST",
            url=url,
            status=answer.status,
            body=answer.value,
            detail=f"the cancel may have been accepted, but its reply can't be read: {error}",
        ) from error


def cancel_open_orders(state: ClientState) -> Routine[list[CryptoOrder]]:
    """Cancel every open order by its id, in order, each once, whatever the others' outcome.

    Every open order's id is checked before the first POST. A cancel's answer is not read,
    so only a failed request counts as a failed cancel.

    Returns:
        The open orders, as read before cancelling, when every cancel succeeded.

    Raises:
        CancelAllError: At least one cancel raised a ``RequestFailedError``; it is raised
            after the last cancel, chained to the first failure.
    """
    orders = yield from read_open_orders(state)
    ids = [open_order_id(order) for order in orders]
    cancelled: list[str] = []
    failed: list[str] = []
    first_failure: RequestFailedError | None = None
    for order_id in ids:
        try:
            yield from request(state, "POST", order_cancel_url(order_id))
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
    return orders
