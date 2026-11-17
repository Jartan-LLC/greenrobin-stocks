"""Matching orders: the keywords checked, the symbol resolved, then a pure filter over the list."""

import typing
from collections.abc import Mapping
from decimal import Decimal
from typing import Final

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import IncompleteResponseError, instrument_for_symbol
from greenrobin_stocks._models.base import declared_fields
from greenrobin_stocks._models.numeric_input import check_number
from greenrobin_stocks._stock_orders._history.models import StockOrder
from greenrobin_stocks._stock_orders._history.vocabulary import list_stock_orders

_DECLARED: Final = frozenset(declared_fields(StockOrder))
MATCHABLE: Final = _DECLARED | {"symbol"}
# Read from the declaration, so the set can't drift from it.
NUMBER_FIELDS: Final = frozenset(
    name
    for name, hint in typing.get_type_hints(StockOrder).items()
    if name in _DECLARED and hint == (Decimal | None)
)


def find_orders(state: ClientState, filters: Mapping[str, object]) -> Routine[list[StockOrder]]:
    """Read every account's orders and keep, in order, those matching every filter.

    The names and number values are checked before the first request, so a refusal sends
    nothing; a ``symbol`` is resolved with one request before the list is read.

    Args:
        state: The client's state.
        filters: ``StockOrder`` field names, or ``symbol``, each with the value to match.

    Returns:
        The matching orders, in list order; ``[]`` when none matches.

    Raises:
        ValueError: A name is neither a ``StockOrder`` field nor ``symbol``; nothing is sent.
        TypeError: A number field's value is a ``float``, a ``bool`` or another type the
            numeric-input rule refuses; nothing is sent.
        UnknownSymbolError: Robinhood doesn't know the symbol.
        IncompleteResponseError: The symbol's instrument has no id.
    """
    unknown = [repr(name) for name in filters if name not in MATCHABLE]
    if unknown:
        msg = (
            f"find_stock_orders can't match {', '.join(unknown)}: not a StockOrder field or symbol"
        )
        raise ValueError(msg)
    wanted: dict[str, object] = dict(filters)
    for name, value in filters.items():
        if name in NUMBER_FIELDS and value is not None:
            wanted[name] = check_number(value, name)
    instrument_id = None
    if "symbol" in wanted:
        symbol = typing.cast("str", wanted.pop("symbol"))
        instrument = yield from instrument_for_symbol(state, symbol)
        if instrument.id is None:
            raise IncompleteResponseError("id", subject=symbol)
        instrument_id = instrument.id.lower()
    orders = yield from list_stock_orders(state)
    return [
        order
        for order in orders
        if _matches(order, wanted)
        and (instrument_id is None or _is_instrument(order, instrument_id))
    ]


def _matches(order: StockOrder, wanted: Mapping[str, object]) -> bool:
    return all(getattr(order, name) == value for name, value in wanted.items())


def _is_instrument(order: StockOrder, instrument_id: str) -> bool:
    return order.instrument_id is not None and order.instrument_id.lower() == instrument_id
