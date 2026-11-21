"""The crypto order history, open-order, details and cancel routines, and the id check.

Each read or cancel is a routine over a client's ``ClientState``, composed with
``yield from``. :func:`read_orders` is the routine the crypto order export runs with
``yield from``, beside ``greenrobin_stocks._crypto.reads.read_pairs``, to match each
order's ``currency_pair_id`` to a pair's ``id``. A history field reads ``None`` whether
Robinhood left it out or sent ``null``; whether ``fees`` was absent or ``null`` is
``"fees" in order.raw``.

An order is open when its ``cancel_url`` is set, whatever its ``state``; the URL is only
read, never requested. No routine reads the crypto account, catches a request's or a
model's exception, logs, retries or remembers an answer.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto.models import CryptoOrder
from greenrobin_stocks._crypto.placement import ORDERS_URL
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import UnexpectedResponseError, paginate, request

# Characters that would end the id's path segment, and the dot segments httpx2 resolves.
_SEPARATORS = ("/", "?", "#")
_DOT_SEGMENTS = (".", "..")


def order_url(order_id: str) -> str:
    """Return the URL of the order ``order_id``."""
    return f"{ORDERS_URL}{order_id}/"


def order_cancel_url(order_id: str) -> str:
    """Return the URL that cancels the order ``order_id``."""
    return f"{ORDERS_URL}{order_id}/cancel/"


def is_usable_order_id(order_id: str) -> bool:
    """Tell whether ``order_id`` can name one order in a URL path, as given.

    An empty id, one holding ``/``, ``?`` or ``#``, or exactly ``.`` or ``..`` would make
    the URL name another resource: the order list, or a path above it.
    """
    return (
        bool(order_id)
        and not any(separator in order_id for separator in _SEPARATORS)
        and order_id not in _DOT_SEGMENTS
    )


def checked_order_id(order_id: object) -> str:
    """Return ``order_id`` unchanged when it can name one order.

    Raises:
        TypeError: ``order_id`` isn't a ``str``.
        ValueError: ``order_id`` is empty, holds ``/``, ``?`` or ``#``, or is ``.`` or ``..``.
    """
    if not isinstance(order_id, str):
        msg = f"order_id must be a str, not {type(order_id).__name__}"
        raise TypeError(msg)
    if not is_usable_order_id(order_id):
        msg = f"order_id must be a Robinhood order id, not {order_id!r}"
        raise ValueError(msg)
    return order_id


def open_order_id(order: CryptoOrder) -> str:
    """Return the id an open order is cancelled by.

    Raises:
        UnexpectedResponseError: The order has no id, or one that can't name an order.
    """
    if order.id is None or not is_usable_order_id(order.id):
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
    """Cancel one order by its id with one body-less POST; ``None`` for an empty answer."""
    checked = checked_order_id(order_id)
    answer = yield from request(state, "POST", order_cancel_url(checked))
    if answer is None or answer == {}:
        return None
    return build(CryptoOrder, answer)


def cancel_open_orders(state: ClientState) -> Routine[list[CryptoOrder]]:
    """Cancel every open order by its id, in order; the first failure stops the rest.

    Every open order's id is checked before the first POST.

    Returns:
        The open orders, as read before cancelling.
    """
    orders = yield from read_open_orders(state)
    ids = [open_order_id(order) for order in orders]
    for order_id in ids:
        yield from cancel_order(state, order_id)
    return orders
