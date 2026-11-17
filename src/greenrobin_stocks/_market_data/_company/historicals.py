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
    instrument_refs_for_symbols,
    normalize_symbols,
    read_by_symbols,
)
from greenrobin_stocks._models.base import build


def _entry_symbol(entry: Mapping[str, Any]) -> str | None:
    value = entry.get("symbol")
    return value if isinstance(value, str) else None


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
        ValueError: A symbol is empty after trimming, or an option is refused; nothing is
            sent.
        IncompleteResponseError: An answer doesn't match the symbols one to one.
        RequestFailedError: Any other request failure, for the whole call.
    """
    symbols = normalize_symbols(input_symbols)
    check_historicals_arguments(interval, span, bounds)
    entries = yield from read_by_symbols(
        state,
        HISTORICALS,
        symbols,
        key=_entry_symbol,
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
    refs = yield from instrument_refs_for_symbols(state, bare)
    unknown = {ref.symbol for ref in refs if isinstance(ref, UnknownSymbol)}
    return [
        UnknownSymbol(symbol) if symbol in unknown else entry
        for symbol, entry in zip(symbols, entries, strict=True)
    ]
