"""Tax lots as response models: a stock's open lots, and the lots an order selected or closed.

Each read reads the account listing once. The open-lot read then reads each asked account's open
positions, one account at a time; looks the stock's instrument up once, when an asked account
holds no position in it; and reads every page of each asked account's lots, one account at a
time. An order-lot read then reads every page of the lots the order selected or closed in its one
account, and checks that each lot is of that account.

It also holds the methods of both clients that read the tax lots.
"""

import datetime
import string
from collections.abc import Sequence
from decimal import Decimal
from typing import Literal, TypeVar, overload

from greenrobin_stocks._accounts._records.account_reads import BuiltAccount, read_each_account
from greenrobin_stocks._accounts._records.positions import StockPosition, read_positions
from greenrobin_stocks._accounts._records.urls import (
    POSITIONS,
    OrderLotKind,
    open_lots_url,
    order_lots_url,
)
from greenrobin_stocks._accounts._selection import (
    AccountsAsked,
    account_of_read,
    check_account_number,
    checked_account_numbers,
    read_accounts_asked,
)
from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore, requires_login
from greenrobin_stocks._market_data import (
    UnknownSymbolError,
    instrument_id_for_symbol,
    normalize_symbol,
)
from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    build,
    date_field,
    guaranteed,
    id_field,
    number_field,
    text_field,
)
from greenrobin_stocks._orders.ids import check_order_id
from greenrobin_stocks._request import JSONValue, UnexpectedResponseError, paginate

_ASCII_UPPER = str.maketrans(string.ascii_lowercase, string.ascii_uppercase)


class TaxLot(Model):
    """One open tax lot of one stock in one account: the shares bought together and their cost.

    It declares the fields below; every other key is in ``.raw``. Every field but
    ``account_number``, which the read checks names an account asked, may be ``None`` when Robinhood
    leaves it out, sends it null or sends an empty string. Quantities and amounts are exact
    ``Decimal`` values, as Robinhood wrote them; the open date is a ``datetime.date``; the lot id
    and the term are text, as sent. Each field is a key Robinhood's answers have been seen to carry.

    Attributes:
        open_lot_id: The lot's id, which a sell of specific lots names.
        account_number: The number of the account holding the lot.
        instrument_id: The id of the lot's instrument.
        open_tran_type: The kind of transaction that opened the lot.
        quantity: The shares in the lot.
        quantity_available: The shares of the lot that can be sold.
        book_cost_basis: The lot's book cost basis.
        tax_cost_basis: The lot's tax cost basis.
        book_proceeds: The lot's book proceeds.
        cost_per_share: The lot's cost per share.
        open_date: The day the lot was opened.
        term: The lot's holding term.
        is_selectable: Whether the lot can be chosen when selling.
    """

    open_lot_id: str | None = text_field()
    account_number: str = guaranteed(text_field())
    instrument_id: str | None = id_field()
    open_tran_type: str | None = text_field()
    quantity: Decimal | None = number_field()
    quantity_available: Decimal | None = number_field()
    book_cost_basis: Decimal | None = number_field()
    tax_cost_basis: Decimal | None = number_field()
    book_proceeds: Decimal | None = number_field()
    cost_per_share: Decimal | None = number_field()
    open_date: datetime.date | None = date_field()
    term: str | None = text_field()
    is_selectable: bool | None = boolean_field()


class SelectedTaxLot(Model):
    """One tax lot a sell order selected: which open lot, and how many of its shares.

    It declares the fields below; every other key is in ``.raw``. Every field but
    ``account_number``, which the read checks names the account read, may be ``None`` when
    Robinhood leaves it out, sends it null or sends an empty string. Quantities and amounts are
    exact ``Decimal`` values, as Robinhood wrote them; the lot's open date is a
    ``datetime.date``; the selection and lot ids and the term are text, as sent. Each field is a
    key Robinhood's answers have been seen to carry. ``tax_cost_basis_per_share`` came back
    ``null`` in every live read, so it stays in ``.raw``.

    Attributes:
        id: The selection's id.
        open_lot_id: The id of the open lot selected.
        account_number: The number of the account holding the lot.
        instrument_id: The id of the lot's instrument.
        order_id: The id of the order that selected the lot.
        original_quantity: The shares the lot held when it was selected.
        active_quantity: The shares of the lot the order sells.
        term: The lot's holding term.
        tax_lot_open_date: The day the lot was opened.
    """

    id: str | None = text_field()
    open_lot_id: str | None = text_field()
    account_number: str = guaranteed(text_field())
    instrument_id: str | None = id_field()
    order_id: str | None = id_field()
    original_quantity: Decimal | None = number_field()
    active_quantity: Decimal | None = number_field()
    term: str | None = text_field()
    tax_lot_open_date: datetime.date | None = date_field()


