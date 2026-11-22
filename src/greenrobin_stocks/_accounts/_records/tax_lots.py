"""Tax lots as response models: a stock's open lots, and the lots an order selected or closed.

Each read resolves its account once, then reads every page of its lots. The open-lot read
also sends the stock's latest price, which Robinhood requires, written as ``lot_price``
writes it.
"""

import decimal
from decimal import Decimal
from typing import TypeVar

from greenrobin_stocks._accounts._records.figures import written
from greenrobin_stocks._accounts._records.urls import OrderLotKind, open_lots_url, order_lots_url
from greenrobin_stocks._accounts._selection import resolve_account_number
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import (
    instrument_id_for_symbol,
    latest_price_for_symbol,
    normalize_symbol,
)
from greenrobin_stocks._models.base import (
    Model,
    boolean_field,
    build,
    id_field,
    number_field,
    text_field,
)
from greenrobin_stocks._request import paginate

# The characters that would move an order id out of its path segment, and the dot segments
# httpx2 resolves to a path above it. httpx2 sends a backslash as written, and a server that
# reads it as "/" would see "..\x" as a dot segment. Whitespace and non-printable characters
# are refused too: httpx2 raises its own InvalidURL on some, which isn't a ValueError.
_ORDER_ID_REFUSED = frozenset("/\\?#")
_DOT_SEGMENTS = (".", "..")


