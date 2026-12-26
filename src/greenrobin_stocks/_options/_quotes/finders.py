"""The option finders: each searches every ticker, then reads all market data in batches.

The finders differ only in the filters they search with and, for the profitability finder,
which results they keep; ``find_quoted`` runs them all, so their requests and failures can't
differ.
"""

from collections.abc import Callable

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import UnknownSymbol, normalize_symbols
from greenrobin_stocks._options._lookups import (
    NoTradableChainError,
    OptionFilters,
    OptionInstrument,
    check_filters,
    led_by,
    marker_if_unknown,
    refuse_none,
    search_symbol,
)
from greenrobin_stocks._options._quotes.batch import quotes_by_ticker
from greenrobin_stocks._options._quotes.models import NoTradableChain, QuotedOption
from greenrobin_stocks._request import IncompleteResponseError


def find_quoted(
    state: ClientState,
    symbols: list[str],
    filters: OptionFilters,
    *,
    keep: Callable[[QuotedOption], bool] | None = None,
) -> Routine[list[QuotedOption | UnknownSymbol | NoTradableChain]]:
    """Search each symbol's tradable options, then read their market data in batches.

    Args:
        state: The client's state.
        symbols: The symbols, already normalized.
        filters: The search's filters, already checked; only the options ``was_asked``
            accepts are kept and sent for market data.
        keep: Keep only the results it accepts; every result when ``None``.

    Returns:
        Each symbol's results in search order, symbol by symbol; an ``UnknownSymbol`` in
        the place of a symbol Robinhood doesn't know, and a ``NoTradableChain`` in the
        place of one with no tradable chain, for which no chain, option or market-data
        request is sent. A result's ``quote`` is ``None`` when its market-data entry is
        ``null``.

    Raises:
        UnexpectedResponseError: An answer isn't the shape the call reads, such as a
            market-data answer without a ``results`` list.
        IncompleteResponseError: An option the search keeps has no ``id``; also as
            ``search_symbol``.
        OptionNotFoundError: A market-data answer has no entry for an option asked.
        UnreadableFieldError: A record can't be read.
        RequestFailedError: A request failed.
    """
    searched: list[list[tuple[OptionInstrument, str]] | UnknownSymbol | NoTradableChain] = []
    for symbol in symbols:
        found = yield from _search(state, symbol, filters)
        searched.append(found)
    grouped = yield from quotes_by_ticker(state, searched)
    results: list[QuotedOption | UnknownSymbol | NoTradableChain] = []
    for group in grouped:
        if isinstance(group, UnknownSymbol | NoTradableChain):
            results.append(group)
            continue
        quoted = [QuotedOption(option, quote) for option, quote in group]
        results += [result for result in quoted if keep is None or keep(result)]
    return results


def _search(
    state: ClientState, symbol: str, filters: OptionFilters
) -> Routine[list[tuple[OptionInstrument, str]] | UnknownSymbol | NoTradableChain]:
    """One symbol's options, each with its id, to read market data for, or its marker."""
    try:
        options = yield from marker_if_unknown(symbol, search_symbol(state, symbol, filters))
    except NoTradableChainError:
        return NoTradableChain(symbol)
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
) -> Routine[list[QuotedOption | UnknownSymbol | NoTradableChain]]:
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
        TypeError: An argument has the wrong type; nothing is sent.
        ValueError: An argument's value is invalid; nothing is sent.
    """
    with led_by("find_options_by_expiration"):
        symbols = normalize_symbols(input_symbols)
        filters = check_filters(
            expiration_date=refuse_none(expiration_date, "expiration_date"),
            option_type=option_type,
        )
    return (yield from find_quoted(state, symbols, filters))


def options_by_strike(
    state: ClientState, input_symbols: object, strike_price: object, option_type: object
) -> Routine[list[QuotedOption | UnknownSymbol | NoTradableChain]]:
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
        TypeError: An argument has the wrong type; nothing is sent.
        ValueError: An argument's value is invalid; nothing is sent.
    """
    with led_by("find_options_by_strike"):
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
) -> Routine[list[QuotedOption | UnknownSymbol | NoTradableChain]]:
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
        TypeError: An argument has the wrong type; nothing is sent.
        ValueError: An argument's value is invalid; nothing is sent.
    """
    with led_by("find_options_by_expiration_and_strike"):
        symbols = normalize_symbols(input_symbols)
        filters = check_filters(
            expiration_date=refuse_none(expiration_date, "expiration_date"),
            strike_price=refuse_none(strike_price, "strike_price"),
            option_type=option_type,
        )
    return (yield from find_quoted(state, symbols, filters))
