"""The stock-order vocabulary: orders URL, order-id check, model build and the two reads.

The order-id check is the tax-lot reads' own, imported from the accounts slot, so a stock
order id and a tax-lot order id are refused by one rule. Cancels, placement and tax-lot sells
call these. The routines check their inputs before their first request, keep nothing, and let
every request and page failure propagate as the request path raised it.
"""

from typing import Final

from greenrobin_stocks._accounts import check_account_number
from greenrobin_stocks._accounts._records.tax_lots import check_order_id
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import paginate, request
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


def list_stock_orders(
    state: ClientState, *, account_number: str | None = None, start_date: str | None = None
) -> Routine[list[StockOrder]]:
    """Read every page of the stock orders list, each order as a model.

    ``account_number`` is checked before the first request, so an empty value, from an unset
    variable say, can't go out as an empty filter: cancel-all reads its orders here, and
    whether Robinhood takes an empty filter as no filter is unknown.

    Args:
        state: The client's state.
        account_number: Only this account's orders; every account's when ``None``.
        start_date: Only orders updated at or after it, sent as given.

    Returns:
        Every order, in Robinhood's order; ``[]`` for none.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        RequestFailedError: A page's request failed; no partial list is returned.
        UnreadableFieldError: An order holds a field the model can't read.
    """
    params: dict[str, str] = {}
    if account_number is not None:
        params["account_numbers"] = check_account_number(account_number)
    if start_date is not None:
        params["updated_at[gte]"] = start_date
    items = yield from paginate(state, ORDERS_URL, params=params or None)
    return [build_stock_order(item) for item in items]


def read_stock_order(state: ClientState, order_id: str) -> Routine[StockOrder]:
    """Read one stock order, with one request, after checking its id.

    Args:
        state: The client's state.
        order_id: The order's id.

    Returns:
        The order's model.

    Raises:
        TypeError: ``order_id`` isn't a ``str``; nothing is sent.
        ValueError: ``order_id`` is empty, holds ``/``, ``?``, ``#``, whitespace or a
            non-printable character, or is ``.`` or ``..``; nothing is sent.
        RequestFailedError: The request failed, a 404 included.
        UnreadableFieldError: The order holds a field the model can't read.
    """
    checked = check_order_id(order_id)
    value = yield from request(state, "GET", f"{ORDERS_URL}{checked}/")
    return build_stock_order(value)
