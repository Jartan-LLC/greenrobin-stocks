"""Matching orders: the keywords checked, the symbol resolved, then a pure filter over the list."""

import datetime
import typing
from collections.abc import Mapping
from decimal import Decimal
from typing import Final, TypedDict

from greenrobin_stocks._accounts import checked_account_numbers
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._inputs.numeric_input import check_number
from greenrobin_stocks._market_data import instrument_id_for_symbol
from greenrobin_stocks._models.base import Model, declared_fields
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
# A list or a nested record can't be built to equal the order's (a model compares its whole
# payload), so such a field matches only None.
NONE_ONLY_FIELDS: Final = frozenset(
    name
    for name, value_type in _VALUE_TYPES.items()
    if value_type is list or issubclass(value_type, Model)
)


class StockOrderFilters(TypedDict, total=False):
    """The keywords ``find_stock_orders`` takes, each optional.

    Each key is a ``StockOrder`` field or ``symbol``. Each field key is matched against the
    order's field of the same name, whose meaning ``StockOrder``'s attributes give. A number
    field takes a ``Decimal``, a ``str`` or an ``int``, compared as a number; a field holding a
    list or a nested record takes only ``None``; every other field takes its own type; and each
    field takes ``None``, matching an order where the field is absent. ``symbol`` takes a ticker,
    matched by its instrument.
    """

    id: str | None
    ref_id: str | None
    instrument_id: str | None
    url: str | None
    account: str | None
    instrument: str | None
    cancel: str | None
    position: str | None
    state: str | None
    derived_state: str | None
    side: str | None
    type: str | None
    time_in_force: str | None
    trigger: str | None
    market_hours: str | None
    position_effect: str | None
    extended_hours: bool | None
    quantity: Decimal | str | int | None
    cumulative_quantity: Decimal | str | int | None
    average_price: Decimal | str | int | None
    price: Decimal | str | int | None
    stop_price: Decimal | str | int | None
    preset_percent_limit: Decimal | str | int | None
    fees: Decimal | str | int | None
    sec_fees: Decimal | str | int | None
    taf_fees: Decimal | str | int | None
    cat_fees: Decimal | str | int | None
    executions: None
    executed_notional: None
    dollar_based_amount: None
    total_notional: None
    created_at: datetime.datetime | None
    updated_at: datetime.datetime | None
    last_transaction_at: datetime.datetime | None
    account_number_rhs: str | None
    has_ipo_access_custom_price_limit: bool | None
    ipo_access_cancellation_reason: str | None
    is_editable: bool | None
    is_ipo_access_order: bool | None
    is_ipo_access_price_finalized: bool | None
    is_primary_account: bool | None
    is_visible_to_user: bool | None
    last_update_version: int | None
    order_form_type: str | None
    order_form_version: int | None
    override_day_trade_checks: bool | None
    override_dtbp_checks: bool | None
    placed_agent: str | None
    response_category: str | None
    tax_lot_selection_type: str | None
    user_cancel_request_state: str | None
    user_uuid: str | None
    symbol: str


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
            numeric-input rule refuses, a list or model field's value isn't ``None``, another
            field's value is neither ``None`` nor of the field's declared type, a whole-number
            field's value is a ``bool``, a time field's ``datetime`` is naive, ``symbol`` isn't a
            ``str``, or ``account_number`` isn't a ``str``, or a sequence of ``str``.
        UnknownSymbolError: Robinhood doesn't know the symbol.
        IncompleteResponseError: The symbol's instrument has no id; its ``subject`` is the
            symbol as sent, trimmed and upper-cased.
        DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
            several and marks none or several as the default.
        RequestFailedError: A request failed.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; the instrument lookup's answer has no ``results`` list, more than one
            instrument, or a result that isn't an object; or an order is of an account not
            asked for, or names none.
        UnreadableFieldError: The instrument, an entry of the account listing or an order can't
            be read.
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
        if name in NONE_ONLY_FIELDS:
            msg = f"{name} must be None, not {type(value).__name__}"
            raise TypeError(msg)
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
        instrument_id = yield from instrument_id_for_symbol(state, symbol)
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