class TaxLot(Model):
    """One open tax lot of one stock in one account: the shares bought together and their cost.

    It declares the fields below; every other key is in ``.raw``. Every field may be
    ``None`` when Robinhood leaves it out, sends it null or sends an empty string.
    Quantities and amounts are exact ``Decimal`` values, as Robinhood wrote them; the lot
    id, the term and the date are text, as sent. The field names are those reported in
    upstream robin_stocks PR 1648. No response from this endpoint has been checked yet. A
    field Robinhood names otherwise reads as ``None``.

    Attributes:
        open_lot_id: The lot's id, which a sell of specific lots names.
        account_number: The number of the account holding the lot.
        instrument_id: The id of the lot's instrument.
        order_id: The id of the order that opened the lot.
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
    order_id: str | None = id_field()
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
    selection and lot ids, the term and the date are text, as sent. The field names are
    those reported in upstream robin_stocks PR 1648. No response from this endpoint has
    been checked yet. A field Robinhood names otherwise reads as ``None``.

    Attributes:
        id: The selection's id.
        open_lot_id: The id of the open lot selected.
        account_number: The number of the account holding the lot.
        instrument_id: The id of the lot's instrument.
        order_id: The id of the order that selected the lot.
        original_quantity: The shares the lot held when it was selected.
        active_quantity: The shares of the lot the order sells.
        tax_cost_basis_per_share: The lot's tax cost basis per share.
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
    tax_cost_basis_per_share: Decimal | None = number_field()
    term: str | None = text_field()
    tax_lot_open_date: str | None = text_field()


class ClosedTaxLot(Model):
    """One tax lot a sell order closed.

    It declares no field; read its data from ``.raw``. No response from this endpoint has
    been checked yet. Its keys are unknown.
    """


_Lot = TypeVar("_Lot", SelectedTaxLot, ClosedTaxLot)
_ORDER_LOT_KINDS: dict[type[SelectedTaxLot] | type[ClosedTaxLot], OrderLotKind] = {
    SelectedTaxLot: "selected",
    ClosedTaxLot: "closed",
}


def check_order_id(value: object) -> str:
    r"""Check an order id before it goes into a request's path.

    The id must be a non-empty string of printable characters, with no whitespace and none of
    ``/``, ``\``, ``?`` and ``#``, and be neither ``.`` nor ``..``. Neither message holds the
    value.

    Args:
        value: The caller's order id.

    Returns:
        ``value``, unchanged.

    Raises:
        TypeError: ``value`` isn't a ``str``.
        ValueError: ``value`` is empty, holds ``/``, ``\``, ``?``, ``#``, whitespace or a
            non-printable character, or is ``.`` or ``..``.

    >>> check_order_id("0f6b4a5e-1c2d-4e3f-8a9b-0c1d2e3f4a5b")
    '0f6b4a5e-1c2d-4e3f-8a9b-0c1d2e3f4a5b'
    >>> check_order_id("a b")  # doctest: +ELLIPSIS
    Traceback (most recent call last):
    ...
    ValueError: order_id must be a non-empty string without '/', '\', '?', '#', whitespace ...
    """
    if not isinstance(value, str):
        msg = "order_id must be a string"
        raise TypeError(msg)
    if (
        not value
        or _ORDER_ID_REFUSED.intersection(value)
        or any(char.isspace() or not char.isprintable() for char in value)
        or value in _DOT_SEGMENTS
    ):
        msg = (
            "order_id must be a non-empty string without '/', '\\', '?', '#', whitespace or a"
            " non-printable character, and not a dot segment"
        )
        raise ValueError(msg)
    return value


def lot_price(price: Decimal) -> str:
    """Write the price the open-lot read sends: rounded half up, to 2 places from $1, else 4.

    The threshold applies to the unrounded price, so ``0.99995`` is written ``1.0000``. The
    rounding runs in a context of its own, so the caller's ``decimal`` context changes no
    digit.

    Args:
        price: The stock's latest price.

    Returns:
        The price as a plain decimal string.

    >>> [lot_price(Decimal(p)) for p in ("12.345678", "0.38125", "1", "0.99995")]
    ['12.35', '0.3813', '1.00', '1.0000']
    """
    with decimal.localcontext(decimal.Context(prec=decimal.MAX_PREC)):
        step = Decimal("0.01") if price >= 1 else Decimal("0.0001")
        return written(price.quantize(step, rounding=decimal.ROUND_HALF_UP))


def read_open_lots(
    state: ClientState, symbol: str, account_number: str | None
) -> Routine[list[TaxLot]]:
    """Read one stock's open tax lots in one account, every page.

    The account is resolved, then the symbol's instrument and its latest price are read,
    then the lots; a failure at any step stops the call before the tax-lot request.

    Args:
        state: The client's state.
        symbol: The stock's symbol; trimmed and upper-cased, checked before anything is
            sent.
        account_number: The account's number, or ``None`` for the default; checked before
            anything is sent.

    Returns:
        Every page's lots, in order.

    Raises:
        TypeError: ``symbol`` or ``account_number`` isn't a ``str``; nothing is sent.
        ValueError: ``symbol`` is empty after trimming, or ``account_number`` isn't ASCII
            letters and digits; nothing is sent.
        DefaultAccountError: Without a number, none or several accounts are marked.
        UnknownSymbolError: Robinhood doesn't know the symbol.
        IncompleteResponseError: The quote has no price.
        UnreadableFieldError: A lot holds a value its model can't read, or the default
            account has no number or one that isn't ASCII letters and digits.
    """
    sent = normalize_symbol(symbol)
    number = yield from resolve_account_number(state, account_number)
    instrument_id = yield from instrument_id_for_symbol(state, sent)
    price = yield from latest_price_for_symbol(state, sent)
    entries = yield from paginate(
        state,
        open_lots_url(number, instrument_id),
        params={
            "sort_type": "date",
            "sort_direction": "DESC",
            "fetch_max_abs_values": "true",
            "price": lot_price(price),
        },
    )
    return [build(TaxLot, entry) for entry in entries]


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
            ASCII letters and digits; nothing is sent.
        DefaultAccountError: Without a number, none or several accounts are marked.
        UnreadableFieldError: A lot holds a value its model can't read, or the default
            account has no number or one that isn't ASCII letters and digits.
    """
    checked = check_order_id(order_id)
    number = yield from resolve_account_number(state, account_number)
    entries = yield from paginate(
        state,
        order_lots_url(checked, _ORDER_LOT_KINDS[model]),
        params={"account_number": number, "fetch_max_abs_values": "true"},
    )
    return [build(model, entry) for entry in entries]
