"""Option market data by id, and by contract over one or several tickers.

The result of these reads is the quote itself, so an option whose market-data entry is
``null`` raises ``OptionNotFoundError`` here, as one with no entry does; the finders return
such an option with no quote instead.
"""

from contextlib import suppress
from typing import TypeVar, cast

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._market_data import (
    UnknownSymbol,
    UnknownSymbolError,
    check_instrument_id,
    normalize_symbols,
)
from greenrobin_stocks._options._lookups import (
    OptionInstrument,
    OptionNotFoundError,
    check_contract,
    find_contract,
)
from greenrobin_stocks._options._quotes.batch import quotes_for_options
from greenrobin_stocks._options._quotes.models import OptionQuote

_Found = TypeVar("_Found")


def marker_if_unknown(symbol: str, lookup: Routine[_Found]) -> Routine[_Found | UnknownSymbol]:
    """Run one ticker's lookup, giving the ticker's marker instead when it is unknown.

    ``lookup`` must not return ``None``, which would read as an unknown ticker.
    """
    found: _Found | None = None
    with suppress(UnknownSymbolError):
        found = yield from lookup
    # Built outside the handler, so no later exception carries the lookup's as context.
    return UnknownSymbol(symbol) if found is None else found


def market_data_by_id(state: ClientState, option_id: object) -> Routine[OptionQuote]:
    """Read one option's market data by its id, with one request.

    Args:
        state: The client's state.
        option_id: The option's id, in either case.

    Returns:
        The option's market data.

    Raises:
        TypeError: ``option_id`` isn't a ``str``; nothing is sent.
        ValueError: ``option_id`` isn't an id; nothing is sent.
        OptionNotFoundError: The answer has no entry for the option, or a ``null`` one.
        UnexpectedResponseError: As ``quotes_for_options`` raises it.
        UnreadableFieldError: The entry can't be read.
        RequestFailedError: The request failed.
    """
    checked = check_instrument_id(option_id, argument="option_id")
    [quote] = yield from quotes_for_options(state, [checked])
    return _required(checked, quote)


def market_data_for_contract(
    state: ClientState,
    input_symbols: object,
    expiration_date: object,
    strike_price: object,
    option_type: object,
) -> Routine[list[OptionQuote | UnknownSymbol]]:
    """Read the market data of one contract on each ticker, in one set of batches.

    Each ticker's option is looked up first, then every option found goes into the same
    market-data requests.

    Args:
        state: The client's state.
        input_symbols: One ticker or several.
        expiration_date: A ``datetime.date`` or a ``str`` written ``YYYY-MM-DD``.
        strike_price: A ``Decimal``, ``str`` or integral strike.
        option_type: ``"call"`` or ``"put"``.

    Returns:
        Each distinct ticker's quote, in the order asked; an ``UnknownSymbol`` in the place
        of a ticker Robinhood doesn't know.

    Raises:
        TypeError: An argument of a type its rule refuses; nothing is sent.
        ValueError: An argument its rule can't read; nothing is sent.
        NoTradableChainError: A ticker has no tradable chain; no market data is read.
        OptionNotFoundError: No option matches on a ticker, or an option's entry is missing
            or ``null``.
        AmbiguousOptionError: Several options match on a ticker; no market data is read.
        UnexpectedResponseError: An answer isn't the shape the call reads.
        IncompleteResponseError: An answer lacks a field the call needs.
        UnreadableFieldError: A record can't be read.
        RequestFailedError: A request failed.
    """
    symbols = normalize_symbols(input_symbols)
    contract = check_contract(expiration_date, strike_price, option_type)
    found: list[OptionInstrument | UnknownSymbol] = []
    for symbol in symbols:
        entry = yield from marker_if_unknown(symbol, find_contract(state, symbol, contract))
        found.append(entry)
    options = [entry for entry in found if isinstance(entry, OptionInstrument)]
    # find_contract returns only an option that has its id.
    option_ids = [cast("str", o.id) for o in options]
    read = yield from quotes_for_options(state, option_ids)
    quotes = iter([_required(i, q) for i, q in zip(option_ids, read, strict=True)])
    return [next(quotes) if isinstance(entry, OptionInstrument) else entry for entry in found]


def _required(option_id: str, quote: OptionQuote | None) -> OptionQuote:
    """``quote``, or ``OptionNotFoundError`` naming ``option_id`` for a ``null`` entry."""
    if quote is None:
        raise OptionNotFoundError(option_id=option_id.lower())
    return quote
