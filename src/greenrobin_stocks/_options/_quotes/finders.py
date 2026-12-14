"""The option finders: each searches every ticker, then reads all market data in batches.

The finders differ only in the filters they search with and, for the profitability
finder, which results they keep; one assembly runs them all, so their request counts and
failure rules are the same.
"""

from collections.abc import Callable

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import UnknownSymbol, normalize_symbols
from greenrobin_stocks._options._lookups import (
    OptionFilters,
    OptionInstrument,
    check_filters,
    search_symbol,
)
from greenrobin_stocks._options._quotes.batch import quotes_for_options
from greenrobin_stocks._options._quotes.market_data import marker_if_unknown
from greenrobin_stocks._options._quotes.models import QuotedOption
from greenrobin_stocks._request import IncompleteResponseError


def refuse_none(value: object, argument: str) -> object:
    """Return ``value``, refusing ``None`` for an argument a finder requires.

    Raises:
        TypeError: ``value`` is ``None``; the message names ``argument``.
    """
    if value is None:
        msg = f"{argument} is required, not None"
        raise TypeError(msg)
    return value


def find_quoted(
    state: ClientState,
    symbols: list[str],
    filters: OptionFilters,
    *,
    keep: Callable[[QuotedOption], bool] | None = None,
) -> Routine[list[QuotedOption | UnknownSymbol]]:
    """Search each symbol's tradable options, then read their market data in batches.

    Args:
        state: The client's state.
        symbols: The symbols, already normalized.
        filters: The search's filters, already checked; one left ``None`` is not sent.
            Only options whose expiration date, strike and type equal those given are
            kept; the others are not sent for market data.
        keep: Keep only the results it accepts; every result when ``None``.

    Returns:
        Each symbol's results in search order, symbol by symbol; an ``UnknownSymbol`` in
        the place of a symbol Robinhood doesn't know. A result's ``quote`` is ``None``
        when its market-data entry is ``null``, as ``quotes_for_options`` matches it.

    Raises:
        NoTradableChainError: A symbol has no tradable chain; no market data is read.
        UnexpectedResponseError: An answer isn't the shape the call reads, such as a
            market-data answer without a ``results`` list.
        IncompleteResponseError: An option that fits the filters has no ``id``; also as
            ``search_symbol`` raises it.
        OptionNotFoundError: A market-data answer has no entry for an option asked.
        UnreadableFieldError: A record can't be read.
        RequestFailedError: A request failed.
    """
    searched: list[list[tuple[OptionInstrument, str]] | UnknownSymbol] = []
    for symbol in symbols:
        found = yield from _search(state, symbol, filters)
        searched.append(found)
    option_ids = [
        option_id for entry in searched if isinstance(entry, list) for _, option_id in entry
    ]
    # One iterator, not zip: the quotes are regrouped per ticker, with the unknown ticker's
    # marker between groups.
    quotes = iter((yield from quotes_for_options(state, option_ids)))
    results: list[QuotedOption | UnknownSymbol] = []
    for entry in searched:
        if isinstance(entry, UnknownSymbol):
            results.append(entry)
            continue
        quoted = [QuotedOption(option, next(quotes)) for option, _ in entry]
        results += [result for result in quoted if keep is None or keep(result)]
    return results


def _search(
    state: ClientState, symbol: str, filters: OptionFilters
) -> Routine[list[tuple[OptionInstrument, str]] | UnknownSymbol]:
    """One symbol's options, each with its id, to read market data for, or its marker."""
    options = yield from marker_if_unknown(symbol, search_symbol(state, symbol, filters))
    if isinstance(options, UnknownSymbol):
        return options
    with_ids: list[tuple[OptionInstrument, str]] = []
    for option in options:
        if option.id is None:
            raise IncompleteResponseError("id", subject=symbol)
        with_ids.append((option, option.id))
    return with_ids


def options_by_expiration(
    state: ClientState, input_symbols: object, expiration_date: object, option_type: object
) -> Routine[list[QuotedOption | UnknownSymbol]]:
    """Find each ticker's options of one expiration date, with their market data.

    Raises what ``find_quoted`` raises, and the input errors below.

    Args:
        state: The client's state.
        input_symbols: One ticker or several.
        expiration_date: A ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``.
        option_type: ``"call"`` or ``"put"``, or ``None`` for both.

    Returns:
        As ``find_quoted`` returns them, keeping only the date and type asked.

    Raises:
        TypeError: An argument of a type its rule refuses; nothing is sent.
        ValueError: An argument its rule can't read; nothing is sent.
    """
    symbols = normalize_symbols(input_symbols)
    filters = check_filters(
        expiration_date=refuse_none(expiration_date, "expiration_date"), option_type=option_type
    )
    return (yield from find_quoted(state, symbols, filters))


def options_by_strike(
    state: ClientState, input_symbols: object, strike_price: object, option_type: object
) -> Routine[list[QuotedOption | UnknownSymbol]]:
    """Find each ticker's options of one strike, with their market data.

    Raises what ``find_quoted`` raises, and the input errors below.

    Args:
        state: The client's state.
        input_symbols: One ticker or several.
        strike_price: A ``Decimal``, ``str`` or integral strike.
        option_type: ``"call"`` or ``"put"``, or ``None`` for both.

    Returns:
        As ``find_quoted`` returns them, keeping only the strike and type asked, every
        expiration date kept.

    Raises:
        TypeError: An argument of a type its rule refuses; nothing is sent.
        ValueError: An argument its rule can't read; nothing is sent.
    """
    symbols = normalize_symbols(input_symbols)
    filters = check_filters(
        strike_price=refuse_none(strike_price, "strike_price"), option_type=option_type
    )
    return (yield from find_quoted(state, symbols, filters))


def options_by_expiration_and_strike(
    state: ClientState,
    input_symbols: object,
    expiration_date: object,
    strike_price: object,
    option_type: object,
) -> Routine[list[QuotedOption | UnknownSymbol]]:
    """Find each ticker's options of one expiration date and strike, with their market data.

    Raises what ``find_quoted`` raises, and the input errors below.

    Args:
        state: The client's state.
        input_symbols: One ticker or several.
        expiration_date: A ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``.
        strike_price: A ``Decimal``, ``str`` or integral strike.
        option_type: ``"call"`` or ``"put"``, or ``None`` for both.

    Returns:
        As ``find_quoted`` returns them, keeping only the date, strike and type asked.

    Raises:
        TypeError: An argument of a type its rule refuses; nothing is sent.
        ValueError: An argument its rule can't read; nothing is sent.
    """
    symbols = normalize_symbols(input_symbols)
    filters = check_filters(
        expiration_date=refuse_none(expiration_date, "expiration_date"),
        strike_price=refuse_none(strike_price, "strike_price"),
        option_type=option_type,
    )
    return (yield from find_quoted(state, symbols, filters))
