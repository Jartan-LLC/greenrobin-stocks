"""Tax lots as response models: a stock's open lots, and the lots an order selected or closed.

Each read reads the account listing once, then every page of its lots: the open-lot read those of
each account asked for, after the stock's instrument, one account at a time; an order-lot read those
of its one account.
"""

import re
from decimal import Decimal
from typing import TypeVar

from greenrobin_stocks._accounts._records.urls import OrderLotKind, open_lots_url, order_lots_url
from greenrobin_stocks._accounts._selection import (
    account_of_read,
    checked_account_numbers,
    listed_account_number,
    read_accounts_asked,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import instrument_id_for_symbol, normalize_symbol
from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    build,
    id_field,
    number_field,
    text_field,
)
from greenrobin_stocks._request import paginate

# The characters an order id may hold, which keep it one path segment; the order ids Robinhood
# has been seen to send are UUIDs, which fit. Anything else could end the id's path segment
# ("/", "?", "#"), be resolved by httpx2 ("." and ".."), be read as a separator by a server (a
# backslash, or "%2f" decoded) or make httpx2 raise its own InvalidURL, which isn't a
# ValueError (whitespace and control characters).
_ORDER_ID = re.compile(r"[A-Za-z0-9-]+")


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
    Robinhood's answers have been seen to carry. This field came back ``null`` in every live
    read, so it stays in ``.raw``: ``tax_cost_basis_per_share``.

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
    have been seen to carry. These fields came back ``null`` in every live read, so they
    stay in ``.raw``: ``cost_per_share`` and ``is_wash_sale``.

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


_Lot = TypeVar("_Lot", SelectedTaxLot, ClosedTaxLot)
_ORDER_LOT_KINDS: dict[type[SelectedTaxLot] | type[ClosedTaxLot], OrderLotKind] = {
    SelectedTaxLot: "selected",
    ClosedTaxLot: "closed",
}


def check_order_id(value: object) -> str:
    """Check an order id before it goes into a request's path.

    The id must be one or more ASCII letters, digits or ``-``, which keeps it one path
    segment. Neither message holds the value.

    Args:
        value: The caller's order id.

    Returns:
        ``value``, unchanged.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty or holds a character other than an ASCII letter, a
            digit or ``-``.

    >>> check_order_id("0f6b4a5e-1c2d-4e3f-8a9b-0c1d2e3f4a5b")
    '0f6b4a5e-1c2d-4e3f-8a9b-0c1d2e3f4a5b'
    >>> check_order_id("%2e%2e")
    Traceback (most recent call last):
    ...
    ValueError: order_id must be one or more ASCII letters, digits or '-'
    """
    if not isinstance(value, str):
        msg = "order_id must be a string"
        raise TypeError(msg)
    if _ORDER_ID.fullmatch(value) is None:
        msg = "order_id must be one or more ASCII letters, digits or '-'"
        raise ValueError(msg)
    return value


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


def read_order_lots(
    state: ClientState,
    order_id: str,
    account_number: str | None,
    model: type[_Lot],
) -> Routine[list[_Lot]]:
    """Read the tax lots one order selected or closed, in one account, every page.

    Args:
        state: The client's state.
        order_id: The order's id; checked before anything is sent.
        account_number: The account's number, or ``None`` for the default; checked before
            anything is sent.
        model: The model each lot is read as, which names the lots read.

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
        order_lots_url(checked, _ORDER_LOT_KINDS[model]),
        params={"account_number": number, "fetch_max_abs_values": "true"},
    )
    return [build(model, entry) for entry in entries]
