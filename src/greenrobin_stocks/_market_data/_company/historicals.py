"""Stock historicals for several symbols: a batched read, keyed by each entry's ``symbol``."""

from collections.abc import Mapping
from typing import Any

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data._company.arguments import (
    HISTORICALS_RULE,
    Bounds,
    Interval,
    Span,
    check_historicals_arguments,
)
from greenrobin_stocks._market_data._company.models import StockHistoricalSeries
from greenrobin_stocks._market_data._company.urls import HISTORICALS
from greenrobin_stocks._market_data._lookups import quotes_for_symbols
from greenrobin_stocks._market_data._shared import (
    Matching,
    SymbolsEndpoint,
    UnknownSymbol,
    normalize_symbols,
    read_by_symbols,
    record_symbol,
)
from greenrobin_stocks._models.base import build

# The most symbols one historicals request carries. Robinhood caps the count, not the URL's
# length or the answer's size: measured 2026-11-22 with interval=day, span=week (75
# accepted, 81 refused with a 400, a URL of only 0.6 KB) and with interval=5minute,
# span=day, bounds=extended (75 accepted, 76 refused with a 400, though each answer is far
# larger). Other spans, such as 5year, are untested.
HISTORICALS_BATCH = 75


def _build_series(_symbol: str, entry: Mapping[str, Any]) -> StockHistoricalSeries:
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

    Requests of ``HISTORICALS_BATCH`` symbols, each with the options, go out one after
    another. Robinhood answers an entry with no bars both for a symbol it doesn't know and
    for a stock with no trade in the span, so after the last batch the symbols of such
    entries, from every batch, are looked up together with quotes requests of
    ``QUOTES_BATCH``.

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
        TypeError: ``input_symbols`` or an item of it, or an option, isn't a ``str``; nothing
            is sent.
        ValueError: A symbol is empty after trimming or holds a comma, or an option is
            refused; nothing is sent.
        UnexpectedResponseError: An answer doesn't match its request's symbols one to one.
        RequestFailedError: Any other request failure, for the whole call; no request
            follows a failed one.
    """
    symbols = normalize_symbols(input_symbols)
    check_historicals_arguments(interval, span, bounds, HISTORICALS_RULE)
    entries = yield from read_by_symbols(
        state,
        SymbolsEndpoint(
            HISTORICALS,
            HISTORICALS_BATCH,
            params={"interval": interval, "span": span, "bounds": bounds},
        ),
        symbols,
        Matching(field="symbol", read=record_symbol, build=_build_series, missing=UnknownSymbol),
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
