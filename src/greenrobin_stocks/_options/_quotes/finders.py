"""The option finders: each searches every ticker, then reads all market data in batches.

The finders differ only in the filters they search with and, for the profitability
finder, which results they keep; one assembly runs them all, so their request counts and
failure rules are the same.
"""

from collections.abc import Callable
from contextlib import suppress
from typing import cast

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import (
    IncompleteResponseError,
    UnknownSymbol,
    UnknownSymbolError,
    normalize_symbols,
)
from greenrobin_stocks._options._lookups import (
    OptionFilters,
    OptionInstrument,
    check_filters,
    search_symbol,
)
from greenrobin_stocks._options._quotes.batch import quotes_for_options
from greenrobin_stocks._options._quotes.models import QuotedOption


def required(value: object, argument: str) -> object:
    """Refuse ``None`` for an argument a finder requires, as the lookups' input rules do.

    Args:
        value: The caller's value.
        argument: The argument's name, for the message.

    Returns:
        ``value``, for the filter check.

    Raises:
        TypeError: ``value`` is ``None``.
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
        the place of a symbol Robinhood doesn't know.

    Raises:
        NoTradableChainError: A symbol has no tradable chain; no market data is read.
        UnexpectedResponseError: An answer isn't the shape the call reads, such as a
            market-data answer without a ``results`` list.
        IncompleteResponseError: A kept option has no ``id``.
        OptionNotFoundError: A market-data answer has no entry for an option asked.
        UnreadableFieldError: A record can't be read.
        RequestFailedError: A request failed.
    """
    searched: list[list[OptionInstrument] | UnknownSymbol] = []
    for symbol in symbols:
        found = yield from _search(state, symbol, filters)
        searched.append(found)
    options = [option for entry in searched if isinstance(entry, list) for option in entry]
    # _search returns only options that have their id.
    quotes = iter((yield from quotes_for_options(state, [cast("str", o.id) for o in options])))
    results: list[QuotedOption | UnknownSymbol] = []
    for entry in searched:
        if isinstance(entry, UnknownSymbol):
            results.append(entry)
            continue
        quoted = [QuotedOption(option, next(quotes)) for option in entry]
        results += [result for result in quoted if keep is None or keep(result)]
    return results


def _search(
    state: ClientState, symbol: str, filters: OptionFilters
) -> Routine[list[OptionInstrument] | UnknownSymbol]:
    """One symbol's options to read market data for, or its marker when it is unknown."""
    options: list[OptionInstrument] | None = None
    with suppress(UnknownSymbolError):
        options = yield from search_symbol(state, symbol, filters)
    # Built outside the handler, so no later exception carries the lookup's as context.
    if options is None:
        return UnknownSymbol(symbol)
    options = [option for option in options if _fits(option, filters)]
    if any(option.id is None for option in options):
        raise IncompleteResponseError("id", subject=symbol)
    return options


def _fits(option: OptionInstrument, filters: OptionFilters) -> bool:
    """Say whether ``option`` has each field a filter asks, a missing field failing.

    The search sends the filters, but Robinhood's answer isn't trusted to apply them: a
    result it should have left out would otherwise come back to a caller acting on it.
    """
    return (
        (filters.expiration_date is None or option.expiration_date == filters.expiration_date)
        and (filters.strike_price is None or option.strike_price == filters.strike_price)
        and (filters.option_type is None or option.type == filters.option_type)
    )


def options_by_expiration(
    state: ClientState, input_symbols: object, expiration_date: object, option_type: object
) -> Routine[list[QuotedOption | UnknownSymbol]]:
    """Find each ticker's options of one expiration date, with their market data.

    Args:
        state: The client's state.
        input_symbols: One ticker or several.
        expiration_date: A ``YYYY-MM-DD`` date.
        option_type: ``"call"`` or ``"put"``, or ``None`` for both.

    Returns:
        As ``find_quoted`` returns them, keeping only the date and type asked.

    Raises:
        TypeError: An argument of a type its rule refuses; nothing is sent.
        ValueError: An argument its rule can't read; nothing is sent.
        NoTradableChainError: As ``find_quoted`` raises it.
        UnexpectedResponseError: As ``find_quoted`` raises it.
        IncompleteResponseError: As ``find_quoted`` raises it.
        OptionNotFoundError: As ``find_quoted`` raises it.
        UnreadableFieldError: As ``find_quoted`` raises it.
        RequestFailedError: As ``find_quoted`` raises it.
    """
    symbols = normalize_symbols(input_symbols)
    filters = check_filters(
        expiration_date=required(expiration_date, "expiration_date"), option_type=option_type
    )
    return (yield from find_quoted(state, symbols, filters))


def options_by_strike(
    state: ClientState, input_symbols: object, strike_price: object, option_type: object
) -> Routine[list[QuotedOption | UnknownSymbol]]:
    """Find each ticker's options of one strike, with their market data.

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
        NoTradableChainError: As ``find_quoted`` raises it.
        UnexpectedResponseError: As ``find_quoted`` raises it.
        IncompleteResponseError: As ``find_quoted`` raises it.
        OptionNotFoundError: As ``find_quoted`` raises it.
        UnreadableFieldError: As ``find_quoted`` raises it.
        RequestFailedError: As ``find_quoted`` raises it.
    """
    symbols = normalize_symbols(input_symbols)
    filters = check_filters(
        strike_price=required(strike_price, "strike_price"), option_type=option_type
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

    Args:
        state: The client's state.
        input_symbols: One ticker or several.
        expiration_date: A ``YYYY-MM-DD`` date.
        strike_price: A ``Decimal``, ``str`` or integral strike.
        option_type: ``"call"`` or ``"put"``, or ``None`` for both.

    Returns:
        As ``find_quoted`` returns them, keeping only the date, strike and type asked.

    Raises:
        TypeError: An argument of a type its rule refuses; nothing is sent.
        ValueError: An argument its rule can't read; nothing is sent.
        NoTradableChainError: As ``find_quoted`` raises it.
        UnexpectedResponseError: As ``find_quoted`` raises it.
        IncompleteResponseError: As ``find_quoted`` raises it.
        OptionNotFoundError: As ``find_quoted`` raises it.
        UnreadableFieldError: As ``find_quoted`` raises it.
        RequestFailedError: As ``find_quoted`` raises it.
    """
    symbols = normalize_symbols(input_symbols)
    filters = check_filters(
        expiration_date=required(expiration_date, "expiration_date"),
        strike_price=required(strike_price, "strike_price"),
        option_type=option_type,
    )
    return (yield from find_quoted(state, symbols, filters))