class ClosedTaxLot(Model):
    """One tax lot a sell order closed.

    It declares the fields below; every other key is in ``.raw``. Every field but
    ``account_number``, which the read checks names the account read, may be ``None`` when
    Robinhood leaves it out, sends it null or sends an empty string. Quantities and amounts are
    exact ``Decimal`` values, as Robinhood wrote them; the open date is a ``datetime.date``; the
    lot id and the term are text, as sent. Each field is a key Robinhood's answers have been seen
    to carry. ``cost_per_share`` and ``is_wash_sale`` came back ``null`` in every live read, so
    they stay in ``.raw``.

    Attributes:
        account_number: The number of the account holding the lot.
        book_cost_basis: The lot's book cost basis.
        book_proceeds: The lot's book proceeds.
        instrument_id: The id of the lot's instrument.
        open_date: The day the lot was opened.
        open_lot_id: The lot's id, which a sell of specific lots names.
        open_tran_type: The kind of transaction that opened the lot.
        quantity: The shares in the lot.
        tax_cost_basis: The lot's tax cost basis.
        term: The lot's holding term.
    """

    account_number: str = guaranteed(text_field())
    book_cost_basis: Decimal | None = number_field()
    book_proceeds: Decimal | None = number_field()
    instrument_id: str | None = id_field()
    open_date: datetime.date | None = date_field()
    open_lot_id: str | None = text_field()
    open_tran_type: str | None = text_field()
    quantity: Decimal | None = number_field()
    tax_cost_basis: Decimal | None = number_field()
    term: str | None = text_field()


_OrderLot = TypeVar("_OrderLot", SelectedTaxLot, ClosedTaxLot)


