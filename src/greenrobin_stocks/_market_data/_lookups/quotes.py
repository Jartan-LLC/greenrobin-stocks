"""Quote lookups: the routines behind the quote and price methods, and operations for other areas.

Each routine checks its inputs before its first request. Requests go through the request
path, whose exceptions reach the caller unchanged except where the batched read marks the
inactive-instruments 400.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, TypeVar, cast, get_args

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._inputs.flag_input import check_bool
from greenrobin_stocks._market_data._lookups.checks import check_instrument_id
from greenrobin_stocks._market_data._lookups.instruments import instrument_id_for_symbol
from greenrobin_stocks._market_data._lookups.models import Pricebook, StockQuote
from greenrobin_stocks._market_data._lookups.urls import QUOTES, market_quote_url, pricebook_url
from greenrobin_stocks._market_data._shared import (
    InstrumentRef,
    Matching,
    NoPrice,
    PriceField,
    PriceType,
    SymbolsEndpoint,
    UnknownSymbol,
    UnknownSymbolError,
    normalize_symbol,
    normalize_symbols,
    read_by_symbols,
    record_symbol,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._orders.choices import match_choice
from greenrobin_stocks._request import IncompleteResponseError, request

_T = TypeVar("_T")

PRICE_TYPES: tuple[str, ...] = get_args(PriceType)
# The most symbols one quotes request carries. Robinhood limits the URL's length here:
# measured 2026-11-22, 1187 symbols accepted (a URL of 8.2 KB), 1218 refused (414).
# Symbols vary in length, so the batch stays well under that.
QUOTES_BATCH = 500
_QUOTES_ENDPOINT = SymbolsEndpoint(QUOTES, QUOTES_BATCH)


def _check_price_type(price_type: object) -> PriceType | None:
    if price_type is None:
        return None
    member = match_choice(price_type, "price_type", PRICE_TYPES)
    if member is not None:
        return cast("PriceType", member)
    listed = ", ".join(repr(value) for value in PRICE_TYPES)
    # match_choice has refused anything but a str.
    shown = str.__repr__(cast("str", price_type))
    msg = f"price_type must be {listed} or None, not {shown}"
    raise ValueError(msg)


def _build_quote(_symbol: str, item: Mapping[str, Any]) -> StockQuote:
    return build(StockQuote, item)


def _by_symbol(
    build_entry: Callable[[str, Mapping[str, Any]], _T],
) -> Matching[_T, UnknownSymbol]:
    return Matching(field="symbol", read=record_symbol, build=build_entry, missing=UnknownSymbol)


def _instrument_ref(symbol: str, item: Mapping[str, Any]) -> InstrumentRef:
    quote = _build_quote(symbol, item)
    if quote.instrument_id is None:
        raise IncompleteResponseError("instrument_id", subject=symbol)
    return InstrumentRef(symbol=symbol, id=quote.instrument_id.lower())


def _non_regular_trade_is_later(quote: StockQuote) -> bool:
    if quote.last_non_reg_trade_price is None:
        return False
    if quote.last_trade_price is None:
        return True
    non_regular_time = quote.venue_last_non_reg_trade_time
    regular_time = quote.venue_last_trade_time
    return (
        non_regular_time is not None
        and regular_time is not None
        and non_regular_time > regular_time
    )


@dataclass(frozen=True)
class _MissingPrice:
    # The quote field the price rule read, which had no value.
    field: PriceField


def _picked_price(
    quote: StockQuote, asked: PriceType | None, include_extended_hours: bool
) -> Decimal | _MissingPrice:
    # The price the rule picks, or a record of the field it read when that field has no
    # value. Each non-regular branch is taken only when its price is present: the first
    # because _non_regular_trade_is_later checks it (hence the cast), the second by its own
    # check. So the record only ever names the asked field or the last trade. The
    # extended-hours price carries no time, so nothing shows it is newer than another trade:
    # it is the last resort, reached only with neither a last trade nor a non-regular one.
    if asked is not None:
        price = quote.ask_price if asked == "ask_price" else quote.bid_price
        return _MissingPrice(asked) if price is None else price
    if include_extended_hours and _non_regular_trade_is_later(quote):
        return cast("Decimal", quote.last_non_reg_trade_price)
    if quote.last_trade_price is not None:
        return quote.last_trade_price
    if include_extended_hours and quote.last_extended_hours_trade_price is not None:
        return quote.last_extended_hours_trade_price
    return _MissingPrice("last_trade_price")


def select_price(
    quote: StockQuote,
    *,
    price_type: PriceType | None = None,
    include_extended_hours: bool = True,
) -> Decimal:
    """Pick a quote's latest price by ``get_latest_price``'s rule, raising when it is missing.

    ``get_latest_price`` states the rule, and marks a missing price with ``NoPrice``; this
    raises instead, for a caller that needs the price. The quote gives no time for
    ``last_extended_hours_trade_price``, so the rule never compares it: it takes that price
    only as a last resort, when the quote has neither a last trade nor a non-regular trade.

    Example:
        >>> from greenrobin_stocks import IncompleteResponseError, StockQuote
        >>> from greenrobin_stocks._market_data import select_price
        >>> from greenrobin_stocks._models.base import build
        >>> quote = build(StockQuote, {"symbol": "AAPL", "last_trade_price": "1.20"})
        >>> select_price(quote)
        Decimal('1.20')
        >>> try:
        ...     select_price(quote, price_type="bid_price")
        ... except IncompleteResponseError as error:
        ...     print(error)
        Robinhood's answer for 'AAPL' has no bid_price; Robinhood may have changed its API: report it at https://github.com/Jartan-LLC/greenrobin-stocks/issues

    Args:
        quote: The quote.
        price_type: ``"ask_price"`` or ``"bid_price"`` for that price; ``None`` for the
            latest trade.
        include_extended_hours: Whether a trade outside regular hours counts.

    Returns:
        The price.

    Raises:
        TypeError: ``price_type`` is neither ``None`` nor a ``str``.
        ValueError: ``price_type`` is a ``str`` other than ``"ask_price"`` and
            ``"bid_price"``.
        IncompleteResponseError: The quote has no such price, naming the asked field, or
            ``last_trade_price`` when no trade price is present.
    """
    picked = _picked_price(quote, _check_price_type(price_type), include_extended_hours)
    if isinstance(picked, _MissingPrice):
        raise IncompleteResponseError(picked.field, subject=quote.symbol)
    return picked


def instrument_refs_for_symbols(
    state: ClientState, input_symbols: object
) -> Routine[list[InstrumentRef | UnknownSymbol]]:
    """Read several symbols' instrument ids, one quotes request per ``QUOTES_BATCH``.

    Args:
        state: The client's state.
        input_symbols: One symbol, or an iterable of symbols, as ``get_quotes`` takes them.

    Returns:
        One entry per distinct symbol, in the order first asked: its ``InstrumentRef``, or
        ``UnknownSymbol`` when Robinhood has no quote for it.

    Raises:
        TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
        ValueError: A symbol is empty after trimming or holds a comma; nothing is sent.
        IncompleteResponseError: A quote has no ``instrument_id``, naming its symbol.
        UnexpectedResponseError: An answer doesn't match its symbols one to one.
        RequestFailedError: Any other request failure, for the whole call.
        UnreadableFieldError: A quote holds a value a field can't read.
    """
    symbols = normalize_symbols(input_symbols)
    return (
        yield from read_by_symbols(state, _QUOTES_ENDPOINT, symbols, _by_symbol(_instrument_ref))
    )


def quotes_for_symbols(
    state: ClientState, input_symbols: object
) -> Routine[list[StockQuote | UnknownSymbol]]:
    """Read several symbols' quotes, one request per ``QUOTES_BATCH``: ``get_quotes``'s routine.

    Args:
        state: The client's state.
        input_symbols: One symbol, or an iterable of symbols.

    Returns:
        One entry per distinct symbol, in the order first asked: its quote, or
        ``UnknownSymbol``.

    Raises:
        TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
        ValueError: A symbol is empty after trimming or holds a comma; nothing is sent.
        UnexpectedResponseError: An answer doesn't match its symbols one to one.
        RequestFailedError: Any other request failure, a 400 with another body included, for
            the whole call.
    """
    return (yield from _quotes(state, normalize_symbols(input_symbols)))


def _quotes(state: ClientState, symbols: list[str]) -> Routine[list[StockQuote | UnknownSymbol]]:
    return (yield from read_by_symbols(state, _QUOTES_ENDPOINT, symbols, _by_symbol(_build_quote)))


def quote_for_symbol(state: ClientState, symbol: str) -> Routine[StockQuote]:
    """Read one symbol's quote with one ``quotes/?symbols=`` request.

    ``stock_quote_by_symbol`` reads the same model with two requests: the instrument id,
    then ``marketdata/quotes/<id>/``.

    Args:
        state: The client's state.
        symbol: The symbol; trimmed and upper-cased before it is sent.

    Returns:
        The quote.

    Raises:
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        ValueError: ``symbol`` is empty after trimming or holds a comma; nothing is sent.
        UnknownSymbolError: Robinhood has no quote for the symbol.
        UnexpectedResponseError: The answer doesn't match the symbol.
        RequestFailedError: Any other request failure.
    """
    sent = normalize_symbol(symbol)
    [entry] = yield from _quotes(state, [sent])
    if isinstance(entry, UnknownSymbol):
        raise UnknownSymbolError(sent)
    return entry


def _price_or_marker(
    symbol: str, quote: StockQuote, asked: PriceType | None, include_extended_hours: bool
) -> Decimal | NoPrice:
    picked = _picked_price(quote, asked, include_extended_hours)
    if isinstance(picked, _MissingPrice):
        return NoPrice(symbol=symbol, field=picked.field)
    return picked


def price_or_no_price(
    quote: StockQuote,
    *,
    price_type: PriceType | None = None,
    include_extended_hours: bool = True,
) -> Decimal | NoPrice:
    """Pick a quote's latest price as ``select_price`` does, marking a missing one instead.

    Where ``select_price`` raises ``IncompleteResponseError`` naming a field, this returns a
    ``NoPrice`` naming that field. A quote with no ``symbol`` gives a ``NoPrice`` whose
    ``symbol`` is ``""``.

    Example:
        >>> from greenrobin_stocks import StockQuote
        >>> from greenrobin_stocks._market_data import price_or_no_price
        >>> from greenrobin_stocks._models.base import build
        >>> quote = build(StockQuote, {"symbol": "AAPL", "last_trade_price": "1.20"})
        >>> price_or_no_price(quote)
        Decimal('1.20')
        >>> price_or_no_price(quote, price_type="bid_price")
        NoPrice(symbol='AAPL', field='bid_price')

    Args:
        quote: The quote.
        price_type: ``"ask_price"`` or ``"bid_price"`` for that price; ``None`` for the
            latest trade.
        include_extended_hours: Whether a trade outside regular hours counts.

    Returns:
        The price, or a ``NoPrice`` naming the asked field, or ``last_trade_price`` when no
        trade price is present.

    Raises:
        TypeError: ``price_type`` is neither ``None`` nor a ``str``.
        ValueError: ``price_type`` is a ``str`` other than ``"ask_price"`` and
            ``"bid_price"``.
    """
    return _price_or_marker(
        quote.symbol or "", quote, _check_price_type(price_type), include_extended_hours
    )


def latest_prices(
    state: ClientState,
    input_symbols: object,
    *,
    price_type: PriceType | None,
    include_extended_hours: bool,
) -> Routine[list[Decimal | UnknownSymbol | NoPrice]]:
    """``get_latest_price``: quotes in batches of ``QUOTES_BATCH``; unknowns and gaps marked."""
    asked = _check_price_type(price_type)
    check_bool("include_extended_hours", include_extended_hours)
    symbols = normalize_symbols(input_symbols)

    def price_of(symbol: str, item: Mapping[str, Any]) -> Decimal | NoPrice:
        return _price_or_marker(symbol, _build_quote(symbol, item), asked, include_extended_hours)

    return (yield from read_by_symbols(state, _QUOTES_ENDPOINT, symbols, _by_symbol(price_of)))


def stock_quote_by_id(state: ClientState, stock_id: str) -> Routine[StockQuote]:
    """``get_stock_quote_by_id``: one request; any failure, a 404 included, raises."""
    instrument_id = check_instrument_id(stock_id, argument="stock_id")
    answer = yield from request(state, "GET", market_quote_url(instrument_id))
    return build(StockQuote, answer)


def stock_quote_by_symbol(state: ClientState, symbol: str) -> Routine[StockQuote]:
    """``get_stock_quote_by_symbol``: the instrument id, then ``marketdata/quotes/<id>/``.

    ``quote_for_symbol`` reads the same model with one ``quotes/?symbols=`` request.
    """
    instrument_id = yield from instrument_id_for_symbol(state, symbol)
    return (yield from stock_quote_by_id(state, instrument_id))


def pricebook_by_id(state: ClientState, stock_id: str) -> Routine[Pricebook]:
    """``get_pricebook_by_id``: one request; any failure, a 404 or 403 included, raises."""
    instrument_id = check_instrument_id(stock_id, argument="stock_id")
    answer = yield from request(state, "GET", pricebook_url(instrument_id))
    return build(Pricebook, answer)


def pricebook_by_symbol(state: ClientState, symbol: str) -> Routine[Pricebook]:
    """``get_pricebook_by_symbol``: the instrument id, then the pricebook by id."""
    instrument_id = yield from instrument_id_for_symbol(state, symbol)
    return (yield from pricebook_by_id(state, instrument_id))
