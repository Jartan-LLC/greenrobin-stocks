"""The stock-order vocabulary: orders URL, order-id check, model builds, reads and reply reader.

The orders list is read two ways: ``list_stock_orders`` builds every order, and
``list_order_items`` returns them as sent, each with the accounts its request named, for a
caller that builds only some. A caller that builds orders checks and groups them with
``by_account_asked``.

The order-id check is the tax-lot reads' own, imported from the accounts slot, so a stock
order id and a tax-lot order id are refused by one rule. Cancels, placement and tax-lot sells
call these. The routines check their inputs before their first request, keep nothing, and let
every request and page failure propagate as the request path raised it. ``order_of_reply``
reads the reply to an order's or a cancel's POST, so placement and both cancels judge a reply
by one rule.
"""

from collections.abc import Iterable, Sequence
from typing import Final

from greenrobin_stocks._accounts import (
    AccountsAsked,
    account_of_read,
    account_url_number,
    check_order_id,
    checked_account_numbers,
    read_accounts_asked,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._models.time_input import check_instant
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError, paginate, request
from greenrobin_stocks._request.entries import Answer
from greenrobin_stocks._stock_orders._history.models import StockOrder

ORDERS_URL: Final = "https://api.robinhood.com/orders/"
# The most accounts a live read showed one request answering with every account's orders.
ACCOUNTS_PER_REQUEST: Final = 12


def build_stock_order(payload: object) -> StockOrder:
    """Read an order Robinhood sent, from a list, a one-order read, a placement or a cancel.

    Args:
        payload: The order, as parsed from JSON.

    Returns:
        The order's model.

    Raises:
        UnreadableFieldError: ``payload`` isn't an object, or holds a field the model can't
            read.
    """
    return build(StockOrder, payload)


def order_of_reply(answer: Answer, *, url: str, outcome: str) -> StockOrder:
    """Read the success reply to an order's or a cancel's POST as an order with an id.

    Robinhood may have acted on the POST, so a reply that isn't one is a request failure,
    which a caller handling ``RequestFailedError`` already checks before trying again, and
    not an ``UnreadableFieldError``. A JSON object with no id, such as an error message sent
    with a success status, reads as an order whose fields are all ``None``; it isn't one, so
    it is refused too.

    Args:
        answer: The POST's judged answer.
        url: The URL the POST was sent to.
        outcome: What Robinhood may have done and what to do about it, ending the error's
            message.

    Returns:
        The order the reply holds.

    Raises:
        UnexpectedResponseError: The reply has no body, isn't a JSON object, holds a value a
            field can't read, or has no order id; ``status`` and ``body`` are the reply's,
            ``body`` ``""`` for no body.
    """
    try:
        order = build_stock_order(answer.value)
    except UnreadableFieldError as error:
        raise _unreadable_reply(answer, url, outcome, str(error)) from error
    if order.id is None:
        raise _unreadable_reply(answer, url, outcome, "it has no order id")
    return order


def _unreadable_reply(
    answer: Answer, url: str, outcome: str, reason: str
) -> UnexpectedResponseError:
    return UnexpectedResponseError(
        method="POST",
        url=url,
        status=answer.status,
        body="" if answer.value is None else answer.value,
        detail=f"the reply can't be read as an order ({reason}); {outcome}",
    )


def read_stock_orders(
    state: ClientState, *, account_number: object = None, start_date: object = None
) -> Routine[list[StockOrder]]:
    """Check the arguments, then read the accounts' orders with ``list_stock_orders``.

    Both arguments are checked before the first request, the account listing's included, so
    a refused one sends nothing.

    Args:
        state: The client's state.
        account_number: ``None`` for the default account, one number, or a sequence of them.
        start_date: Only orders updated at or after it, a point in time ``check_instant``
            accepts.

    Returns:
        Every order, in the order of the accounts given, each account's records in
        Robinhood's order; ``[]`` for none.

    Raises:
        TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``, or ``start_date``
            is a naive ``datetime`` or isn't a ``datetime``, ``datetime.date`` or ``str``; nothing
            is sent.
        ValueError: A number isn't ASCII letters and digits, the sequence is empty, or
            ``start_date`` is an empty or blank string or a ``datetime`` outside the years 1 to 9999
            in UTC, and nothing is sent; or a number isn't one of the listed accounts, or matches
            two of them only when letter case is ignored.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        RequestFailedError: A request failed.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts, or an order is of an account not asked for, or names none.
        UnreadableFieldError: An order holds a field the model can't read, or the listing
            holds an entry ``read_accounts_asked`` can't read.
    """
    numbers = checked_account_numbers(account_number)
    start = None if start_date is None else check_instant(start_date, "start_date")
    return (yield from list_stock_orders(state, numbers, start_date=start))


def list_stock_orders(
    state: ClientState,
    numbers: str | tuple[str, ...] | None,
    *,
    start_date: str | None = None,
) -> Routine[list[StockOrder]]:
    """Read the listing, then every page of the accounts' orders, each order as a model.

    Args:
        state: The client's state.
        numbers: ``checked_account_numbers``' result: ``None`` for the default account.
        start_date: Only orders updated at or after it, as ``check_instant`` writes it.

    Returns:
        Every order, in the order of the accounts given, each account's records in
        Robinhood's order; ``[]`` for none.

    Raises:
        ValueError: A number isn't one of the listed accounts, or matches two of them only
            when letter case is ignored.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        RequestFailedError: A request failed.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts, or an order is of an account not asked for, or names none.
        UnreadableFieldError: An order holds a field the model can't read, or the listing
            holds an entry ``read_accounts_asked`` can't read.
    """
    accounts = yield from read_accounts_asked(state, numbers)
    items = yield from list_order_items(state, accounts.asked, start_date=start_date)
    return by_account_asked([(sent, build_stock_order(item)) for sent, item in items], accounts)


def list_order_items(
    state: ClientState, accounts: Sequence[str] | None, *, start_date: str | None = None
) -> Routine[list[tuple[tuple[str, ...], JSONValue]]]:
    """Read every page of the stock orders list of ``accounts``, each order as Robinhood sent it.

    The accounts go in the ``account_numbers`` filter, comma-separated, at most
    ``ACCOUNTS_PER_REQUEST`` to a request; each request's pages are read before the next.
    Callers check every value first: an empty one would go out as an empty filter, and whether
    Robinhood takes that as no filter is unknown.

    Args:
        state: The client's state.
        accounts: The account numbers, each in the listing's spelling, in the order given;
            ``None`` sends one request with no account filter, the stock export's read.
        start_date: Only orders updated at or after it, as ``check_instant`` writes it.

    Returns:
        Every order, each with the accounts its request named, for a caller to check the
        order against: each request's in Robinhood's order, the requests in the order of the
        accounts given, at most ``ACCOUNTS_PER_REQUEST`` accounts each; not grouped by
        account.

    Raises:
        RequestFailedError: A page's request failed; no partial list is returned.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts.
    """
    items: list[tuple[tuple[str, ...], JSONValue]] = []
    for batch in _batches(accounts):
        params = {} if batch is None else {"account_numbers": ",".join(batch)}
        if start_date is not None:
            params["updated_at[gte]"] = start_date
        page_items = yield from paginate(state, ORDERS_URL, params=params or None)
        items += [(tuple(batch or ()), item) for item in page_items]
    return items


def _batches(accounts: Sequence[str] | None) -> list[Sequence[str] | None]:
    """Split ``accounts`` into requests of at most ``ACCOUNTS_PER_REQUEST``; ``None`` is one."""
    if accounts is None:
        return [None]
    return [
        accounts[first : first + ACCOUNTS_PER_REQUEST]
        for first in range(0, len(accounts), ACCOUNTS_PER_REQUEST)
    ]


def by_account_asked(
    orders: Iterable[tuple[tuple[str, ...], StockOrder]], accounts: AccountsAsked
) -> list[StockOrder]:
    """Check each order is of an account its request named, then group the orders by account.

    Args:
        orders: The orders a read built, each with the accounts its request named.
        accounts: The accounts the read asked for, and the listing's numbers.

    Returns:
        The orders, in the order of the accounts asked, each account's in the order given.

    Raises:
        UnexpectedResponseError: An order is of another account than its request named, or
            its ``account`` isn't an account URL; ``body`` holds the order, and the message
            names no account.
    """
    placed: list[tuple[int, StockOrder]] = []
    for sent, order in orders:
        number = order_account_of_read(order, accounts.listed, sent, record="an order")
        placed.append((accounts.asked.index(number), order))
    # A request names up to ACCOUNTS_PER_REQUEST accounts and answers their orders together;
    # the stable sort groups them by account, each account's kept in Robinhood's order.
    return [order for _, order in sorted(placed, key=lambda pair: pair[0])]


def order_account_of_read(
    order: StockOrder,
    listed: Sequence[str],
    sent: tuple[str, ...],
    *,
    record: str,
    outcome: str = "",
) -> str:
    """Return the account an order's ``account`` URL names, as ``account_of_read`` checks it.

    Raises:
        UnexpectedResponseError: ``account`` isn't an account URL, or names another account
            than ``sent``, the accounts the order's request named.
    """
    return account_of_read(
        account_url_number(order.account),
        listed,
        sent,
        record=record,
        url=ORDERS_URL,
        body=order.raw,
        outcome=outcome,
    )


def read_stock_order(state: ClientState, order_id: str) -> Routine[StockOrder]:
    """Read one stock order, with one request, after checking its id.

    Args:
        state: The client's state.
        order_id: The order's id.

    Returns:
        The order's model.

    Raises:
        TypeError: ``order_id`` isn't a ``str``.
        ValueError: ``order_id`` is empty or holds a character other than an ASCII
            letter, a digit or ``-``.
        RequestFailedError: A request failed.
        RequestRefusedError: No order has that id (a 404).
        UnreadableFieldError: The order holds a field the model can't read.
    """
    checked = check_order_id(order_id)
    value = yield from request(state, "GET", f"{ORDERS_URL}{checked}/")
    return build_stock_order(value)
