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
    attributes describe. For a key that takes a ``Decimal``, a ``str`` must spell a number, and
    a ``bool`` is refused. ``executions``, ``executed_notional``, ``dollar_based_amount`` and
    ``total_notional`` hold a list or a record, so each takes only ``None``, which matches an
    order where the field is absent. ``find_stock_orders`` says how each is matched.

    Attributes:
        id: The order's id.
        ref_id: The reference id the order was placed with.
        instrument_id: The id of the stock's instrument.
        url: The order's URL.
        account: The URL of the account the order was placed in.
        instrument: The URL of the stock's instrument.
        cancel: The URL that cancels the order, while Robinhood still lets the caller cancel it.
        position: The URL of the position the order trades.
        state: The order's state, such as ``"filled"``, ``"cancelled"`` or ``"unconfirmed"``.
        derived_state: The state Robinhood shows for the order.
        side: ``"buy"`` or ``"sell"``.
        type: ``"market"`` or ``"limit"``.
        time_in_force: How long the order stays open, such as ``"gfd"`` or ``"gtc"``.
        trigger: ``"immediate"``, or ``"stop"`` for a stop order.
        market_hours: The session the order may fill in, such as ``"regular_hours"``.
        position_effect: Whether the order opens or closes a position.
        extended_hours: Whether the order may fill outside regular hours.
        quantity: The shares ordered.
        cumulative_quantity: The shares filled so far.
        average_price: The average fill price per share.
        price: The limit price, or the price Robinhood set for a market order.
        stop_price: The stop price.
        preset_percent_limit: The preset limit, as a fraction of the price.
        fees: The order's fees.
        sec_fees: The order's SEC fees.
        taf_fees: The order's trading activity fees.
        cat_fees: The order's consolidated audit trail fees.
        executions: The order's fills, in Robinhood's order.
        executed_notional: The dollar amount filled.
        dollar_based_amount: The dollar amount asked, for an order by dollars.
        total_notional: The order's total dollar amount.
        created_at: When the order was placed. It needs a time zone.
        updated_at: When the order last changed. It needs a time zone.
        last_transaction_at: When the order last filled or changed state. It needs a time zone.
        account_number_rhs: Robinhood's ``account_number_rhs`` value.
        has_ipo_access_custom_price_limit: Robinhood's ``has_ipo_access_custom_price_limit`` value.
        ipo_access_cancellation_reason: Robinhood's ``ipo_access_cancellation_reason`` value.
        is_editable: Robinhood's ``is_editable`` value.
        is_ipo_access_order: Robinhood's ``is_ipo_access_order`` value.
        is_ipo_access_price_finalized: Robinhood's ``is_ipo_access_price_finalized`` value.
        is_primary_account: Robinhood's ``is_primary_account`` value.
        is_visible_to_user: Robinhood's ``is_visible_to_user`` value.
        last_update_version: Robinhood's ``last_update_version`` value. A ``bool`` is refused.
        order_form_type: Robinhood's ``order_form_type`` value.
        order_form_version: Robinhood's ``order_form_version`` value. A ``bool`` is refused.
        override_day_trade_checks: Robinhood's ``override_day_trade_checks`` value.
        override_dtbp_checks: Robinhood's ``override_dtbp_checks`` value.
        placed_agent: Robinhood's ``placed_agent`` value.
        response_category: Robinhood's ``response_category`` value.
        tax_lot_selection_type: Robinhood's ``tax_lot_selection_type`` value.
        user_cancel_request_state: Robinhood's ``user_cancel_request_state`` value.
        user_uuid: Robinhood's ``user_uuid`` value.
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
            msg = (
                f"{name} must be a datetime with a time zone, not a naive datetime; the moment "
                "a naive datetime names depends on the time zone it is read in, so give it a "
                "tzinfo"
            )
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
