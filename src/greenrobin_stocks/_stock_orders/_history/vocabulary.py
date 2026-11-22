"""The stock-order vocabulary: orders URL, order-id check, model builds, reads and reply reader.

The orders list is read two ways: ``list_stock_orders`` builds every order, and
``list_order_items`` returns them as sent, for a caller that builds only some.

The order-id check is the tax-lot reads' own, imported from the accounts slot, so a stock
order id and a tax-lot order id are refused by one rule. Cancels, placement and tax-lot sells
call these. The routines check their inputs before their first request, keep nothing, and let
every request and page failure propagate as the request path raised it. ``order_of_reply``
reads the reply to an order's or a cancel's POST, so placement and both cancels judge a reply
by one rule.
"""

import datetime
from typing import Final

from greenrobin_stocks._accounts import check_account_number, check_order_id
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._models.time_input import check_instant
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError, paginate, request
from greenrobin_stocks._request.entries import Answer
from greenrobin_stocks._stock_orders._history.models import StockOrder

ORDERS_URL: Final = "https://api.robinhood.com/orders/"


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


def list_stock_orders(
    state: ClientState,
    *,
    account_number: str | None = None,
    start_date: str | datetime.date | None = None,
) -> Routine[list[StockOrder]]:
    """Read every page of the stock orders list with ``list_order_items``, each order as a model.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.
        start_date: Only orders updated at or after it, a point in time sent as
            ``check_instant`` writes it.

    Returns:
        Every order, in Robinhood's order; ``[]`` for none.

    Raises:
        TypeError: ``account_number`` isn't a ``str``, or ``start_date`` is a naive
            ``datetime`` or isn't a ``datetime``, ``datetime.date`` or ``str``; nothing is
            sent.
        ValueError: ``account_number`` isn't ASCII letters and digits, or ``start_date`` is
            an empty or blank string or a ``datetime`` outside the years 1 to 9999 in UTC;
            nothing is sent.
        RequestFailedError: A page's request failed; no partial list is returned.
        UnreadableFieldError: An order holds a field the model can't read.
    """
    items = yield from list_order_items(state, account_number=account_number, start_date=start_date)
    return [build_stock_order(item) for item in items]


def list_order_items(
    state: ClientState,
    *,
    account_number: str | None = None,
    start_date: str | datetime.date | None = None,
) -> Routine[list[JSONValue]]:
    """Read every page of the stock orders list, each order as Robinhood sent it.

    ``account_number`` and ``start_date`` are checked before the first request, so an empty or blank
    value, from an unset variable say, can't go out as an empty filter: cancel-all reads its orders
    here, and whether Robinhood takes an empty filter as no filter is unknown.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.
        start_date: Only orders updated at or after it, a point in time sent as
            ``check_instant`` writes it.

    Returns:
        Every order, in Robinhood's order, as parsed from JSON; ``[]`` for none.

    Raises:
        TypeError: ``account_number`` isn't a ``str``, or ``start_date`` is a naive
            ``datetime`` or isn't a ``datetime``, ``datetime.date`` or ``str``; nothing is
            sent.
        ValueError: ``account_number`` isn't ASCII letters and digits, or ``start_date`` is
            an empty or blank string or a ``datetime`` outside the years 1 to 9999 in UTC;
            nothing is sent.
        RequestFailedError: A page's request failed; no partial list is returned.
    """
    params: dict[str, str] = {}
    if account_number is not None:
        params["account_numbers"] = check_account_number(account_number)
    if start_date is not None:
        params["updated_at[gte]"] = check_instant(start_date, "start_date")
    return (yield from paginate(state, ORDERS_URL, params=params or None))


def read_stock_order(state: ClientState, order_id: str) -> Routine[StockOrder]:
    """Read one stock order, with one request, after checking its id.

    Args:
        state: The client's state.
        order_id: The order's id.

    Returns:
        The order's model.

    Raises:
        TypeError: ``order_id`` isn't a ``str``; nothing is sent.
        ValueError: ``order_id`` is empty or holds a character other than an ASCII
            letter, a digit or ``-``; nothing is sent.
        RequestFailedError: The request failed, a 404 included.
        UnreadableFieldError: The order holds a field the model can't read.
    """
    checked = check_order_id(order_id)
    value = yield from request(state, "GET", f"{ORDERS_URL}{checked}/")
    return build_stock_order(value)
