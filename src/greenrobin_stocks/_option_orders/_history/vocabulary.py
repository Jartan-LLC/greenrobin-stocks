"""The option-order vocabulary the sub-packages share to address, read and build orders.

The routines check their inputs before their first request, keep nothing, and let every
request and page failure propagate as the request path raised it. ``order_of_reply`` reads
the reply to every order and cancel POST, so each judges a reply by one rule.
"""

import datetime
from typing import Final

from greenrobin_stocks._accounts import check_account_number, check_order_id
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import UnreadableFieldError, build
from greenrobin_stocks._models.time_input import check_instant
from greenrobin_stocks._option_orders._history.models import OptionOrder
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError, paginate, request
from greenrobin_stocks._request.entries import Answer

OPTION_ORDERS_URL: Final = "https://api.robinhood.com/options/orders/"


def filter_params(account_number: object, start_date: object) -> dict[str, str]:
    """Check the list's filters and return them as its query parameters.

    ``account_number`` is checked with the accounts slot's ``check_account_number``, as the
    stock history's is, so only ASCII letters and digits are sent. Robinhood may read an
    empty, blank or comma-separated ``account_numbers`` as no filter or as several accounts,
    and a cancel-all meant for one account would then cancel other accounts' open orders.
    ``start_date`` is a point in time, checked with the caller time rule's ``check_instant``:
    an aware ``datetime`` is sent in UTC, a ``datetime.date`` as midnight UTC, and a string
    as given, stripped, an empty or blank one refused rather than sent as an empty filter
    whose reading is unknown.

    Example:
        >>> filter_params("900000001", None)
        {'account_numbers': '900000001'}
        >>> filter_params(None, None)
        {}

    Args:
        account_number: The caller's ``account_number``.
        start_date: The caller's ``start_date``.

    Returns:
        ``account_numbers`` and ``updated_at[gte]`` for the filters given.

    Raises:
        TypeError: ``account_number`` is neither ``None`` nor a ``str``, or ``start_date`` is
            a naive ``datetime`` or not a ``datetime``, ``datetime.date``, ``str`` or ``None``.
        ValueError: ``account_number`` isn't ASCII letters and digits, or ``start_date`` is
            an empty or blank string or a ``datetime`` outside the years 1 to 9999 in UTC. No
            message holds the account number.
    """
    params: dict[str, str] = {}
    if account_number is not None:
        params["account_numbers"] = check_account_number(account_number)
    if start_date is not None:
        params["updated_at[gte]"] = check_instant(start_date, "start_date")
    return params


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
    account_number: str | None = None,
    start_date: str | datetime.date | None = None,
) -> Routine[list[OptionOrder]]:
    """Read every page of the option orders list, each order as a model.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.
        start_date: Only orders updated at or after it, as ``filter_params`` writes it.

    Returns:
        Every order, in Robinhood's order; ``[]`` for none.

    Raises:
        TypeError: A filter of a type ``filter_params`` refuses; nothing is sent.
        ValueError: A filter value ``filter_params`` refuses; nothing is sent.
        RequestFailedError: A page's request failed; no partial list is returned.
        UnreadableFieldError: An order holds a field the model can't read.
    """
    items = yield from list_option_order_items(
        state, account_number=account_number, start_date=start_date
    )
    return [build_option_order(item) for item in items]


def list_option_order_items(
    state: ClientState,
    *,
    account_number: str | None = None,
    start_date: str | datetime.date | None = None,
) -> Routine[list[JSONValue]]:
    """Read every page of the option orders list, each order as Robinhood sent it.

    The open-order reads build only the items they keep, so a record they skip is never read
    into a model.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.
        start_date: Only orders updated at or after it, as ``filter_params`` writes it.

    Returns:
        Every list item, as parsed from JSON, in Robinhood's order; ``[]`` for none.

    Raises:
        TypeError: A filter of a type ``filter_params`` refuses; nothing is sent.
        ValueError: A filter value ``filter_params`` refuses; nothing is sent.
        RequestFailedError: A page's request failed; no partial list is returned.
    """
    params = filter_params(account_number, start_date)
    return (yield from paginate(state, OPTION_ORDERS_URL, params=params or None))


def read_option_order(state: ClientState, order_id: str) -> Routine[OptionOrder]:
    """Read one option order, with one request, after checking its id.

    Args:
        state: The client's state.
        order_id: The order's id.

    Returns:
        The order's model.

    Raises:
        TypeError: ``order_id`` isn't a ``str``; nothing is sent.
        ValueError: ``order_id`` is empty or holds a character other than an ASCII letter, a
            digit or ``-``; nothing is sent.
        RequestFailedError: The request failed, a 404 included.
        UnreadableFieldError: The order holds a field the model can't read.
    """
    checked = check_order_id(order_id)
    value = yield from request(state, "GET", f"{OPTION_ORDERS_URL}{checked}/")
    return build_option_order(value)
