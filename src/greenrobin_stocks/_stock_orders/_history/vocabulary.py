"""The stock-order vocabulary: the orders URL, order builds and reads, and the reply reader.

Cancels, placement and tax-lot sells use it, so every stock-order area reads and judges an order
by one rule.
"""

from collections.abc import Iterable, Sequence
from typing import Final

from greenrobin_stocks._accounts import (
    AccountsAsked,
    account_of_read,
    account_url_number,
    asked_account_number,
    checked_account_numbers,
    read_accounts_asked,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._inputs.time_input import check_instant
from greenrobin_stocks._models.base import build, set_at_construction
from greenrobin_stocks._orders.ids import check_order_id
from greenrobin_stocks._orders.reads import order_of_read
from greenrobin_stocks._request import JSONValue, paginate
from greenrobin_stocks._request.entries import Answer, exchange, reply_record
from greenrobin_stocks._stock_orders._history.models import StockOrder

ORDERS_URL: Final = "https://api.robinhood.com/orders/"
# The most accounts a live read showed one request answering with every account's orders.
ACCOUNTS_PER_REQUEST: Final = 12


def order_url(order_id: str) -> str:
    """Return the URL that one order's read and cancel send to.

    Args:
        order_id: The order's id, already checked.

    Returns:
        ``ORDERS_URL``, the id and a slash.
    """
    return f"{ORDERS_URL}{order_id}/"


def build_stock_order(payload: object) -> StockOrder:
    """Read an order Robinhood sent, from a list, a one-order read, a placement or a cancel.

    Its ``account_number`` is spelled as its ``account`` URL spells it; a read that checks the
    order against the listing passes it to :func:`in_listed_spelling`.

    Args:
        payload: The order, as parsed from JSON.

    Returns:
        The order's model.

    Raises:
        UnreadableFieldError: ``payload`` isn't an object, or holds a field the model can't
            read.
    """
    order = build(StockOrder, payload)
    set_at_construction(order, _account_number=account_url_number(order.account))
    return order


def in_listed_spelling(order: StockOrder, accounts: AccountsAsked) -> StockOrder:
    """Set a just-built order's ``account_number`` to the listed spelling its number matches.

    The number is matched as ``asked_account_number`` matches it, so an order the read's
    account check keeps gets the spelling that check returns.

    Args:
        order: The order, as :func:`build_stock_order` built it.
        accounts: The accounts the read asked for, and the listing's numbers.

    Returns:
        ``order``, completed.
    """
    number = order.account_number
    if number is not None:
        number = asked_account_number(number, accounts.asked, accounts.listed)
    set_at_construction(order, _account_number=number)
    return order


def order_of_reply(answer: Answer, *, url: str, outcome: str) -> StockOrder:
    """Read the success reply to an order's or a cancel's POST as an order with an id.

    ``reply_record`` holds the rule.

    Args:
        answer: The POST's judged answer.
        url: The URL the POST was sent to.
        outcome: What Robinhood may have done and what to do about it, ending the error's
            message.

    Returns:
        The order the reply holds.

    Raises:
        UnexpectedResponseError: The reply can't be read as an order with an id; ``status`` and
            ``body`` are the reply's, ``body`` as received.
    """
    return reply_record(
        answer,
        build_stock_order,
        lambda order: order.id,
        url=url,
        record="an order",
        outcome=outcome,
    )


def read_stock_orders(
    state: ClientState, *, account_number: object = None, start_date: object = None
) -> Routine[list[StockOrder]]:
    """Check the arguments, then read the accounts' orders with ``list_stock_orders``.

    Both arguments are checked before the first request, the account listing's included.

    Args:
        state: The client's state.
        account_number: ``None`` for the default account, one number, or a sequence of them.
        start_date: Only orders updated at or after it, a point in time ``check_instant``
            accepts.

    Returns:
        Every order, as ``list_stock_orders`` returns them; ``[]`` for none.

    Raises:
        TypeError: An argument has the wrong type, such as a naive ``datetime``.
        ValueError: An argument's value is invalid, such as a number that isn't one of the
            listed accounts.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several
            and marks none or several as the default.
        RequestFailedError: A request failed.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts, or an order is of an account not asked for, or names none.
        UnreadableFieldError: An order or the account listing holds a value that can't be read.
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
        UnreadableFieldError: An order or the account listing holds a value that can't be read.
    """
    accounts = yield from read_accounts_asked(state, numbers)
    items = yield from list_order_items(state, accounts.asked, start_date=start_date)
    built = [(sent, in_listed_spelling(build_stock_order(item), accounts)) for sent, item in items]
    return by_account_asked(built, accounts)


def list_order_items(
    state: ClientState, accounts: Sequence[str], *, start_date: str | None = None
) -> Routine[list[tuple[tuple[str, ...], JSONValue]]]:
    """Read every page of the stock orders list of ``accounts``, each order as Robinhood sent it.

    It serves a caller that builds only some orders; ``list_stock_orders`` builds them all. At
    most ``ACCOUNTS_PER_REQUEST`` accounts go in one request. Callers check every value first: an
    empty one would go out as an empty filter, and whether Robinhood takes that as no filter is
    unknown.

    Args:
        state: The client's state.
        accounts: The account numbers, each in the listing's spelling, in the order given.
        start_date: Only orders updated at or after it, as ``check_instant`` writes it.

    Returns:
        Every order, each with the accounts its request named, for a caller to check the
        order against: each request's in Robinhood's order, the requests in the order of the
        accounts given; not grouped by account.

    Raises:
        RequestFailedError: A page's request failed; no partial list is returned.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts.
    """
    items: list[tuple[tuple[str, ...], JSONValue]] = []
    for first in range(0, len(accounts), ACCOUNTS_PER_REQUEST):
        batch = tuple(accounts[first : first + ACCOUNTS_PER_REQUEST])
        params = {"account_numbers": ",".join(batch)}
        if start_date is not None:
            params["updated_at[gte]"] = start_date
        items += [(batch, item) for item in (yield from paginate(state, ORDERS_URL, params=params))]
    return items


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
        ValueError: ``order_id`` is empty or holds a character other than an ASCII letter, a
            digit or ``-``.
        RequestFailedError: A request failed.
        RequestRefusedError: No order has that id (a 404).
        UnexpectedResponseError: Robinhood answered with an object that has no order id.
        UnreadableFieldError: The answer isn't a JSON object or holds a value a field can't read.
    """
    checked = check_order_id(order_id)
    url = order_url(checked)
    answer = yield from exchange(state, "GET", url, params=None, json=None, data=None)
    return order_of_read(answer, build_stock_order, url=url)
