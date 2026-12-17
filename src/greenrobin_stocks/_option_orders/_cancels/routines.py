"""The open option orders, the cancel and the cancel-all routines.

Robinhood's ``cancel_url`` is only read, never requested: every cancel is a POST to
``OPTION_ORDERS_URL`` plus the order's checked id. The single cancel sends through
``_orders``' ``noted_cancel``, so a failure Robinhood may have acted on carries the cancel note;
cancel-all's cancels are sent bare, since its failures are counted, not noted. Cancel-all
reads the whole history, names its open orders with :func:`_named_open_orders` and hands them
to ``_orders.cancel_all``'s run, which checks their accounts, sends each cancel and notes the
outcomes on an exception that stops it. ``Client.cancel_all_option_orders`` states
cancel-all's rules.
"""

from collections.abc import Iterable, Mapping, Sequence

from greenrobin_stocks._accounts import (
    AccountsAsked,
    checked_account_numbers,
    read_accounts_asked,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._option_orders._history.models import OptionOrder
from greenrobin_stocks._option_orders._history.vocabulary import (
    OPTION_ORDERS_URL,
    build_option_order,
    check_order_accounts,
    list_option_order_items,
    order_of_reply,
)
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

_CANCEL_ALL = CancelAllNames(
    method="cancel_all_option_orders",
    account_number=True,
    read="get_all_option_orders",
    still_open="still have a cancel_url",
    caveat="history",
    orders_url=OPTION_ORDERS_URL,
)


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
        TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``.
        ValueError: A number isn't ASCII letters and digits, or the sequence is empty; or a
            number isn't one of the listed accounts, or matches two of them only when letter
            case is ignored.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        RequestFailedError: A request failed.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts, or an open order is of an account not asked for, or names none.
        UnreadableFieldError: The listing holds an entry ``read_accounts_asked`` can't read,
            or an open order holds a field the model can't read.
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

    Args:
        state: The client's state.
        order_id: The order's id, checked before the POST.

    Returns:
        ``None`` when Robinhood answers with no body or ``{}``; otherwise the order it sent.

    Raises:
        RequestFailedError: The cancel failed; only a 401 resends it. Once the POST was sent,
            a failure other than a 4xx refusal (a 408 and a 409 included) carries the note that
            the cancel may have been accepted.
        UnexpectedResponseError: As ``noted_cancel`` raises it, with no note.
    """
    url = _cancel_url(check_order_id(order_id))
    post = exchange(state, "POST", url, params=None, json=None, data=None, hooked=True)
    return (yield from noted_cancel(post, url, order_of_reply))


def send_cancel(state: ClientState, order_id: str) -> Routine[OptionOrder | None]:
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


def cancel_open_option_orders(
    state: ClientState,
    *,
    account_number: str | Sequence[str] | None = None,
    progress: CancelAllProgress,
) -> Routine[list[OptionOrder]]:
    """Cancel every open order once, by its id: ``cancel_all_option_orders``'s routine.

    ``Client.cancel_all_option_orders`` states the rules a caller sees. ``account_number`` is
    checked before the listing read, and every page of each asked account's whole history is
    read before the first POST; only the items :func:`build_open_orders` would keep are built,
    and an order listed twice is cancelled once. A record the model can't read, one whose id
    isn't a UUID included, is counted, as is an order with no id, and the run's
    ``sort_open_orders`` names no order by an id ``is_order_id`` refuses. An ``Exception`` from
    a cancel, other than a ``RequestFailedError``, stops the run and propagates with a note
    counting each outcome; a ``KeyboardInterrupt`` or a task cancellation gets the same note
    from the method's guard around this routine, which reads ``progress``.

    Args:
        state: The client's state.
        account_number: ``None`` for the default account, one number, or a sequence of them, as
            ``checked_account_numbers`` takes it.
        progress: The call's progress, which the run updates around each cancel.

    Returns:
        The open orders, as read before cancelling, when every cancel succeeded.

    Raises:
        TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; nothing is sent.
        ValueError: A number isn't ASCII letters and digits, or the sequence is empty, and nothing
            is sent; or a number isn't one of the listed accounts, or matches two of them only when
            letter case is ignored, and nothing is cancelled.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several
            and marks none or several as the default; nothing is cancelled.
        UnreadableFieldError: The listing holds an entry ``read_accounts_asked`` can't read;
            nothing is cancelled.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or an open order the model can read is of an account not asked for, or names
            none, and ``body`` holds the order. Nothing is cancelled.
        CancelAllError: At least one cancel raised a ``RequestFailedError``, an
            ``UnexpectedResponseError`` for a reply that holds no order with an id included,
            or an open order had no id or couldn't be read; it is raised after the last
            cancel, chained to the first failure, and ``uncancelled`` counts those orders.
            With no failed cancel, its ``body`` holds their records.
        RequestFailedError: A page's request failed; nothing is cancelled.
    """
    numbers = checked_account_numbers(account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    items = yield from list_option_order_items(state, accounts.asked)
    open_orders = _named_open_orders(items, accounts)
    return (yield from run(state, open_orders, send_cancel, _CANCEL_ALL, progress))


def _named_open_orders(
    items: Iterable[tuple[str, JSONValue]], accounts: AccountsAsked
) -> OpenOrders[OptionOrder]:
    """Sort the open orders listed into those cancel-all can name, by id, and those it can't.

    An open item the model can't read, or an open order with no id, is counted and its record
    kept. Every open order built is recorded with the account its read was for, which the run
    checks first: were Robinhood to ignore an account's filter, the run would cancel another
    account's orders.
    """
    return sort_open_orders(
        (((number,), item) for number, item in items if not _shown_closed(item)),
        build=build_option_order,
        order_id=lambda order: order.id,
        account=lambda order: order.account_number,
        listed=accounts.listed,
    )


def _cancel_url(order_id: str) -> str:
    return f"{OPTION_ORDERS_URL}{order_id}/cancel/"
