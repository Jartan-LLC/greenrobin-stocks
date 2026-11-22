"""The crypto order history, open-order, details and cancel routines, and the id check.

Each read or cancel is a routine over a client's ``ClientState``, composed with
``yield from``. :func:`read_orders` reads the whole history; an order's
``currency_pair_id`` is the ``id`` of a pair ``greenrobin_stocks._crypto.reads.read_pairs``
returns. A history field reads ``None`` whether Robinhood left it out or sent ``null``;
whether ``fees`` was absent or ``null`` is ``"fees" in order.raw``.

An order is open when its ``cancel_url`` is set, whatever its ``state``; the URL is only
read, never requested. No routine reads the crypto account, logs, retries or remembers an
answer. Every cancel reads its reply with ``order_of_reply``: one it can't read, or a
non-empty object with no order id, is a request failure, since Robinhood may have cancelled
the order. Cancel-all catches a failed cancel's exception, so it can try the rest, and any
other a cancel raises, to note how far the run got before raising it again. It counts, rather
than cancels, an open order whose id or record it can't read, so one such order, which
Robinhood may keep listing, never stops the others' cancels.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto.models import CryptoOrder
from greenrobin_stocks._crypto.placement import ORDERS_URL, order_of_reply
from greenrobin_stocks._crypto.reads import is_path_segment
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._request import (
    CancelAllError,
    JSONValue,
    RequestFailedError,
    UnexpectedResponseError,
    paginate,
    request,
)
from greenrobin_stocks._request.entries import exchange
from greenrobin_stocks._request.errors import uncancelled_text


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


def read_orders(state: ClientState) -> Routine[list[CryptoOrder]]:
    """Read every crypto order, from every page, in Robinhood's order."""
    items = yield from paginate(state, ORDERS_URL)
    return [build(CryptoOrder, item) for item in items]


def read_open_orders(state: ClientState) -> Routine[list[CryptoOrder]]:
    """Read the orders whose ``cancel_url`` is set, in order, from every page of the history.

    Only the items that may be open are built, so a closed order a field can't read is
    skipped; one that may be open and can't be read raises, once every page is read.
    """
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
    """Read one order by its id, checked before the request."""
    checked = checked_order_id(order_id)
    answer = yield from request(state, "GET", order_url(checked))
    return build(CryptoOrder, answer)


def send_cancel(state: ClientState, order_id: str) -> Routine[CryptoOrder | None]:
    """Cancel the order ``order_id``, already checked, with one body-less POST.

    Returns:
        The order Robinhood sends back; ``None`` for an empty answer: no body, or ``{}``.

    Raises:
        UnexpectedResponseError: The reply can't be read as an order, or is a non-empty
            object with no order id. Robinhood may have cancelled it, so this is a
            ``RequestFailedError`` and ``body`` holds the reply.
    """
    url = order_cancel_url(order_id)
    answer = yield from exchange(state, "POST", url, params=None, json=None, data=None, hooked=True)
    if answer.value is None or answer.value == {}:
        return None
    return order_of_reply(answer, url=url, outcome="the cancel may have been accepted")


def cancel_order(state: ClientState, order_id: object) -> Routine[CryptoOrder | None]:
    """Cancel one order by its id, checked before the request, as ``send_cancel`` does."""
    return (yield from send_cancel(state, checked_order_id(order_id)))


def cancel_open_orders(state: ClientState) -> Routine[list[CryptoOrder]]:
    """Cancel every open order it can name, by its id, in order, each once, whatever the others'.

    An open order whose record can't be built, or whose id can't name an order, is counted
    and not cancelled; an id read twice is cancelled once. Each cancel is ``send_cancel``'s,
    so a reply it refuses is a failed cancel, as is a 2xx answer that isn't JSON. Any other
    exception stops the run at once and propagates with a note saying the cancel it stopped
    may have been accepted, counting the orders cancelled, failed and not attempted, pointing
    to ``get_all_open_crypto_orders``, and giving the orders counted; it names no order id.
    Only an ``Exception`` is noted: a ``KeyboardInterrupt`` or a task cancellation mostly
    arrives while a request is out, where the driver sees it and closes the routine, so it
    carries no note.

    Returns:
        The open orders read before cancelling, each once, as first read, when every open
        order was cancelled.

    Raises:
        CancelAllError: At least one cancel raised a ``RequestFailedError``, or at least one
            open order was counted; it is raised after the last cancel, chained to the first
            failure, or when none failed to an ``UnexpectedResponseError`` for the read.
    """
    items = yield from paginate(state, ORDERS_URL)
    unique: dict[str, CryptoOrder] = {}
    uncancelled = 0
    for item in filter(_may_be_open, items):
        try:
            order = build(CryptoOrder, item)
        except UnreadableFieldError:
            uncancelled += 1
            continue
        if order.id is None or not is_path_segment(order.id):
            uncancelled += 1
            continue
        unique.setdefault(order.id, order)
    cancelled: list[str] = []
    failed: list[str] = []
    first_failure: RequestFailedError | None = None
    order_ids = list(unique)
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
                    len(cancelled), len(failed), len(order_ids) - position - 1, uncancelled
                )
            )
            raise
        else:
            cancelled.append(order_id)
    if first_failure is None and uncancelled:
        first_failure = UnexpectedResponseError(
            method="GET", url=ORDERS_URL, detail="open orders that can't be cancelled"
        )
    if first_failure is not None:
        raise CancelAllError(
            cancelled_ids=cancelled,
            failed_ids=failed,
            first_failure=first_failure,
            uncancelled=uncancelled,
        )
    return list(unique.values())


def _stopped_note(cancelled: int, failed: int, untried: int, uncancelled: int) -> str:
    """Return the note for an error that stopped cancel-all: how many orders had each outcome.

    It names no order id, because exception text keeps order ids out (``docs/logging.md``),
    as ``CancelAllError``'s message does, so it points to the open orders instead.
    """
    note = (
        "Cancel-all stopped during a cancel, which may have been accepted."
        f" Cancelled: {cancelled}. Failed: {failed}. Not attempted: {untried}."
        " Call get_all_open_crypto_orders to see which orders still stand."
    )
    if uncancelled:
        note += f" {uncancelled_text(uncancelled)}."
    return note
