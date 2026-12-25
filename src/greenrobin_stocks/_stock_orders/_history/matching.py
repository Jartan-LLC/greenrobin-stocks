"""``StockOrderFilters`` and the routine that matches stock orders against them."""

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
    """The keywords ``find_stock_orders`` matches on, each optional.

    Each key but ``symbol`` is the ``StockOrder`` field of that name, which ``StockOrder``'s
    attributes describe, and also takes ``None``. ``find_stock_orders`` says how each is matched.

    Attributes:
        id: A ``str``.
        ref_id: A ``str``.
        instrument_id: A ``str``.
        url: A ``str``.
        account: A ``str``.
        instrument: A ``str``.
        cancel: A ``str``.
        position: A ``str``.
        state: A ``str``.
        derived_state: A ``str``.
        side: A ``str``.
        type: A ``str``.
        time_in_force: A ``str``.
        trigger: A ``str``.
        market_hours: A ``str``.
        position_effect: A ``str``.
        extended_hours: A ``bool``.
        quantity: A number, as a ``Decimal``, ``str`` or ``int``.
        cumulative_quantity: A number, as a ``Decimal``, ``str`` or ``int``.
        average_price: A number, as a ``Decimal``, ``str`` or ``int``.
        price: A number, as a ``Decimal``, ``str`` or ``int``.
        stop_price: A number, as a ``Decimal``, ``str`` or ``int``.
        preset_percent_limit: A number, as a ``Decimal``, ``str`` or ``int``.
        fees: A number, as a ``Decimal``, ``str`` or ``int``.
        sec_fees: A number, as a ``Decimal``, ``str`` or ``int``.
        taf_fees: A number, as a ``Decimal``, ``str`` or ``int``.
        cat_fees: A number, as a ``Decimal``, ``str`` or ``int``.
        executions: ``None`` only.
        executed_notional: ``None`` only.
        dollar_based_amount: ``None`` only.
        total_notional: ``None`` only.
        created_at: A ``datetime`` with a time zone.
        updated_at: A ``datetime`` with a time zone.
        last_transaction_at: A ``datetime`` with a time zone.
        account_number_rhs: A ``str``.
        has_ipo_access_custom_price_limit: A ``bool``.
        ipo_access_cancellation_reason: A ``str``.
        is_editable: A ``bool``.
        is_ipo_access_order: A ``bool``.
        is_ipo_access_price_finalized: A ``bool``.
        is_primary_account: A ``bool``.
        is_visible_to_user: A ``bool``.
        last_update_version: An ``int``, not a ``bool``.
        order_form_type: A ``str``.
        order_form_version: An ``int``, not a ``bool``.
        override_day_trade_checks: A ``bool``.
        override_dtbp_checks: A ``bool``.
        placed_agent: A ``str``.
        response_category: A ``str``.
        tax_lot_selection_type: A ``str``.
        user_cancel_request_state: A ``str``.
        user_uuid: A ``str``.
        symbol: A stock's ticker.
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
    the first request.

    Args:
        state: The client's state.
        filters: ``StockOrder`` field names, or ``symbol``, each with the value to match.
        account_number: ``None`` for the default account, one number, or a sequence of them.

    Returns:
        The matching orders, in ``list_stock_orders``' order; ``[]`` when none matches.

    Raises:
        TypeError: An argument has the wrong type, such as a filter's value.
        ValueError: An argument's value is invalid, such as a name that is neither a
            ``StockOrder`` field nor ``symbol``.
        UnknownSymbolError: Robinhood doesn't know the symbol.
        IncompleteResponseError: The symbol's instrument has no id.
        DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
            several and marks none or several as the default.
        RequestFailedError: A request failed.
        UnexpectedResponseError: An answer isn't what was asked for, such as an order of an
            account not asked for.
        UnreadableFieldError: An answer holds a value a field can't read.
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