def read_open_lots(
    state: ClientState, symbol: str, account_number: object
) -> Routine[list[TaxLot]]:
    """Read one stock's open tax lots in the default account, or the account or accounts given.

    The listing is read, then each account's open positions, one account at a time. An account
    whose open positions hold the symbol reads its lots of their instrument, so a delisted stock
    the symbol search leaves out still reads. When an account holds none, the symbol's
    instrument is looked up once, after every positions read, and that account reads its lots
    of it; if Robinhood doesn't know the symbol but another account holds it, the account
    holding none reads no lots. Then every page of each account's lots is read, one account at
    a time. A failure at any step stops the call before the next request. Each position and
    lot built must be of the account its read was for, as ``account_of_read`` checks it.

    Args:
        state: The client's state.
        symbol: The stock's symbol; trimmed and upper-cased, checked before anything is
            sent. A position holds it when its ``symbol`` equals it ignoring ASCII letter
            case and it names an instrument.
        account_number: ``None`` for the default account, a number, or a sequence of them; its form
            is checked before anything is sent.

    Returns:
        Every lot, in the order of the accounts given, each account's in Robinhood's order;
        no partial list on a failure.

    Raises:
        TypeError: ``symbol`` isn't a ``str``, or ``account_number``'s form is refused as
            ``checked_account_numbers`` refuses it; nothing is sent.
        ValueError: ``symbol`` is empty after trimming or holds a comma, or
            ``account_number``'s form is refused, with nothing sent; or as
            ``read_accounts_asked`` raises it.
        DefaultAccountError: As ``read_accounts_asked`` raises it.
        UnknownSymbolError: No account read holds the symbol, and Robinhood doesn't know it.
        IncompleteResponseError: The instrument looked up has no id.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or the instrument lookup's answer has no ``results`` list, more than one
            instrument, or a result that isn't an object; or two open positions of one account
            hold the symbol with different instruments; or a position or a lot is of another
            account than the one its read was for, or names none.
        UnreadableFieldError: A position or a lot holds a value its model can't read, or the
            listing can't be read, as ``read_accounts_asked`` raises it.
    """
    sent = normalize_symbol(symbol)
    numbers = checked_account_numbers(account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    held: dict[str, str | None] = {}
    for number in accounts.asked:
        one = AccountsAsked(asked=(number,), listed=accounts.listed)
        positions = yield from read_positions(state, one, open_only=True)
        held[number] = _held_instrument(positions, sent)
    instruments = yield from _instruments(state, sent, held)
    params = {"sort_type": "date", "sort_direction": "DESC", "fetch_max_abs_values": "true"}
    return (
        yield from read_each_account(
            state,
            AccountsAsked(asked=tuple(instruments), listed=accounts.listed),
            TaxLot,
            BuiltAccount(_lot_account),
            record="a lot",
            read=lambda number: (open_lots_url(number, instruments[number]), params),
        )
    )


def _held_instrument(positions: list[StockPosition], symbol: str) -> str | None:
    """Return the instrument of the open positions holding ``symbol``, lower-cased, or ``None``.

    Raises:
        UnexpectedResponseError: Two of them name different instruments.
    """
    matches = [
        (position, position.instrument_id.lower())
        for position in positions
        if position.instrument_id is not None
        and position.symbol is not None
        and position.symbol.translate(_ASCII_UPPER) == symbol
    ]
    named = {instrument for _, instrument in matches}
    if len(named) > 1:
        detail = "two positions of one account hold the symbol with different instruments"
        body = [position.raw for position, _ in matches]
        raise UnexpectedResponseError(method="GET", url=POSITIONS, body=body, detail=detail)
    return next(iter(named), None)


def _instruments(
    state: ClientState, symbol: str, held: dict[str, str | None]
) -> Routine[dict[str, str]]:
    """Return each account's instrument: its positions', else the lookup's, in ``held``'s order.

    The lookup runs only when an account holds no position in ``symbol``. An account whose
    instrument neither gives is left out.

    Raises:
        UnknownSymbolError: No account holds ``symbol``, and Robinhood doesn't know it.
        IncompleteResponseError: As ``instrument_id_for_symbol`` raises it.
        UnexpectedResponseError: As ``instrument_id_for_symbol`` raises it.
    """
    resolved = {number: instrument for number, instrument in held.items() if instrument}
    if len(resolved) == len(held):
        return resolved
    try:
        looked_up = yield from instrument_id_for_symbol(state, symbol)
    except UnknownSymbolError:
        if not resolved:
            raise
        return resolved
    return {number: instrument or looked_up for number, instrument in held.items()}


def _lot_account(lot: TaxLot) -> str | None:
    return lot.account_number


@overload
def read_order_lots(
    state: ClientState,
    order_id: str,
    account_number: str | None,
    kind: Literal["selected"],
) -> Routine[list[SelectedTaxLot]]: ...


@overload
def read_order_lots(
    state: ClientState,
    order_id: str,
    account_number: str | None,
    kind: Literal["closed"],
) -> Routine[list[ClosedTaxLot]]: ...


def read_order_lots(
    state: ClientState,
    order_id: str,
    account_number: str | None,
    kind: OrderLotKind,
) -> Routine[list[SelectedTaxLot] | list[ClosedTaxLot]]:
    """Read the tax lots one order selected or closed, in one account, every page.

    Args:
        state: The client's state.
        order_id: The order's id; checked before anything is sent.
        account_number: The account's number, or ``None`` for the default; checked before
            anything is sent.
        kind: Which lots are read: ``"selected"``, the lots the order selected, each read as
            a ``SelectedTaxLot``; ``"closed"``, the lots it closed, each read as a
            ``ClosedTaxLot``.

    Returns:
        Every page's lots, in order.

    Raises:
        TypeError: ``order_id`` or ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``order_id`` breaks the order-id rule, or ``account_number`` isn't
            ASCII letters and digits, with nothing sent; or ``account_number`` isn't one of
            the listed accounts, or matches two of them only when letter case is ignored.
        DefaultAccountError: Without a number, Robinhood lists no account, or lists several and
            marks none or several as the default.
        UnexpectedResponseError: A page of the listing or of the lots isn't a page of results,
            or links off Robinhood's hosts; or a lot is of another account than the one read,
            or names none.
        UnreadableFieldError: A lot holds a value its model can't read, or the listing can't
            be read, as ``read_accounts_asked`` raises it.
    """
    checked = check_order_id(order_id)
    accounts = yield from read_accounts_asked(
        state, None if account_number is None else check_account_number(account_number)
    )
    url = order_lots_url(checked, kind)
    entries = yield from paginate(
        state, url, params={"account_number": accounts.asked[0], "fetch_max_abs_values": "true"}
    )
    if kind == "selected":
        return _lots_of_the_account(SelectedTaxLot, entries, accounts, url)
    return _lots_of_the_account(ClosedTaxLot, entries, accounts, url)


def _lots_of_the_account(
    model: type[_OrderLot], entries: list[JSONValue], accounts: AccountsAsked, url: str
) -> list[_OrderLot]:
    """Build each entry as ``model``, raising unless the lot is of the one account read.

    Raises:
        UnexpectedResponseError: A lot is of another account than the one read, or names
            none; the entry is the ``body``.
        UnreadableFieldError: A lot holds a value its model can't read.
    """
    lots = [build(model, entry) for entry in entries]
    for lot, entry in zip(lots, entries, strict=True):
        account_of_read(
            lot.account_number, accounts.listed, accounts.asked, record="a lot", url=url, body=entry
        )
    return lots


class SyncMethods(SyncCore):
    """The tax-lot methods on ``Client``."""

    @requires_login
    def get_tax_lots(
        self, symbol: str, *, account_number: str | Sequence[str] | None = None
    ) -> list[TaxLot]:
        """Read one stock's open tax lots in the default account, or the account or accounts given.

        It reads the account listing, then each account's open positions, one account at a
        time. An account whose open positions hold ``symbol`` (its ``symbol`` equal ignoring
        ASCII letter case) reads its lots of their instrument, so a delisted stock still held
        reads. When an account holds none, the stock's instrument is looked up once, after every
        positions read, and that account reads its lots of it; if Robinhood doesn't know
        ``symbol`` but another account holds it, the account holding none reads no lots. Then it
        reads every page of each account's lots.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            Every open lot, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnknownSymbolError: No account read holds ``symbol``, and Robinhood doesn't know it.
            IncompleteResponseError: The instrument looked up has no id.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when ``symbol`` isn't a ``str``.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when ``symbol`` is empty after trimming or holds a comma.
            UnreadableFieldError: A position or a lot holds a value its model can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` other than ``true``, ``false``, ``null`` or ``""``, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results`` list,
                more than one instrument, or a result that isn't an object; or two open positions
                of one account hold ``symbol`` with different instruments; or a position or a lot
                is of an account not asked for, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_open_lots(self._state, symbol, account_number))

    @requires_login
    def get_selected_tax_lots(
        self, order_id: str, *, account_number: str | None = None
    ) -> list[SelectedTaxLot]:
        """Read the tax lots one sell order selected, reading every page.

        Robinhood refuses it for an order whose lots weren't chosen: a ``StockOrder`` whose
        ``tax_lot_selection_type`` is ``"fifo"`` or ``None``.

        Args:
            order_id: The order's id.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every lot the order selected, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``order_id`` or ``account_number`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``, or ``account_number`` isn't ASCII letters and
                digits only, isn't one of the listed accounts, or matches two of them only
                when letter case is ignored.
            UnreadableFieldError: A lot holds a value its model can't read; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default`` other
                than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the default
                account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a lot is of another account than the one read, or names
                none.
            RequestFailedError: A request failed.
            RequestRefusedError: The order's lots were chosen first-in-first-out or not at
                all, which Robinhood refuses with status 400.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_order_lots(self._state, order_id, account_number, "selected"))

    @requires_login
    def get_closed_tax_lots(
        self, order_id: str, *, account_number: str | None = None
    ) -> list[ClosedTaxLot]:
        """Read the tax lots one sell order closed, reading every page.

        Upstream robin_stocks PR 1648 reports that the closed lots are empty until the order
        settles, so a read before then may return ``[]``.

        Robinhood refuses it for an order whose lots weren't chosen: a ``StockOrder`` whose
        ``tax_lot_selection_type`` is ``"fifo"`` or ``None``.

        Args:
            order_id: The order's id.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every lot the order closed, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``order_id`` or ``account_number`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``, or ``account_number`` isn't ASCII letters and
                digits only, isn't one of the listed accounts, or matches two of them only
                when letter case is ignored.
            UnreadableFieldError: A lot holds a value its model can't read; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default`` other
                than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the default
                account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a lot is of another account than the one read, or names
                none.
            RequestFailedError: A request failed.
            RequestRefusedError: The order's lots were chosen first-in-first-out or not at
                all, which Robinhood refuses with status 400.
            LoginRequiredError: The client isn't logged in.
        """
        return self._run(read_order_lots(self._state, order_id, account_number, "closed"))


