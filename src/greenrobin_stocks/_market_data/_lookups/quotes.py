"""Quote lookups: the routines behind the quote and price methods, and operations for other areas.

Each routine checks its inputs before its first request. Requests go through the request
path, whose exceptions reach the caller unchanged except where the batched read marks the
inactive-instruments 400.
"""

from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Literal, TypeAlias, cast, get_args

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data._lookups.assembly import read_by_symbols, record_symbol
from greenrobin_stocks._market_data._lookups.checks import check_instrument_id
from greenrobin_stocks._market_data._lookups.instruments import instrument_id_for_symbol
from greenrobin_stocks._market_data._lookups.models import Pricebook, StockQuote
from greenrobin_stocks._market_data._lookups.urls import QUOTES, market_quote_url, pricebook_url
from greenrobin_stocks._market_data._lookups.vocabulary import (
    InstrumentRef,
    NoPrice,
    PriceField,
    UnknownSymbol,
    UnknownSymbolError,
    normalize_symbol,
    normalize_symbols,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import IncompleteResponseError, request

# The quote prices a caller may ask for instead of the latest trade. A module-level name, so
# a method annotation that names it resolves at run time.
PriceType: TypeAlias = Literal["ask_price", "bid_price"]
PRICE_TYPES: tuple[str, ...] = get_args(PriceType)
# The most symbols one quotes request carries. Robinhood limits the URL's length here:
# measured 2026-11-22, 1187 symbols accepted (a URL of 8.2 KB), 1218 refused (414).
# Symbols vary in length, so the batch stays well under that.
QUOTES_BATCH = 500


def _check_price_type(price_type: object) -> PriceType | None:
    if price_type is None:
        return None
    if isinstance(price_type, str) and price_type in PRICE_TYPES:
        return cast("PriceType", price_type)
    listed = ", ".join(repr(value) for value in PRICE_TYPES)
    msg = f"price_type must be {listed} or None"
    raise ValueError(msg)


def _build_quote(item: Mapping[str, Any]) -> StockQuote:
    return build(StockQuote, item)


def _instrument_ref(item: Mapping[str, Any]) -> InstrumentRef:
    # The batched read matched the item to a symbol sent, so its symbol is that str.
    symbol: str = item["symbol"]
    quote = _build_quote(item)
    if quote.instrument_id is None:
        raise IncompleteResponseError("instrument_id", subject=symbol)
    if quote.instrument is None:
        raise IncompleteResponseError("instrument", subject=symbol)
    return InstrumentRef(symbol=symbol, id=quote.instrument_id.lower(), url=quote.instrument)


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


def _picked_price(
    quote: StockQuote, asked: PriceType | None, include_extended_hours: bool
) -> Decimal | PriceField:
    # The price the rule picks, or the field it read when that field has no value. The two
    # non-regular branches are taken only when their price is present (hence the cast), so a
    # missing price is always the asked field or the last trade.
    if asked is not None:
        price = quote.ask_price if asked == "ask_price" else quote.bid_price
        return asked if price is None else price
    if include_extended_hours and _non_regular_trade_is_later(quote):
        return cast("Decimal", quote.last_non_reg_trade_price)
    if include_extended_hours and quote.last_extended_hours_trade_price is not None:
        return quote.last_extended_hours_trade_price
    return "last_trade_price" if quote.last_trade_price is None else quote.last_trade_price


def select_price(
    quote: StockQuote,
    *,
    price_type: PriceType | None = None,
    include_extended_hours: bool = True,
) -> Decimal:
    """Pick a quote's latest price, by ``get_latest_price``'s rule, raising when it is missing.

    ``get_latest_price`` marks a missing price with ``NoPrice`` instead; a caller that needs
    the price calls this.

    The price picked:

    - ``price_type`` set: that field, whatever ``include_extended_hours`` says.
    - ``include_extended_hours=False``: ``last_trade_price``.
    - Otherwise: ``last_non_reg_trade_price`` when it is present and either
      ``last_trade_price`` is absent or both venue times are present and
      ``venue_last_non_reg_trade_time`` is the later; else
      ``last_extended_hours_trade_price`` when present; else ``last_trade_price``.

    The quote gives no time for ``last_extended_hours_trade_price``, so it isn't compared.

    Example:
        >>> from greenrobin_stocks import IncompleteResponseError, StockQuote
        >>> from greenrobin_stocks._market_data import select_price
        >>> from greenrobin_stocks._models.base import build
        >>> quote = build(StockQuote, {
        ...     "symbol": "AAPL", "ask_price": "1.25", "last_trade_price": "1.20",
        ...     "venue_last_trade_time": "2026-01-02T20:00:00Z",
        ...     "last_non_reg_trade_price": "1.22",
        ...     "venue_last_non_reg_trade_time": "2026-01-03T01:00:00Z",
        ... })
        >>> select_price(quote)
        Decimal('1.22')
        >>> select_price(quote, include_extended_hours=False)
        Decimal('1.20')
        >>> select_price(quote, price_type="ask_price")
        Decimal('1.25')
        >>> try:
        ...     select_price(quote, price_type="bid_price")
        ... except IncompleteResponseError as error:
        ...     print(error)
        Robinhood's answer for 'AAPL' has no bid_price

    Args:
        quote: The quote.
        price_type: ``"ask_price"`` or ``"bid_price"`` for that price; ``None`` for the
            latest trade.
        include_extended_hours: Whether a trade outside regular hours counts.

    Returns:
        The price.

    Raises:
        ValueError: ``price_type`` is none of ``"ask_price"``, ``"bid_price"`` and ``None``.
        IncompleteResponseError: The quote has no such price, naming the asked field, or
            ``last_trade_price`` when no trade price is present.
    """
    picked = _picked_price(quote, _check_price_type(price_type), include_extended_hours)
    if isinstance(picked, str):
        raise IncompleteResponseError(picked, subject=quote.symbol)
    return picked


def instrument_refs_for_symbols(
    state: ClientState, input_symbols: object
) -> Routine[list[InstrumentRef | UnknownSymbol]]:
    """Read several symbols' instrument ids and URLs, one quotes request per ``QUOTES_BATCH``.

    Args:
        state: The client's state.
        input_symbols: One symbol, or an iterable of symbols, as ``get_quotes`` takes them.

    Returns:
        One entry per distinct symbol, in the order first asked: its ``InstrumentRef``, or
        ``UnknownSymbol`` when Robinhood has no quote for it.

    Raises:
        TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
        ValueError: A symbol is empty after trimming or holds a comma; nothing is sent.
        IncompleteResponseError: A quote has no ``instrument_id`` or ``instrument``, naming
            its symbol.
        UnexpectedResponseError: An answer doesn't match its symbols one to one.
        RequestFailedError: Any other request failure, for the whole call.
    """
    symbols = normalize_symbols(input_symbols)
    return (
        yield from read_by_symbols(
            state, QUOTES, symbols, batch=QUOTES_BATCH, key=record_symbol, build=_instrument_ref
        )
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
    symbols = normalize_symbols(input_symbols)
    return (
        yield from read_by_symbols(
            state, QUOTES, symbols, batch=QUOTES_BATCH, key=record_symbol, build=_build_quote
        )
    )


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
    [entry] = yield from read_by_symbols(
        state, QUOTES, [sent], batch=QUOTES_BATCH, key=record_symbol, build=_build_quote
    )
    if isinstance(entry, UnknownSymbol):
        raise UnknownSymbolError(sent)
    return entry


def latest_price_for_symbol(
    state: ClientState,
    symbol: str,
    *,
    price_type: PriceType | None = None,
    include_extended_hours: bool = True,
) -> Routine[Decimal]:
    """Read one symbol's latest price, bid or ask, with one quotes request.

    Args:
        state: The client's state.
        symbol: The symbol; trimmed and upper-cased before it is sent.
        price_type: ``"ask_price"`` or ``"bid_price"`` for that price; ``None`` for the
            latest trade, as ``select_price`` picks it.
        include_extended_hours: Whether a trade outside regular hours counts.

    Returns:
        The price.

    Raises:
        ValueError: ``price_type`` isn't one of the values accepted, or ``symbol`` is empty
            after trimming or holds a comma; nothing is sent.
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        UnknownSymbolError: Robinhood has no quote for the symbol.
        IncompleteResponseError: The quote has no such price, naming the field.
        RequestFailedError: Any other request failure.
    """
    asked = _check_price_type(price_type)
    quote = yield from quote_for_symbol(state, symbol)
    return select_price(quote, price_type=asked, include_extended_hours=include_extended_hours)


def _price_or_marker(
    quote: StockQuote, asked: PriceType | None, include_extended_hours: bool
) -> Decimal | NoPrice:
    picked = _picked_price(quote, asked, include_extended_hours)
    if isinstance(picked, str):
        # The batched read matched the quote to a symbol sent, so its symbol is that str.
        return NoPrice(symbol=cast("str", quote.symbol), field=picked)
    return picked


def latest_prices(
    state: ClientState,
    input_symbols: object,
    *,
    price_type: PriceType | None,
    include_extended_hours: bool,
) -> Routine[list[Decimal | UnknownSymbol | NoPrice]]:
    """``get_latest_price``: quotes in batches of ``QUOTES_BATCH``; unknowns and gaps marked."""
    asked = _check_price_type(price_type)
    quotes = yield from quotes_for_symbols(state, input_symbols)
    return [
        entry
        if isinstance(entry, UnknownSymbol)
        else _price_or_marker(entry, asked, include_extended_hours)
        for entry in quotes
    ]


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
