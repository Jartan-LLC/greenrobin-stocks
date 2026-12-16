"""Stock positions as response models, and the routines that read every page of them.

Each read reads one account at a time and checks that every position it builds is of an
account asked for.

It also holds the methods of both clients that read the positions.
"""

import datetime
from collections.abc import Sequence
from decimal import Decimal
from typing import cast

from greenrobin_stocks._accounts._records.account_reads import BuiltAccount, read_each_account
from greenrobin_stocks._accounts._records.urls import POSITIONS
from greenrobin_stocks._accounts._selection import (
    AccountsAsked,
    checked_account_numbers,
    read_accounts_asked,
)
from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore, requires_login
from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    converted_field,
    guaranteed,
    id_field,
    number_field,
    text_field,
    timestamp_field,
)
from greenrobin_stocks._request import UnexpectedResponseError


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

    It declares the fields below; every other key is in ``.raw``. Every field but
    ``account_number``, which the read checks names an account asked, may be ``None`` when Robinhood
    leaves it out, sends it null or sends an empty string. Quantities and prices are exact
    ``Decimal`` values, as Robinhood wrote them. These fields came back ``null`` in every live read,
    so they stay in ``.raw``: ``clearing_interday_close_quantity``,
    ``clearing_interday_net_proceeds`` and ``clearing_intraday_realized_gain_loss``.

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
        clearing_direction: The direction at the clearing firm, such as ``"debit"``.
        ipo_allocated_quantity: The shares allocated in an IPO.
        ipo_dsp_allocated_quantity: The shares allocated in an IPO's directed share
            program.
        validated_short_quantity: The validated short quantity.
        avg_cost_affected_reason: Why the average cost was affected: a list of strings, or
            ``None`` when Robinhood sends null.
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
        fracs_liquidation_placed_at: Robinhood's ``fracs_liquidation_placed_at`` value, a
            timezone-aware timestamp.
    """

    url: str | None = text_field()
    instrument: str | None = text_field()
    instrument_id: str | None = id_field()
    account: str | None = text_field()
    symbol: str | None = text_field()
    account_number: str = guaranteed(text_field())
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
    clearing_direction: str | None = text_field()
    ipo_allocated_quantity: Decimal | None = number_field()
    ipo_dsp_allocated_quantity: Decimal | None = number_field()
    validated_short_quantity: Decimal | None = number_field()
    avg_cost_affected_reason: list[str] | None = converted_field(_reasons, "a list of strings")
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
    fracs_liquidation_placed_at: datetime.datetime | None = timestamp_field()
    # Last: no annotation after it may name the builtin this field shadows.
    type: str | None = text_field()


def read_all_positions(
    state: ClientState, account_number: object = None
) -> Routine[list[StockPosition]]:
    """Read every position, zero-quantity ones included, of the default account or those given.

    Args:
        state: The client's state.
        account_number: ``None`` for the default account, a number, or a sequence of them; its form
            is checked before anything is sent.

    Returns:
        Every position, in the order of the accounts given, each account's in Robinhood's
        order; no partial list on a failure.

    Raises:
        TypeError: As ``checked_account_numbers`` raises it; nothing is sent.
        ValueError: As ``checked_account_numbers`` raises it, with nothing sent; or as
            ``read_accounts_asked`` raises it.
        DefaultAccountError: As ``read_accounts_asked`` raises it.
        UnexpectedResponseError: As ``read_accounts_asked`` or ``read_positions`` raises it.
        UnreadableFieldError: As ``read_accounts_asked`` or ``read_positions`` raises it.
    """
    numbers = checked_account_numbers(account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    return (yield from read_positions(state, accounts, open_only=False))


def read_open_positions(
    state: ClientState, account_number: object = None
) -> Routine[list[StockPosition]]:
    """Read every open position (a non-zero quantity) of the default account or those given.

    Args:
        state: The client's state.
        account_number: As ``read_all_positions`` takes it.

    Returns:
        As ``read_all_positions`` returns them.

    Raises:
        TypeError: As ``read_all_positions`` raises it.
        ValueError: As ``read_all_positions`` raises it.
        DefaultAccountError: As ``read_all_positions`` raises it.
        UnexpectedResponseError: As ``read_all_positions`` raises it.
        UnreadableFieldError: As ``read_all_positions`` raises it.
    """
    numbers = checked_account_numbers(account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    return (yield from read_positions(state, accounts, open_only=True))


def read_positions(
    state: ClientState, accounts: AccountsAsked, *, open_only: bool
) -> Routine[list[StockPosition]]:
    """Read every page of each asked account's positions, one account at a time, in order.

    Each position built must be of the account its read was for, as ``account_of_read`` checks
    it.

    Args:
        state: The client's state.
        accounts: The accounts to read, and the listing's numbers to match a position's
            number against; ``listed`` empty compares exactly.
        open_only: Whether to read only the open positions (a non-zero quantity).

    Returns:
        Every position, account by account, each account's in Robinhood's order; no partial
        list on a failure.

    Raises:
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or a position is of another account than the one its read was for, or
            names none.
        UnreadableFieldError: A position holds a value its model can't read.
    """
    query = {"nonzero": "true"} if open_only else {}
    return (
        yield from read_each_account(
            state,
            accounts,
            StockPosition,
            BuiltAccount(_position_account),
            record="a position",
            read=lambda number: (POSITIONS, {**query, "account_number": number}),
        )
    )


def _position_account(position: StockPosition) -> str | None:
    return position.account_number


def repeated_instrument(sharing: Sequence[StockPosition]) -> UnexpectedResponseError:
    """Return the error for one account's positions naming one instrument more than once.

    The message names neither the account nor the instrument.

    Args:
        sharing: The positions naming the instrument, in Robinhood's order.
    """
    detail = "an account's positions name one instrument more than once"
    body = [position.raw for position in sharing]
    return UnexpectedResponseError(method="GET", url=POSITIONS, body=body, detail=detail)


class SyncMethods(SyncCore):
    """The stock-position methods on ``Client``."""

    @requires_login
    def get_all_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[StockPosition]:
        """Read the default account's stock positions, or those of the account or accounts given.

        Zero-quantity positions are included, and every page is read.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            Every position, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A position holds a value its model can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an ``is_default``
                other than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``,
                has an ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a position is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_all_positions(self._state, account_number))

    @requires_login
    def get_open_stock_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[StockPosition]:
        """Read the open stock positions of the default account, or of each account given.

        An open position has a non-zero quantity. Every page is read.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            Every open position, in the order of the accounts given, each account's records
            in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A position holds a value its model can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an ``is_default``
                other than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``,
                has an ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a position is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_open_positions(self._state, account_number))


class AsyncMethods(AsyncCore):
    """The stock-position methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_all_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[StockPosition]:
        """Read the default account's stock positions, or those of the account or accounts given.

        Zero-quantity positions are included, and every page is read.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            Every position, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A position holds a value its model can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an ``is_default``
                other than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``,
                has an ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a position is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_all_positions(self._state, account_number))

    @requires_login
    async def get_open_stock_positions(
        self, *, account_number: str | Sequence[str] | None = None
    ) -> list[StockPosition]:
        """Read the open stock positions of the default account, or of each account given.

        An open position has a non-zero quantity. Every page is read.

        Args:
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            Every open position, in the order of the accounts given, each account's records
            in Robinhood's order; ``[]`` when there is none.

        Raises:
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnreadableFieldError: A position holds a value its model can't read; or a listed
                entry isn't a JSON object, or, without ``account_number``, has an ``is_default``
                other than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``,
                has an ``account_number`` that isn't a string; or, without ``account_number``, the
                default account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a position is of an account not asked for, or names
                none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_open_positions(self._state, account_number))