class AsyncMethods(AsyncCore):
    """The tax-lot methods on ``AsyncClient``, as coroutines."""

    @requires_login
    async def get_tax_lots(
        self, symbol: str, *, account_number: str | Sequence[str] | None = None
    ) -> list[TaxLot]:
        """Read one stock's open tax lots in the default account, or the account or accounts given.

        It reads the account listing, then each account's open positions, one account at a
        time. An account whose open positions hold ``symbol`` (its ``symbol`` equal ignoring
        ASCII letter case) reads its lots of their instrument, so a delisted stock still held
        reads. When an account holds none, the stock's instrument is looked up once, after every
        positions read, and that account reads its lots of it; if Robinhood doesn't know
        ``symbol`` but another account holds it, the account holding none reads no lots. Then it
        reads every page of each account's lots.

        Args:
            symbol: The stock's symbol; trimmed and upper-cased.
            account_number: The account or accounts to read (a ``str``, or a sequence of ``str``);
                ``None`` reads the default account.

        Returns:
            Every open lot, in the order of the accounts given, each account's records in
            Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            UnknownSymbolError: No account read holds ``symbol``, and Robinhood doesn't know it.
            IncompleteResponseError: The instrument looked up has no id.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when ``symbol`` isn't a ``str``.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when ``symbol`` is empty after trimming or holds a comma.
            UnreadableFieldError: A position or a lot holds a value its model can't read; or a
                listed entry isn't a JSON object, or, without ``account_number``, has an
                ``is_default`` other than ``true``, ``false``, ``null`` or ``""``, or, given
                ``account_number``, has an ``account_number`` that isn't a string; or, without
                ``account_number``, the default account has no number or one that isn't ASCII
                letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results`` list,
                more than one instrument, or a result that isn't an object; or two open positions
                of one account hold ``symbol`` with different instruments; or a position or a lot
                is of an account not asked for, or names none.
            RequestFailedError: A request failed.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_open_lots(self._state, symbol, account_number))

    @requires_login
    async def get_selected_tax_lots(
        self, order_id: str, *, account_number: str | None = None
    ) -> list[SelectedTaxLot]:
        """Read the tax lots one sell order selected, reading every page.

        Robinhood refuses it for an order whose lots weren't chosen: a ``StockOrder`` whose
        ``tax_lot_selection_type`` is ``"fifo"`` or ``None``.

        Args:
            order_id: The order's id.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every lot the order selected, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``order_id`` or ``account_number`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``, or ``account_number`` isn't ASCII letters and
                digits only, isn't one of the listed accounts, or matches two of them only
                when letter case is ignored.
            UnreadableFieldError: A lot holds a value its model can't read; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default`` other
                than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the default
                account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a lot is of another account than the one read, or names
                none.
            RequestFailedError: A request failed.
            RequestRefusedError: The order's lots were chosen first-in-first-out or not at
                all, which Robinhood refuses with status 400.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_order_lots(self._state, order_id, account_number, "selected"))

    @requires_login
    async def get_closed_tax_lots(
        self, order_id: str, *, account_number: str | None = None
    ) -> list[ClosedTaxLot]:
        """Read the tax lots one sell order closed, reading every page.

        Upstream robin_stocks PR 1648 reports that the closed lots are empty until the order
        settles, so a read before then may return ``[]``.

        Robinhood refuses it for an order whose lots weren't chosen: a ``StockOrder`` whose
        ``tax_lot_selection_type`` is ``"fifo"`` or ``None``.

        Args:
            order_id: The order's id.
            account_number: The account's number, or ``None`` for the default account.

        Returns:
            Every lot the order closed, in Robinhood's order; ``[]`` when there is none.

        Raises:
            DefaultAccountError: Without ``account_number``, Robinhood lists no account, or lists
                several and marks none or several as the default.
            TypeError: ``order_id`` or ``account_number`` isn't a ``str``.
            ValueError: ``order_id`` is empty or holds a character other than an ASCII
                letter, a digit or ``-``, or ``account_number`` isn't ASCII letters and
                digits only, isn't one of the listed accounts, or matches two of them only
                when letter case is ignored.
            UnreadableFieldError: A lot holds a value its model can't read; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default`` other
                than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the default
                account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or a lot is of another account than the one read, or names
                none.
            RequestFailedError: A request failed.
            RequestRefusedError: The order's lots were chosen first-in-first-out or not at
                all, which Robinhood refuses with status 400.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_order_lots(self._state, order_id, account_number, "closed"))
