"""Matching orders: the keywords checked, the symbol resolved, then a pure filter over the list."""

import datetime
import typing
from collections.abc import Mapping
from decimal import Decimal
from typing import Final

from greenrobin_stocks._accounts import checked_account_numbers
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._inputs.numeric_input import check_number
from greenrobin_stocks._market_data import instrument_for_symbol
from greenrobin_stocks._models.base import declared_fields
from greenrobin_stocks._request import IncompleteResponseError
from greenrobin_stocks._stock_orders._history.models import StockOrder
from greenrobin_stocks._stock_orders._history.vocabulary import list_stock_orders

_DECLARED: Final = frozenset(declared_fields(StockOrder))
MATCHABLE: Final = _DECLARED | {"symbol"}
# Read from the declaration, so the set and the types can't drift from it.
_HINTS: Final = {
    name: hint for name, hint in typing.get_type_hints(StockOrder).items() if name in _DECLARED
}
NUMBER_FIELDS: Final = frozenset(name for name, hint in _HINTS.items() if hint == (Decimal | None))


def _value_type(hint: object) -> type:
    (declared,) = [arg for arg in typing.get_args(hint) if arg is not type(None)]
    return typing.get_origin(declared) or declared


# A value of another type never equals the field, so a match on it would read as "none".
_VALUE_TYPES: Final[dict[str, type]] = {name: _value_type(hint) for name, hint in _HINTS.items()}


def find_orders(
    state: ClientState, filters: Mapping[str, object], account_number: object = None
) -> Routine[list[StockOrder]]:
    """Read the orders and keep, in order, those matching every filter.

    Every filter's name, every value but ``symbol``'s, and ``account_number`` are checked before
    the first request; a ``symbol`` is resolved with one request before the account listing and
    the list are read.

    Args:
        state: The client's state.
        filters: ``StockOrder`` field names, or ``symbol``, each with the value to match.
        account_number: ``None`` for the default account, one number, or a sequence of them, read
            with the list's account filter.

    Returns:
        The matching orders, in the order of the accounts given, each account's records in
        Robinhood's order; ``[]`` when none matches.

    Raises:
        ValueError: A name is neither a ``StockOrder`` field nor ``symbol``, ``symbol`` is empty
            after trimming or holds a comma, or ``account_number`` holds a number that isn't ASCII
            letters and digits or is an empty sequence; after the listing read, a number isn't one
            of the listed accounts, or matches two of them only when letter case is ignored.
        TypeError: A number field's value is a ``float``, a ``bool`` or another type the
            numeric-input rule refuses, another field's value is neither ``None`` nor of the field's
            declared type, a whole-number field's value is a ``bool``, a time field's ``datetime``
            is naive, ``symbol`` isn't a ``str``, or ``account_number`` isn't a ``str``, or a
            sequence of ``str``.
        UnknownSymbolError: Robinhood doesn't know the symbol.
        IncompleteResponseError: The symbol's instrument has no id.
        DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
            several and marks none or several as the default.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; the instrument lookup's answer has no ``results`` list, more than one
            instrument, or a result that isn't an object; or an order is of an account not
            asked for, or names none.
    """
    unknown = [repr(name) for name in filters if name not in MATCHABLE]
    if unknown:
        msg = (
            f"find_stock_orders can't match {', '.join(unknown)}: not a StockOrder field or symbol"
        )
        raise ValueError(msg)
    wanted: dict[str, object] = dict(filters)
    for name, value in filters.items():
        if value is None or name not in _DECLARED:
            continue
        expected_type = _VALUE_TYPES[name]
        # A bool is an int to isinstance; True would match a whole-number field's 1.
        bool_for_int = isinstance(value, bool) and expected_type is int
        if name in NUMBER_FIELDS:
            wanted[name] = check_number(value, name)
        elif not isinstance(value, expected_type) or bool_for_int:
            expected = expected_type.__name__
            article = "an" if expected[0] in "aeiou" else "a"
            msg = f"{name} must be {article} {expected} or None, not {type(value).__name__}"
            raise TypeError(msg)
        elif isinstance(value, datetime.datetime) and value.utcoffset() is None:
            # The model reads every timestamp with a time zone, and a naive datetime never
            # equals an aware one, so the match would read as "none".
            msg = f"{name} must be a datetime with a time zone, not a naive datetime"
            raise TypeError(msg)
    numbers = checked_account_numbers(account_number)
    instrument_id = None
    if "symbol" in wanted:
        symbol = typing.cast("str", wanted.pop("symbol"))
        instrument = yield from instrument_for_symbol(state, symbol)
        if instrument.id is None:
            raise IncompleteResponseError("id", subject=symbol)
        instrument_id = instrument.id.lower()
    orders = yield from list_stock_orders(state, numbers)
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
