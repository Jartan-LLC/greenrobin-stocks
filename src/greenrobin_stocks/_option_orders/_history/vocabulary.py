"""The option-order vocabulary: the orders URL, the order-id check, the model build and the two reads.

Single-leg placement, spreads and the CSV export call these (I-011-001). The routines
check their inputs before their first request, keep nothing, and let every request and page
failure propagate as the request path raised it.
"""

from typing import Final

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
from greenrobin_stocks._option_orders._history.models import OptionOrder
from greenrobin_stocks._request import paginate, request

OPTION_ORDERS_URL: Final = "https://api.robinhood.com/options/orders/"


def check_option_order_id(value: object) -> str:
    """Check an option order id before it becomes part of a URL path.

    Example:
        >>> check_option_order_id("an-order-id")
        'an-order-id'
        >>> check_option_order_id("a/b")
        Traceback (most recent call last):
        ...
        ValueError: order_id must be non-empty and contain no '/', '?' or '#'

    Args:
        value: The caller's ``order_id``.

    Returns:
        ``value`` itself.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty, or holds ``/``, ``?`` or ``#``. Neither message holds
            the value.
    """
    if not isinstance(value, str):
        msg = "order_id must be a string"
        raise TypeError(msg)
    if value == "" or any(character in value for character in "/?#"):
        msg = "order_id must be non-empty and contain no '/', '?' or '#'"
        raise ValueError(msg)
    return value


def filter_params(account_number: object, start_date: object) -> dict[str, str]:
    """Check the list's filters and return them as its query parameters.

    An empty ``account_number`` is refused rather than sent, since Robinhood may read
    ``account_numbers=`` as no filter, and a cancel-all meant for one account would then
    cancel every account's open orders.

    Example:
        >>> filter_params("900000001", None)
        {'account_numbers': '900000001'}
        >>> filter_params(None, None)
        {}

    Args:
        account_number: The caller's ``account_number``.
        start_date: The caller's ``start_date``.

    Returns:
        ``account_numbers`` and ``updated_at[gte]`` for the filters given, as given.

    Raises:
        TypeError: ``account_number`` or ``start_date`` is neither ``None`` nor a ``str``.
        ValueError: ``account_number`` is empty. No message holds the value.
    """
    params: dict[str, str] = {}
    if account_number is not None:
        if not isinstance(account_number, str):
            msg = "account_number must be a string or None"
            raise TypeError(msg)
        if account_number == "":
            msg = "account_number must not be empty; pass None for every account"
            raise ValueError(msg)
        params["account_numbers"] = account_number
    if start_date is not None:
        if not isinstance(start_date, str):
            msg = "start_date must be a string or None"
            raise TypeError(msg)
        params["updated_at[gte]"] = start_date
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


def list_option_orders(
    state: ClientState, *, account_number: str | None = None, start_date: str | None = None
) -> Routine[list[OptionOrder]]:
    """Read every page of the option orders list, each order as a model.

    Args:
        state: The client's state.
        account_number: Only this account's orders, sent as given; every account's when
            ``None``.
        start_date: Only orders updated at or after it, sent as given.

    Returns:
        Every order, in Robinhood's order; ``[]`` for none.

    Raises:
        TypeError: A filter is neither ``None`` nor a ``str``; nothing is sent.
        ValueError: ``account_number`` is empty; nothing is sent.
        RequestFailedError: A page's request failed; no partial list is returned.
        UnreadableFieldError: An order holds a field the model can't read.
    """
    params = filter_params(account_number, start_date)
    items = yield from paginate(state, OPTION_ORDERS_URL, params=params or None)
    return [build_option_order(item) for item in items]


def read_option_order(state: ClientState, order_id: str) -> Routine[OptionOrder]:
    """Read one option order, with one request, after checking its id.

    Args:
        state: The client's state.
        order_id: The order's id.

    Returns:
        The order's model.

    Raises:
        TypeError: ``order_id`` isn't a ``str``; nothing is sent.
        ValueError: ``order_id`` is empty or holds ``/``, ``?`` or ``#``; nothing is sent.
        RequestFailedError: The request failed, a 404 included.
        UnreadableFieldError: The order holds a field the model can't read.
    """
    checked = check_option_order_id(order_id)
    value = yield from request(state, "GET", f"{OPTION_ORDERS_URL}{checked}/")
    return build_option_order(value)
