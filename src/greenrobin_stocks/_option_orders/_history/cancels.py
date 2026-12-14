"""The open option orders, the cancel and the cancel-all routines.

Robinhood's ``cancel_url`` is only read, never requested: every cancel is a POST to
``OPTION_ORDERS_URL`` plus the order's checked id. The single cancel's POST runs inside
``noting_outcome``, so a failure Robinhood may have acted on carries the cancel note;
cancel-all's cancels are sent bare, since its failures are counted, not noted.
``Client.cancel_all_option_orders`` states cancel-all's rules.
"""

from collections.abc import Iterable, Mapping, Sequence

from greenrobin_stocks._accounts import (
    AccountsAsked,
    check_order_id,
    checked_account_numbers,
    read_accounts_asked,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import UnreadableFieldError
from greenrobin_stocks._option_orders._history.models import OptionOrder
from greenrobin_stocks._option_orders._history.vocabulary import (
    OPTION_ORDERS_URL,
    build_option_order,
    check_order_accounts,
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
from greenrobin_stocks._request.entries import (
    CANCEL_OUTCOME,
    Answer,
    exchange,
    noting_outcome,
)
from greenrobin_stocks._request.errors import uncancelled_text


def list_open_option_orders(
    state: ClientState, *, account_number: str | Sequence[str] | None = None
) -> Routine[list[OptionOrder]]:
    """Read each asked account's open orders among those updated inside the open-order window.

    Args:
        state: The client's state.
        account_number: ``None`` for the default account, one number, or a sequence of them, as
            ``checked_account_numbers`` takes it; checked before the listing read.

    Returns:
        The open orders, as :func:`build_open_orders` builds them, account by account in the
        order asked.

    Raises:
        UnexpectedResponseError: An open order is of an account not asked for, or names none.
    """
    numbers = checked_account_numbers(account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    start = open_window_start(state.clock.now())
    items = yield from list_option_order_items(state, accounts.asked, start_date=start)
    orders = build_open_orders(items)
    check_order_accounts(orders, accounts)
    return [order for _, order in orders]


def build_open_orders(items: Iterable[tuple[str, JSONValue]]) -> list[tuple[str, OptionOrder]]:
    """Build the open orders among the list's items, in the order received, each with its account.

    An order is open while it has a ``cancel_url``: an item whose ``cancel_url`` is absent,
    ``null`` or ``""`` is skipped before it is built, so a closed order the model can't read
    stops nothing. An item that isn't an object, or whose ``cancel_url`` isn't a string, can't
    be shown closed, so it is built and refused.

    Raises:
        UnreadableFieldError: An item kept isn't an object or holds a field the model can't
            read.
    """
    return [(number, build_option_order(item)) for number, item in items if not _shown_closed(item)]


def _shown_closed(item: JSONValue) -> bool:
    if not isinstance(item, Mapping):
        return False
    cancel_url = item.get("cancel_url")
    return cancel_url is None or cancel_url == ""


def cancel_one_option_order(state: ClientState, order_id: str) -> Routine[OptionOrder | None]:
    """Check an option order's id, then cancel it with one body-less POST and read its reply.

    The POST runs inside ``noting_outcome``; its reply is read outside it, so an unreadable
    reply, whose message already ends with the outcome, gets no second, duplicate note.

    Args:
        state: The client's state.
        order_id: The order's id, checked before the POST.

    Returns:
        ``None`` when Robinhood answers with no body or ``{}``; otherwise the order it sent.

    Raises:
        RequestFailedError: The cancel failed; only a 401 resends it. Once the POST was sent,
            a failure other than a 4xx refusal (a 408 and a 409 included) carries the note that
            the cancel may have been accepted.
        UnexpectedResponseError: As :func:`send_cancel` raises it.
    """
    checked = check_order_id(order_id)
    url = _cancel_url(checked)
    answer = yield from noting_outcome(
        exchange(state, "POST", url, params=None, json=None, data=None, hooked=True),
        url,
        CANCEL_OUTCOME,
    )
    return _cancel_reply(answer, url)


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
            cancelled the order, and ``body`` holds the reply.
    """
    url = _cancel_url(order_id)
    answer = yield from exchange(state, "POST", url, params=None, json=None, data=None, hooked=True)
    return _cancel_reply(answer, url)


def _cancel_reply(answer: Answer, url: str) -> OptionOrder | None:
    """Read a cancel's success reply: ``None`` for no body or ``{}``, else the order it holds."""
    if answer.value is None or answer.value == {}:
        return None
    return order_of_reply(answer, url=url, outcome=CANCEL_OUTCOME)


def cancel_open_option_orders(
    state: ClientState, *, account_number: str | Sequence[str] | None = None
) -> Routine[list[OptionOrder]]:
    """Cancel every open order once, by its id: ``cancel_all_option_orders``'s routine.

    ``Client.cancel_all_option_orders`` states the rules a caller sees. ``account_number`` is
    checked before the listing read, and every page of each asked account's whole history is
    read before the first POST; only the items :func:`build_open_orders` would keep are built,
    and an order listed twice is cancelled once. The model reads only a UUID as an id, so
    every POST names an order: a record with another id is unreadable and counted. A
    ``KeyboardInterrupt`` or a task cancellation gets no note: it mostly arrives while a
    request is out, where the driver closes the routine.

    Args:
        state: The client's state.
        account_number: ``None`` for the default account, one number, or a sequence of them, as
            ``checked_account_numbers`` takes it.

    Returns:
        The open orders, as read before cancelling, when every cancel succeeded.

    Raises:
        UnexpectedResponseError: An open order the model can read is of an account not asked
            for, or names none; ``body`` holds the order, and nothing is cancelled.
        CancelAllError: At least one cancel raised a ``RequestFailedError``, an
            ``UnexpectedResponseError`` for a reply that holds no order with an id included,
            or an open order had no id or couldn't be read; it is raised after the last
            cancel, chained to the first failure, and ``uncancelled`` counts those orders.
    """
    numbers = checked_account_numbers(account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    items = yield from list_option_order_items(state, accounts.asked)
    open_by_id, uncancelled = _named_open_orders(items, accounts)
    ids = list(open_by_id)
    cancelled: list[str] = []
    failed: list[str] = []
    first_failure: RequestFailedError | None = None
    # This loop and _stopped_note copy the stock and crypto cancel-alls', and the account guard
    # in _named_open_orders copies the stock one's _refuse_other_accounts, so a change to these
    # rules belongs in each copy.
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
    items: Iterable[tuple[str, JSONValue]], accounts: AccountsAsked
) -> tuple[dict[str, OptionOrder], int]:
    """Build the open orders cancel-all can name, by id, and count the open ones it can't.

    An open item the model can't read, or an open order with no id, is counted. Every open
    order built is first checked against the account its read was for: were Robinhood to
    ignore an account's filter, the run would cancel another account's orders.

    Raises:
        UnexpectedResponseError: An open order built is of another account than its read was
            for, or names none; ``body`` holds the order, and the message names no account.
    """
    readable: list[tuple[str, OptionOrder]] = []
    uncancelled = 0
    for number, item in items:
        if _shown_closed(item):
            continue
        try:
            readable.append((number, build_option_order(item)))
        except UnreadableFieldError:
            uncancelled += 1
    check_order_accounts(
        readable, accounts, record="an open order", outcome="; no order was cancelled"
    )
    # Paging over a history that changes during the read may list an order twice; a second
    # cancel would be refused and report a cancelled order as failed.
    open_by_id: dict[str, OptionOrder] = {}
    for _, order in readable:
        if order.id is None:
            uncancelled += 1
        else:
            open_by_id.setdefault(order.id, order)
    return open_by_id, uncancelled


def _stopped_note(cancelled: int, failed: int, untried: int, uncancelled: int) -> str:
    """Count, for an error that stopped cancel-all during a cancel, the orders of each outcome.

    The note names no order id: it is printed with the traceback, and exception messages keep
    order ids out, as ``CancelAllError``'s does.
    """
    note = (
        "Cancel-all stopped during a cancel, which may have been accepted."
        f" Cancelled: {cancelled}. Failed: {failed}. Not attempted: {untried}."
        " Run cancel_all_option_orders again with the same account_number to cancel the rest,"
        " or read get_all_option_orders with the same account_number for the orders that still"
        " have a cancel_url."
    )
    if uncancelled:
        note += f" {uncancelled_text(uncancelled)}."
    return note


def _cancel_url(order_id: str) -> str:
    return f"{OPTION_ORDERS_URL}{order_id}/cancel/"
