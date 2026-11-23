"""Stock positions as response models, and the routines that read every page of them."""

import datetime
from decimal import Decimal
from typing import cast

from greenrobin_stocks._accounts._records.urls import POSITIONS
from greenrobin_stocks._accounts._selection import check_account_number
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    build,
    converted_field,
    id_field,
    number_field,
    text_field,
    timestamp_field,
)
from greenrobin_stocks._request import paginate


def _reasons(value: object) -> list[str]:
    if not isinstance(value, list):
        msg = "expected a list"
        raise TypeError(msg)
    items = cast("list[object]", value)
    if not all(isinstance(item, str) for item in items):
        msg = "expected strings"
        raise TypeError(msg)
    return cast("list[str]", list(items))


class StockPosition(Model):
    """One stock position of one account: the shares held and what they cost.

    It declares the fields below; every other key, such as ``fracs_liquidation_placed_at``,
    is in ``.raw``. Every field may be ``None`` when Robinhood leaves it out or sends it
    null. Quantities and prices are exact ``Decimal`` values, as Robinhood wrote them.

    Attributes:
        url: The position's URL.
        instrument: The URL of the position's instrument.
        instrument_id: The id of the position's instrument.
        account: The URL of the account holding the position.
        symbol: The stock's ticker symbol.
        account_number: The number of the account holding the position.
        account_number_rhs: The account's number at Robinhood Securities.
        brokerage_account_type: The type of the account holding the position.
        type: The position's kind, such as ``"long"`` or ``"empty"``.
        quantity: The shares held.
        average_buy_price: The average price paid per share.
        pending_average_buy_price: The average price per share, pending orders included.
        intraday_average_buy_price: The average price per share bought today.
        intraday_quantity: The shares bought today.
        shares_available_for_exercise: The shares available for an option exercise.
        shares_available_for_sells: The shares that can be sold.
        shares_held_for_buys: The shares held for open buy orders.
        shares_held_for_sells: The shares held for open sell orders.
        shares_held_for_stock_grants: The shares held for stock grants.
        shares_held_for_options_collateral: The shares held as collateral for options.
        shares_held_for_options_events: The shares held for option exercises and
            assignments.
        shares_held_for_asset_transfer: The shares held for an asset transfer.
        shares_pending_from_options_events: The shares pending from option exercises and
            assignments.
        shares_available_for_closing_short_position: The shares available to close a short
            position.
        clearing_cost_basis: The cost basis at the clearing firm.
        clearing_average_cost: The average cost per share at the clearing firm.
        clearing_running_quantity: The quantity at the clearing firm.
        clearing_intraday_cost_basis: Today's cost basis at the clearing firm.
        clearing_intraday_running_quantity: Today's quantity at the clearing firm.
        clearing_intraday_realized_gain_loss: Today's realized gain or loss at the clearing
            firm.
        clearing_interday_net_proceeds: The net proceeds before today at the clearing firm.
        clearing_interday_close_quantity: The quantity closed before today at the clearing
            firm.
        clearing_direction: The direction at the clearing firm, such as ``"debit"``.
        ipo_allocated_quantity: The shares allocated in an IPO.
        ipo_dsp_allocated_quantity: The shares allocated in an IPO's directed share
            program.
        validated_short_quantity: The validated short quantity.
        avg_cost_affected_reason: Why the average cost was affected: a list of strings, or
            ``None`` when Robinhood sends null, as it does for most positions.
        has_selectable_lots: Whether the position has tax lots to choose from.
        custom_tax_lot_selection_eligible: Whether tax lots can be chosen when selling.
        is_primary_account: Whether the account is the login's primary account.
        avg_cost_affected: Whether an event affected the average cost.
        instrument_is_halted: Whether trading in the instrument is halted.
        fetch_tax_lot_related_info: Whether tax-lot details are available to read.
        is_pnl_accurate: Whether the profit and loss figures are accurate.
        should_suppress_projections_for_ca: Whether projections are hidden for a corporate
            action.
        created_at: When the position was opened.
        updated_at: When the position last changed.
    """

    url: str | None = text_field()
    instrument: str | None = text_field()
    instrument_id: str | None = id_field()
    account: str | None = text_field()
    symbol: str | None = text_field()
    account_number: str | None = text_field()
    account_number_rhs: str | None = text_field()
    brokerage_account_type: str | None = text_field()
    quantity: Decimal | None = number_field()
    average_buy_price: Decimal | None = number_field()
    pending_average_buy_price: Decimal | None = number_field()
    intraday_average_buy_price: Decimal | None = number_field()
    intraday_quantity: Decimal | None = number_field()
    shares_available_for_exercise: Decimal | None = number_field()
    shares_available_for_sells: Decimal | None = number_field()
    shares_held_for_buys: Decimal | None = number_field()
    shares_held_for_sells: Decimal | None = number_field()
    shares_held_for_stock_grants: Decimal | None = number_field()
    shares_held_for_options_collateral: Decimal | None = number_field()
    shares_held_for_options_events: Decimal | None = number_field()
    shares_held_for_asset_transfer: Decimal | None = number_field()
    shares_pending_from_options_events: Decimal | None = number_field()
    shares_available_for_closing_short_position: Decimal | None = number_field()
    clearing_cost_basis: Decimal | None = number_field()
    clearing_average_cost: Decimal | None = number_field()
    clearing_running_quantity: Decimal | None = number_field()
    clearing_intraday_cost_basis: Decimal | None = number_field()
    clearing_intraday_running_quantity: Decimal | None = number_field()
    clearing_intraday_realized_gain_loss: Decimal | None = number_field()
    clearing_interday_net_proceeds: Decimal | None = number_field()
    clearing_interday_close_quantity: Decimal | None = number_field()
    clearing_direction: str | None = text_field()
    ipo_allocated_quantity: Decimal | None = number_field()
    ipo_dsp_allocated_quantity: Decimal | None = number_field()
    validated_short_quantity: Decimal | None = number_field()
    avg_cost_affected_reason: list[str] | None = converted_field(_reasons)
    has_selectable_lots: bool | None = boolean_field()
    custom_tax_lot_selection_eligible: bool | None = boolean_field()
    is_primary_account: bool | None = boolean_field()
    avg_cost_affected: bool | None = boolean_field()
    instrument_is_halted: bool | None = boolean_field()
    fetch_tax_lot_related_info: bool | None = boolean_field()
    is_pnl_accurate: bool | None = boolean_field()
    should_suppress_projections_for_ca: bool | None = boolean_field()
    created_at: datetime.datetime | None = timestamp_field()
    updated_at: datetime.datetime | None = timestamp_field()
    # Last: no annotation after it may name the builtin this field shadows.
    type: str | None = text_field()


