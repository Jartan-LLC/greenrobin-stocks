"""Tax lots as response models: a stock's open lots, and the lots an order selected or closed.

Each read reads the account listing once, then every page of its lots: the open-lot read those of
each account asked for, after the stock's instrument, one account at a time; an order-lot read those
of its one account.

It also holds the methods of both clients that read the tax lots.
"""

from collections.abc import Sequence
from decimal import Decimal
from typing import Literal, overload

from greenrobin_stocks._accounts._records.urls import OrderLotKind, open_lots_url, order_lots_url
from greenrobin_stocks._accounts._selection import (
    account_of_read,
    checked_account_numbers,
    listed_account_number,
    read_accounts_asked,
)
from greenrobin_stocks._core import AsyncCore, ClientState, Routine, SyncCore, requires_login
from greenrobin_stocks._market_data import instrument_id_for_symbol, normalize_symbol
from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    build,
    id_field,
    number_field,
    text_field,
)
from greenrobin_stocks._orders.ids import (
    check_order_id as check_order_id,  # noqa: PLC0414 -- re-exported, the tax-lot path kept
)
from greenrobin_stocks._request import paginate


class TaxLot(Model):
    """One open tax lot of one stock in one account: the shares bought together and their cost.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string.
    Quantities and amounts are exact ``Decimal`` values, as Robinhood wrote them; the lot
    id, the term and the date are text, as sent. Each field is a key Robinhood's answers
    have been seen to carry.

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
        open_date: When the lot was opened, as Robinhood wrote it.
        term: The lot's holding term.
        is_selectable: Whether the lot can be chosen when selling.
    """

    open_lot_id: str | None = text_field()
    account_number: str | None = text_field()
    instrument_id: str | None = id_field()
    open_tran_type: str | None = text_field()
    quantity: Decimal | None = number_field()
    quantity_available: Decimal | None = number_field()
    book_cost_basis: Decimal | None = number_field()
    tax_cost_basis: Decimal | None = number_field()
    book_proceeds: Decimal | None = number_field()
    cost_per_share: Decimal | None = number_field()
    open_date: str | None = text_field()
    term: str | None = text_field()
    is_selectable: bool | None = boolean_field()


class SelectedTaxLot(Model):
    """One tax lot a sell order selected: which open lot, and how many of its shares.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string.
    Quantities and amounts are exact ``Decimal`` values, as Robinhood wrote them; the
    selection and lot ids, the term and the date are text, as sent. Each field is a key
    Robinhood's answers have been seen to carry. ``tax_cost_basis_per_share`` came back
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
        tax_lot_open_date: When the lot was opened, as Robinhood wrote it.
    """

    id: str | None = text_field()
    open_lot_id: str | None = text_field()
    account_number: str | None = text_field()
    instrument_id: str | None = id_field()
    order_id: str | None = id_field()
    original_quantity: Decimal | None = number_field()
    active_quantity: Decimal | None = number_field()
    term: str | None = text_field()
    tax_lot_open_date: str | None = text_field()


class ClosedTaxLot(Model):
    """One tax lot a sell order closed.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string.
    Quantities and amounts are exact ``Decimal`` values, as Robinhood wrote them; the lot
    id, the term and the date are text, as sent. Each field is a key Robinhood's answers
    have been seen to carry. ``cost_per_share`` and ``is_wash_sale`` came back ``null`` in
    every live read, so they stay in ``.raw``.

    Attributes:
        account_number: The number of the account holding the lot.
        book_cost_basis: The lot's book cost basis.
        book_proceeds: The lot's book proceeds.
        instrument_id: The id of the lot's instrument.
        open_date: When the lot was opened, as Robinhood wrote it.
        open_lot_id: The lot's id, which a sell of specific lots names.
        open_tran_type: The kind of transaction that opened the lot.
        quantity: The shares in the lot.
        tax_cost_basis: The lot's tax cost basis.
        term: The lot's holding term.
    """

    account_number: str | None = text_field()
    book_cost_basis: Decimal | None = number_field()
    book_proceeds: Decimal | None = number_field()
    instrument_id: str | None = id_field()
    open_date: str | None = text_field()
    open_lot_id: str | None = text_field()
    open_tran_type: str | None = text_field()
    quantity: Decimal | None = number_field()
    tax_cost_basis: Decimal | None = number_field()
    term: str | None = text_field()


