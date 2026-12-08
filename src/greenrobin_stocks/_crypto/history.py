"""The crypto order history, open-order, details and cancel routines, and the id check.

Each read or cancel is a routine over a client's ``ClientState``, composed with
``yield from``. :func:`read_orders` reads the whole history; an order's
``currency_pair_id`` is the ``id`` of a pair ``greenrobin_stocks._crypto.reads.read_pairs``
returns. A history field reads ``None`` whether Robinhood left it out or sent ``null``.

An order is open when its ``cancel_url`` is set, whatever its ``state``; the URL is only
read, never requested. No routine logs, retries or remembers an answer. Every cancel reads its
reply with ``order_of_reply``: one it can't read, or a non-empty object with no order id, is a
request failure, since Robinhood may have cancelled the order. :func:`cancel_open_orders` says
how cancel-all handles a failed cancel and an open order it can't read. The history, open-order
and cancel-all routines read the crypto account listing first, which refuses a login with
several crypto accounts.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._crypto.models import CryptoOrder
from greenrobin_stocks._crypto.placement import ORDERS_URL, order_of_reply
from greenrobin_stocks._crypto.reads import checked_path_id, is_path_segment, read_account_entries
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

# What an unreadable reply to a cancel's POST says Robinhood may have done, the start of
# its error's detail.
CANCELLED_OUTCOME = "the cancel may have been accepted"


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
    return checked_path_id(order_id, "order_id", "order")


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
            object with no order id. Robinhood may have cancelled it, and ``body`` holds the
            reply.
    """
    url = order_cancel_url(order_id)
    answer = yield from exchange(state, "POST", url, params=None, json=None, data=None, hooked=True)
    if answer.value is None or answer.value == {}:
        return None
    return order_of_reply(answer, url=url, outcome=CANCELLED_OUTCOME)


def cancel_order(state: ClientState, order_id: object) -> Routine[CryptoOrder | None]:
    """Cancel one order by its id, checked before the request, as ``send_cancel`` does."""
    return (yield from send_cancel(state, checked_order_id(order_id)))


def cancel_open_orders(state: ClientState) -> Routine[list[CryptoOrder]]:
    """Cancel every open order it can name, once each, carrying on past a failed cancel.

    An open order whose record can't be built, or whose id can't name an order, is counted
    and not cancelled; an id read twice is cancelled once. A ``RequestFailedError`` from
    ``send_cancel`` is a failed cancel; any other exception stops the run and propagates with
    ``_stopped_note``'s note. Only an ``Exception`` gets the note: a ``KeyboardInterrupt`` or
    a task cancellation mostly arrives while a request is out, where the driver sees it and
    closes the routine.

    Returns:
        The open orders read before cancelling, each once, as first read, when every open
        order was cancelled.

    Raises:
        CancelAllError: At least one cancel raised a ``RequestFailedError``, or at least one
            open order was counted; it is raised after the last cancel, chained to the first
            failed cancel or, when none failed, to an ``UnexpectedResponseError`` for the
            open-order read.
        MultipleProductAccountsError: The crypto account listing holds more than one account;
            no cancel is sent.
    """
    yield from read_account_entries(state)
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
                    cancelled=len(cancelled),
                    failed=len(failed),
                    untried=len(order_ids) - position - 1,
                    uncancelled=uncancelled,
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


def _stopped_note(*, cancelled: int, failed: int, untried: int, uncancelled: int) -> str:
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
