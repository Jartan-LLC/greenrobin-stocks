"""Stock historicals for several symbols: one batched read, keyed by each entry's ``symbol``."""

from collections.abc import Mapping
from typing import Any

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data._company.arguments import (
    Bounds,
    Interval,
    Span,
    check_historicals_arguments,
)
from greenrobin_stocks._market_data._company.models import StockHistoricalSeries
from greenrobin_stocks._market_data._company.urls import HISTORICALS
from greenrobin_stocks._market_data._lookups import (
    UnknownSymbol,
    normalize_symbols,
    quotes_for_symbols,
    read_by_symbols,
    record_symbol,
)
from greenrobin_stocks._models.base import build


def _build_series(entry: Mapping[str, Any]) -> StockHistoricalSeries:
    return build(StockHistoricalSeries, entry)


def stock_historicals(
    state: ClientState,
    input_symbols: object,
    *,
    interval: Interval,
    span: Span,
    bounds: Bounds,
) -> Routine[list[StockHistoricalSeries | UnknownSymbol]]:
    """Read several symbols' price history: ``get_stock_historicals``'s routine.

    One request carries every symbol and the options. Robinhood answers an entry with no
    bars both for a symbol it doesn't know and for a stock with no trade in the span, so
    the symbols of such entries are looked up together with one quotes request.

    Args:
        state: The client's state.
        input_symbols: One symbol, or an iterable of symbols.
        interval: The length of each bar.
        span: The period the bars cover.
        bounds: The trading hours the bars cover.

    Returns:
        One entry per distinct symbol, in the order first asked: its series, or
        ``UnknownSymbol``. ``[]`` with no request for no symbols.

    Raises:
        TypeError: ``input_symbols`` or an item of it isn't a ``str``; nothing is sent.
        ValueError: A symbol is empty after trimming or holds a comma, or an option is
            refused; nothing is sent.
        UnexpectedResponseError: An answer doesn't match the symbols one to one.
        RequestFailedError: Any other request failure, for the whole call.
    """
    symbols = normalize_symbols(input_symbols)
    check_historicals_arguments(interval, span, bounds)
    entries = yield from read_by_symbols(
        state,
        HISTORICALS,
        symbols,
        # No limit on this endpoint's symbols has been measured, so all go in one request.
        batch=None,
        key=record_symbol,
        build=_build_series,
        params={"interval": interval, "span": span, "bounds": bounds},
    )
    bare = [
        symbol
        for symbol, entry in zip(symbols, entries, strict=True)
        if isinstance(entry, StockHistoricalSeries) and not entry.historicals
    ]
    if not bare:
        return entries
    quotes = yield from quotes_for_symbols(state, bare)
    unknown = {marker.symbol for marker in quotes if isinstance(marker, UnknownSymbol)}
    return [
        UnknownSymbol(symbol) if symbol in unknown else entry
        for symbol, entry in zip(symbols, entries, strict=True)
    ]
