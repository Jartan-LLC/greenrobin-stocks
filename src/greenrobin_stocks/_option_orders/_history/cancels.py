"""The open option orders, the cancel and the cancel-all routines.

Robinhood's ``cancel_url`` is only read, never requested: every cancel is a POST to
``OPTION_ORDERS_URL`` plus the order's checked id. :func:`cancel_open_option_orders` states
cancel-all's rules.
"""

from collections.abc import Iterable, Mapping

from greenrobin_stocks._accounts import check_order_id
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import UnreadableFieldError
from greenrobin_stocks._option_orders._history.models import OptionOrder
from greenrobin_stocks._option_orders._history.vocabulary import (
    OPTION_ORDERS_URL,
    build_option_order,
    list_option_order_items,
    order_of_reply,
)
from greenrobin_stocks._option_orders._history.window import open_window_start
from greenrobin_stocks._request import (
    CancelAllError,
    JSONValue,
    RequestFailedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request.entries import exchange
from greenrobin_stocks._request.errors import uncancelled_text

_CANCELLED_OUTCOME = "the cancel may have been accepted"


def list_open_option_orders(
    state: ClientState, *, account_number: str | None = None
) -> Routine[list[OptionOrder]]:
    """Read the open orders among those updated inside the open-order window.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.

    Returns:
        The open orders, as :func:`build_open_orders` builds them.
    """
    start = open_window_start(state.clock.now())
    items = yield from list_option_order_items(
        state, account_number=account_number, start_date=start
    )
    return build_open_orders(items)


def build_open_orders(items: Iterable[JSONValue]) -> list[OptionOrder]:
    """Build the open orders among the list's items, in the order received.

    An order is open while Robinhood gives it a ``cancel_url``: an item is skipped when its
    ``cancel_url`` is absent, ``null`` or ``""``, which the model reads as none. Only the
    other items are built, so a closed order the model can't read stops nothing, while the
    open-order read and cancel-all still agree on which orders are open. An item that isn't
    an object, or whose ``cancel_url`` isn't a string, can't be shown closed, so it is built
    and refused here; cancel-all counts it instead.

    Raises:
        UnreadableFieldError: An item kept isn't an object or holds a field the model can't
            read.
    """
    return [build_option_order(item) for item in items if not _shown_closed(item)]


def _shown_closed(item: JSONValue) -> bool:
    if not isinstance(item, Mapping):
        return False
    cancel_url = item.get("cancel_url")
    return cancel_url is None or cancel_url == ""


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

    The open orders are read from the whole history, not the open-order window, and every
    page is read before the first POST. Only the items :func:`build_open_orders` would keep
    are built. An open order with no id, or one the model can't read, can't be cancelled by
    id, so it is counted and the others are still cancelled; the model reads only a UUID as
    an id, so an id that can't name an order makes its record unreadable. An order the
    history lists more than once is cancelled and returned once. Each cancel is sent with
    :func:`send_cancel`, so a failed request and a success reply that holds no order with an
    id both count as a failed cancel. Any other exception stops the run at once and
    propagates with a note saying the cancel it stopped may have been accepted, counting the
    orders cancelled, failed and not attempted, and giving the orders counted. Only an
    ``Exception`` is noted: a ``KeyboardInterrupt`` or a task cancellation mostly arrives
    while a request is out, where the driver sees it and closes the routine, so it carries no
    note.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.

    Returns:
        The open orders, as read before cancelling, when every cancel succeeded.

    Raises:
        UnexpectedResponseError: Given an ``account_number``, an open order the model can
            read has another ``account_number`` or none; ``body`` holds the order, and nothing
            is cancelled.
        CancelAllError: At least one cancel raised a ``RequestFailedError``, an
            ``UnexpectedResponseError`` for a reply that holds no order with an id included,
            or an open order had no id or couldn't be read; it is raised after the last
            cancel, chained to the first failure, and ``uncancelled`` counts those orders.
    """
    items = yield from list_option_order_items(state, account_number=account_number)
    open_by_id, uncancelled = _named_open_orders(items, account_number)
    ids = list(open_by_id)
    cancelled: list[str] = []
    failed: list[str] = []
    first_failure: RequestFailedError | None = None
    # This loop and _stopped_note repeat the stock and crypto cancel-alls', and
    # _refuse_other_accounts the stock one's, rather than share a helper with them, so a
    # change to these rules belongs in each copy.
    for position, order_id in enumerate(ids):
        try:
            yield from send_cancel(state, order_id)
        except RequestFailedError as error:
            failed.append(order_id)
            if first_failure is None:
                first_failure = error
        except Exception as error:
            error.add_note(
                _stopped_note(len(cancelled), len(failed), len(ids) - position - 1, uncancelled)
            )
            raise
        else:
            cancelled.append(order_id)
    if uncancelled and first_failure is None:
        first_failure = UnexpectedResponseError(
            method="GET", url=OPTION_ORDERS_URL, detail="open orders that can't be cancelled"
        )
    if first_failure is not None:
        raise CancelAllError(
            cancelled_ids=cancelled,
            failed_ids=failed,
            first_failure=first_failure,
            uncancelled=uncancelled,
        )
    return list(open_by_id.values())


def _named_open_orders(
    items: Iterable[JSONValue], account_number: str | None
) -> tuple[dict[str, OptionOrder], int]:
    """Build the open orders cancel-all can name, by id, and count the open ones it can't.

    An open item the model can't read, or an open order with no id, is counted. Given an
    ``account_number``, every open order built is checked against it first.

    Raises:
        UnexpectedResponseError: An open order built isn't in ``account_number``.
    """
    readable: list[OptionOrder] = []
    uncancelled = 0
    for item in items:
        if _shown_closed(item):
            continue
        try:
            readable.append(build_option_order(item))
        except UnreadableFieldError:
            uncancelled += 1
    if account_number is not None:
        _refuse_other_accounts(readable, account_number)
    # Paging over a history that changes during the read may list an order twice; a second
    # cancel would be refused and report a cancelled order as failed.
    open_by_id: dict[str, OptionOrder] = {}
    for order in readable:
        if order.id is None:
            uncancelled += 1
        else:
            open_by_id.setdefault(order.id, order)
    return open_by_id, uncancelled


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


def _stopped_note(cancelled: int, failed: int, untried: int, uncancelled: int) -> str:
    """Count, for an error that stopped cancel-all during a cancel, the orders of each outcome.

    The note names no order id: it is printed with the traceback, and exception messages keep
    order ids out, as ``CancelAllError``'s does.
    """
    note = (
        "Cancel-all stopped during a cancel, which may have been accepted."
        f" Cancelled: {cancelled}. Failed: {failed}. Not attempted: {untried}."
        " Read the open orders (get_all_open_option_orders) to see which still stand."
    )
    if uncancelled:
        note += f" {uncancelled_text(uncancelled)}."
    return note


def _cancel_url(order_id: str) -> str:
    return f"{OPTION_ORDERS_URL}{order_id}/cancel/"
