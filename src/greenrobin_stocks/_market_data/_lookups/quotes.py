"""Quote lookups: the routines behind the quote and price methods, and the operations for other areas.

Each routine checks its inputs before its first request and remembers nothing. Requests go
through the request path, whose exceptions reach the caller unchanged except where the
batched read marks the inactive-instruments 400, or an operation marks a 404 as
``NotFound``.
"""

from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any, Literal, TypeAlias, cast, get_args

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data._lookups.assembly import read_by_symbols, record_symbol
from greenrobin_stocks._market_data._lookups.checks import check_instrument_id
from greenrobin_stocks._market_data._lookups.instruments import (
    instrument_id_for_symbol,
    read_or_not_found,
)
from greenrobin_stocks._market_data._lookups.models import Pricebook, StockQuote
from greenrobin_stocks._market_data._lookups.urls import QUOTES, market_quote_url, pricebook_url
from greenrobin_stocks._market_data._lookups.vocabulary import (
    InstrumentRef,
    NotFound,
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
    # The model reads only a hyphenated UUID into ``instrument_id``, so it is safe in a URL path.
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


def select_price(
    quote: StockQuote,
    *,
    price_type: PriceType | None = None,
    include_extended_hours: bool = True,
) -> Decimal:
    """Pick a quote's latest price, by ``get_latest_price``'s rule.

    With ``price_type``, that field, whatever ``include_extended_hours`` says. Without
    extended hours, ``last_trade_price``. With them, ``last_non_reg_trade_price`` when it is
    present and either ``last_trade_price`` is absent or both venue times are present and
    ``venue_last_non_reg_trade_time`` is the later; otherwise
    ``last_extended_hours_trade_price`` when present, else ``last_trade_price``. The quote
    gives no time for ``last_extended_hours_trade_price``, so it isn't compared.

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
    asked = _check_price_type(price_type)
    if asked == "ask_price":
        price = quote.ask_price
    elif asked == "bid_price":
        price = quote.bid_price
    elif include_extended_hours and _non_regular_trade_is_later(quote):
        price = quote.last_non_reg_trade_price
    elif include_extended_hours and quote.last_extended_hours_trade_price is not None:
        price = quote.last_extended_hours_trade_price
    else:
        price = quote.last_trade_price
    if price is None:
        raise IncompleteResponseError(asked or "last_trade_price", subject=quote.symbol)
    return price


def instrument_refs_for_symbols(
    state: ClientState, input_symbols: object
) -> Routine[list[InstrumentRef | UnknownSymbol]]:
    """Read several symbols' instrument ids and URLs from one quotes request.

    Args:
        state: The client's state.
        input_symbols: One symbol, or an iterable of symbols, as ``get_quotes`` takes them.

    Returns:
        One entry per distinct symbol, in the order first asked: its ``InstrumentRef``, or
        ``UnknownSymbol`` when Robinhood has no quote for it.

    Raises:
        TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
        ValueError: A symbol is empty after trimming; nothing is sent.
        IncompleteResponseError: A quote has no ``instrument_id`` or ``instrument``, naming
            its symbol.
        UnexpectedResponseError: The answer doesn't match the symbols one to one.
        RequestFailedError: Any other request failure.
    """
    symbols = normalize_symbols(input_symbols)
    return (
        yield from read_by_symbols(state, QUOTES, symbols, key=record_symbol, build=_instrument_ref)
    )


def quotes_for_symbols(
    state: ClientState, input_symbols: object
) -> Routine[list[StockQuote | UnknownSymbol]]:
    """Read several symbols' quotes with one request: ``get_quotes``'s routine.

    Args:
        state: The client's state.
        input_symbols: One symbol, or an iterable of symbols.

    Returns:
        One entry per distinct symbol, in the order first asked: its quote, or
        ``UnknownSymbol``.

    Raises:
        TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
        ValueError: A symbol is empty after trimming; nothing is sent.
        UnexpectedResponseError: The answer doesn't match the symbols one to one.
        RequestFailedError: Any other request failure, a 400 with another body included.
    """
    symbols = normalize_symbols(input_symbols)
    return (
        yield from read_by_symbols(state, QUOTES, symbols, key=record_symbol, build=_build_quote)
    )


def quote_for_symbol(state: ClientState, symbol: str) -> Routine[StockQuote]:
    """Read one symbol's quote, with one quotes request.

    Args:
        state: The client's state.
        symbol: The symbol; trimmed and upper-cased before it is sent.

    Returns:
        The quote.

    Raises:
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        ValueError: ``symbol`` is empty after trimming; nothing is sent.
        UnknownSymbolError: Robinhood has no quote for the symbol.
        UnexpectedResponseError: The answer doesn't match the symbol.
        RequestFailedError: Any other request failure.
    """
    sent = normalize_symbol(symbol)
    [entry] = yield from read_by_symbols(
        state, QUOTES, [sent], key=record_symbol, build=_build_quote
    )
    if isinstance(entry, UnknownSymbol):
        raise UnknownSymbolError(sent)
    return entry


def quotes_for_ids(state: ClientState, ids: Iterable[str]) -> Routine[list[StockQuote | NotFound]]:
    """Read the quotes of several instrument ids, with one request per distinct id.

    Args:
        state: The client's state.
        ids: Instrument ids, in either case; every one is checked before the first request.

    Returns:
        One entry per id given, in order: its quote, or ``NotFound(<lower-cased id>)`` when
        Robinhood answers 404.

    Raises:
        TypeError: An id isn't a ``str``; nothing is sent.
        ValueError: An id isn't in instrument-id form; nothing is sent.
        RequestFailedError: Any other request failure, for the whole call.
    """
    given = [
        check_instrument_id(value, argument=f"ids[{index}]") for index, value in enumerate(ids)
    ]
    found: dict[str, StockQuote | NotFound] = {}
    for instrument_id in dict.fromkeys(given):
        found[instrument_id] = yield from read_or_not_found(
            state, market_quote_url(instrument_id), StockQuote, missing=instrument_id
        )
    return [found[instrument_id] for instrument_id in given]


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
            after trimming; nothing is sent.
        TypeError: ``symbol`` isn't a ``str``; nothing is sent.
        UnknownSymbolError: Robinhood has no quote for the symbol.
        IncompleteResponseError: The quote has no such price, naming the field.
        RequestFailedError: Any other request failure.
    """
    asked = _check_price_type(price_type)
    quote = yield from quote_for_symbol(state, symbol)
    return select_price(quote, price_type=asked, include_extended_hours=include_extended_hours)


def latest_prices(
    state: ClientState,
    input_symbols: object,
    *,
    price_type: PriceType | None,
    include_extended_hours: bool,
) -> Routine[list[Decimal | UnknownSymbol]]:
    """``get_latest_price``: one quotes request; unknowns marked, a missing price raising."""
    asked = _check_price_type(price_type)
    quotes = yield from quotes_for_symbols(state, input_symbols)
    return [
        entry
        if isinstance(entry, UnknownSymbol)
        else select_price(entry, price_type=asked, include_extended_hours=include_extended_hours)
        for entry in quotes
    ]


def stock_quote_by_id(state: ClientState, stock_id: str) -> Routine[StockQuote]:
    """``get_stock_quote_by_id``: one request; any failure, a 404 included, raises."""
    instrument_id = check_instrument_id(stock_id, argument="stock_id")
    answer = yield from request(state, "GET", market_quote_url(instrument_id))
    return build(StockQuote, answer)


def stock_quote_by_symbol(state: ClientState, symbol: str) -> Routine[StockQuote]:
    """``get_stock_quote_by_symbol``: the instrument id, then the quote by id."""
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