def read_all_positions(
    state: ClientState, account_number: str | None = None
) -> Routine[list[StockPosition]]:
    """Read every position, zero-quantity ones included, of every account or of one.

    Args:
        state: The client's state.
        account_number: The account to read, or ``None`` for every account Robinhood
            returns positions for; checked before anything is sent.

    Returns:
        Every page's positions, in order.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        UnreadableFieldError: A position holds a value its model can't read.
    """
    return (yield from _read_positions(state, account_number, {}))


def read_open_positions(
    state: ClientState, account_number: str | None = None
) -> Routine[list[StockPosition]]:
    """Read every open position (a non-zero quantity) of every account or of one.

    Args:
        state: The client's state.
        account_number: The account to read, or ``None`` for every account Robinhood
            returns positions for; checked before anything is sent.

    Returns:
        Every page's positions, in order; no partial list on a failure.

    Raises:
        TypeError: ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``account_number`` isn't ASCII letters and digits; nothing is sent.
        UnreadableFieldError: A position holds a value its model can't read.
    """
    return (yield from _read_positions(state, account_number, {"nonzero": "true"}))


def _read_positions(
    state: ClientState, account_number: str | None, query: dict[str, str]
) -> Routine[list[StockPosition]]:
    """Read every page of positions with ``query``, narrowed to one account when given one."""
    params = dict(query)
    if account_number is not None:
        params["account_number"] = check_account_number(account_number)
    entries = yield from paginate(state, POSITIONS, params=params or None)
    return [build(StockPosition, entry) for entry in entries]