def read_open_lots(
    state: ClientState, symbol: str, account_number: object
) -> Routine[list[TaxLot]]:
    """Read one stock's open tax lots in the default account, or the account or accounts given.

    The listing is read, then the symbol's instrument, then every page of each account's lots, one
    account at a time; a failure at any step stops the call before the next request. Each lot built
    must be of the account its read was for, as ``account_of_read`` checks it.

    Args:
        state: The client's state.
        symbol: The stock's symbol; trimmed and upper-cased, checked before anything is
            sent.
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
        UnknownSymbolError: Robinhood doesn't know the symbol.
        IncompleteResponseError: The instrument has no id.
        UnexpectedResponseError: A page isn't a page of results, or links off Robinhood's
            hosts; or the instrument lookup's answer has no ``results`` list, more than one
            instrument, or a result that isn't an object; or a lot is of another account than
            the one its read was for, or names none.
        UnreadableFieldError: A lot holds a value its model can't read, or the listing can't
            be read, as ``read_accounts_asked`` raises it.
    """
    sent = normalize_symbol(symbol)
    numbers = checked_account_numbers(account_number)
    accounts = yield from read_accounts_asked(state, numbers)
    instrument_id = yield from instrument_id_for_symbol(state, sent)
    params = {"sort_type": "date", "sort_direction": "DESC", "fetch_max_abs_values": "true"}
    lots: list[TaxLot] = []
    for number in accounts.asked:
        url = open_lots_url(number, instrument_id)
        for entry in (yield from paginate(state, url, params=params)):
            lot = build(TaxLot, entry)
            account_of_read(
                lot.account_number,
                accounts.listed,
                (number,),
                record="a lot",
                url=url,
                body=lot.raw,
            )
            lots.append(lot)
    return lots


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
        UnreadableFieldError: A lot holds a value its model can't read, or the listing can't
            be read, as ``listed_account_number`` raises it.
    """
    checked = check_order_id(order_id)
    number = yield from listed_account_number(state, account_number)
    entries = yield from paginate(
        state,
        order_lots_url(checked, kind),
        params={"account_number": number, "fetch_max_abs_values": "true"},
    )
    if kind == "selected":
        return [build(SelectedTaxLot, entry) for entry in entries]
    return [build(ClosedTaxLot, entry) for entry in entries]


class SyncMethods(SyncCore):
    """The tax-lot methods on ``Client``."""

    @requires_login
    def get_tax_lots(
        self, symbol: str, *, account_number: str | Sequence[str] | None = None
    ) -> list[TaxLot]:
        """Read one stock's open tax lots in the default account, or the account or accounts given.

        It reads the account listing, then the stock's instrument, once, then every page of each
        account's lots.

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
            UnknownSymbolError: Robinhood doesn't know ``symbol``.
            IncompleteResponseError: The instrument has no id.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when ``symbol`` isn't a ``str``.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when ``symbol`` is empty after trimming or holds a comma.
            UnreadableFieldError: A lot holds a value its model can't read; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default`` other
                than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the default
                account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results`` list,
                more than one instrument, or a result that isn't an object; or a lot is of an
                account not asked for, or names none.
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
                Robinhood's hosts.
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
                Robinhood's hosts.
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

        It reads the account listing, then the stock's instrument, once, then every page of each
        account's lots.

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
            UnknownSymbolError: Robinhood doesn't know ``symbol``.
            IncompleteResponseError: The instrument has no id.
            TypeError: ``account_number`` isn't a ``str``, or a sequence of ``str``; a set or a
                generator raises it too. Also when ``symbol`` isn't a ``str``.
            ValueError: A number in ``account_number`` isn't ASCII letters and digits, the sequence
                is empty, or a number isn't one the listing holds, or matches two listed numbers
                only when letter case is ignored; a sequence's entry is named ``account_number[i]``.
                Also when ``symbol`` is empty after trimming or holds a comma.
            UnreadableFieldError: A lot holds a value its model can't read; or a listed entry
                isn't a JSON object, or, without ``account_number``, has an ``is_default`` other
                than ``true``, ``false``, ``null`` or ``""``, or, given ``account_number``, has an
                ``account_number`` that isn't a string; or, without ``account_number``, the default
                account has no number or one that isn't ASCII letters and digits.
            UnexpectedResponseError: A page isn't a page of results, or links off
                Robinhood's hosts; or the instrument lookup's answer has no ``results`` list,
                more than one instrument, or a result that isn't an object; or a lot is of an
                account not asked for, or names none.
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
                Robinhood's hosts.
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
                Robinhood's hosts.
            RequestFailedError: A request failed.
            RequestRefusedError: The order's lots were chosen first-in-first-out or not at
                all, which Robinhood refuses with status 400.
            LoginRequiredError: The client isn't logged in.
        """
        return await self._run(read_order_lots(self._state, order_id, account_number, "closed"))
