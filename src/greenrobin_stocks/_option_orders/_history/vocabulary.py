"""The option-order vocabulary the sub-packages share to address, read and build orders.

The routines check their inputs before their first request, keep nothing, and let every
request and page failure propagate as the request path raised it. ``order_of_reply`` reads
the reply to every order and cancel POST, so each judges a reply by one rule.
"""

import datetime
from collections.abc import Iterable, Sequence
from typing import Final

from greenrobin_stocks._accounts import (
    AccountsAsked,
    account_of_read,
    check_order_id,
    checked_account_numbers,
    read_accounts_asked,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._models.time_input import check_instant
from greenrobin_stocks._option_orders._history.models import OptionOrder
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError, paginate, request
from greenrobin_stocks._request.entries import Answer

OPTION_ORDERS_URL: Final = "https://api.robinhood.com/options/orders/"


def build_option_order(payload: object) -> OptionOrder:
    """Read an option order Robinhood sent, from a list, a one-order read, a placement or a cancel.

    Args:
        payload: The order, as parsed from JSON.

    Returns:
        The order's model.

    Raises:
        UnreadableFieldError: ``payload`` isn't an object, or holds a field the model can't
            read.
    """
    return build(OptionOrder, payload)


def order_of_reply(answer: Answer, *, url: str, outcome: str) -> OptionOrder:
    """Read the success reply to an order's or a cancel's POST as an order with an id.

    A reply that isn't one raises ``UnexpectedResponseError``, never ``UnreadableFieldError``,
    by the API convention's rule for POST replies. An object with no id, such as an error sent
    with a success status, would otherwise build an order of ``None`` fields.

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
        order = build_option_order(answer.value)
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


def list_option_orders(
    state: ClientState,
    *,
    account_number: str | Sequence[str] | None = None,
    start_date: str | datetime.date | None = None,
) -> Routine[list[OptionOrder]]:
    """Read every page of each asked account's option orders, each order as a model.

    The arguments are checked before the account listing is read, so a refused one sends
    nothing.

    Args:
        state: The client's state.
        account_number: ``None`` for the default account, one number, or a sequence of them, as
            ``checked_account_numbers`` takes it.
        start_date: Only orders updated at or after it, as ``check_instant`` writes it.

    Returns:
        Every order, account by account in the order asked, each account's in Robinhood's
        order; ``[]`` for none.

    Raises:
        TypeError: An argument of a type ``checked_account_numbers`` or ``check_instant``
            refuses; nothing is sent.
        ValueError: A value either check refuses, and nothing is sent; or a number
            ``read_accounts_asked`` refuses after the listing read.
        DefaultAccountError: Without ``account_number``, the listing names no default.
        RequestFailedError: A request failed.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts, or an order is of an account not asked for, or names none.
        UnreadableFieldError: A listing entry ``read_accounts_asked`` can't read, or an
            order holds a field the model can't read.
    """
    numbers = checked_account_numbers(account_number)
    start = None if start_date is None else check_instant(start_date, "start_date")
    accounts = yield from read_accounts_asked(state, numbers)
    items = yield from list_option_order_items(state, accounts.asked, start_date=start)
    orders = [(number, build_option_order(item)) for number, item in items]
    check_order_accounts(orders, accounts)
    return [order for _, order in orders]


def list_option_order_items(
    state: ClientState, numbers: Sequence[str], *, start_date: str | None = None
) -> Routine[list[tuple[str, JSONValue]]]:
    """Read every page of each account's option orders, each order as Robinhood sent it.

    Each account is read on its own: a comma-separated ``account_numbers`` has come back
    holding one account's orders only. The open-order reads build only the items they keep,
    so a record they skip is never read into a model.

    Args:
        state: The client's state.
        numbers: The accounts to read, checked and in the listing's spelling, each sent as
            ``account_numbers``.
        start_date: Sent as ``updated_at[gte]`` when given, already checked.

    Returns:
        Every list item, as parsed from JSON, with the account its read was for, account by
        account in the order of ``numbers``, each account's in Robinhood's order; ``[]`` for
        none.

    Raises:
        RequestFailedError: A page's request failed; no partial list is returned.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts.
    """
    items: list[tuple[str, JSONValue]] = []
    for number in numbers:
        params = {"account_numbers": number}
        if start_date is not None:
            params["updated_at[gte]"] = start_date
        account_items = yield from paginate(state, OPTION_ORDERS_URL, params=params)
        items += [(number, item) for item in account_items]
    return items


def check_order_accounts(
    orders: Iterable[tuple[str, OptionOrder]],
    accounts: AccountsAsked,
    *,
    record: str = "an order",
    outcome: str = "",
) -> None:
    """Refuse an order that is of another account than the one its read was for, or names none.

    Each account is read with its filter; were Robinhood to ignore it, another account's
    orders would pass for the asked account's. An order's number is checked as
    ``account_of_read`` checks it, so a listed number spelled in another letter case counts as
    that account. The message names no account.

    Args:
        orders: The orders built, each with the account its read was for.
        accounts: The accounts asked and the listing's numbers, from the call's listing read.
        record: The order as the error names it.
        outcome: Text ending the error's detail.

    Raises:
        UnexpectedResponseError: An order is of another account than its read was for, or
            names none; ``body`` holds the order.
    """
    for number, order in orders:
        account_of_read(
            order.account_number,
            accounts.listed,
            (number,),
            record=record,
            url=OPTION_ORDERS_URL,
            body=order.raw,
            outcome=outcome,
        )


def read_option_order(state: ClientState, order_id: str) -> Routine[OptionOrder]:
    """Read one option order, with one request, after checking its id.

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
        UnreadableFieldError: The order holds a field the model can't read.
    """
    checked = check_order_id(order_id)
    value = yield from request(state, "GET", f"{OPTION_ORDERS_URL}{checked}/")
    return build_option_order(value)
