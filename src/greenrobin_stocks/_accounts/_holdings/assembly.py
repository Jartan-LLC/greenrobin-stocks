"""Joining positions, instruments and market data into holdings, with no request.

Each position is held with its own account's records and its instrument's entry, so every
value of a holding comes from that one account. A ``NotFound`` entry, or an instrument
whose ``state`` is ``"inactive"``, is an inactive instrument: its symbol is asked for no
quote and no fundamentals, and its holding has no market values. A symbol blank once
trimmed, or holding a comma, is read as none, so its holding is keyed by its instrument id
and has no market values either. Quotes and fundamentals are asked by symbol, and a
delisted stock's ticker can be reused, so a holding takes a quote or fundamentals record
only when it names the holding's own instrument.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum, auto

from greenrobin_stocks._accounts._holdings import figures
from greenrobin_stocks._accounts._holdings.models import Holding
from greenrobin_stocks._accounts._records import (
    Dividend,
    StockPosition,
    summarize_dividends,
    written,
)
from greenrobin_stocks._accounts._selection import Account, Portfolio
from greenrobin_stocks._market_data import (
    Fundamentals,
    IncompleteResponseError,
    InstrumentRef,
    NotFound,
    StockInstrument,
    StockQuote,
    UnknownSymbol,
    normalize_symbol,
    select_price,
)
from greenrobin_stocks._models.base import UnreadableFieldError, build

INACTIVE = "inactive"


@dataclass(frozen=True)
class AccountRecords:
    """One account's records a holding is measured against: its number, account, portfolio."""

    number: str
    account: Account
    portfolio: Portfolio


@dataclass(frozen=True)
class OpenPosition:
    """One open position, before its account's portfolio and its instrument are read.

    ``instrument_id`` is the position's, lower-cased: the form the instruments read sends.
    """

    position: StockPosition
    instrument_id: str


@dataclass(frozen=True)
class AccountPosition(OpenPosition):
    """One open position, with its account's records."""

    records: AccountRecords


@dataclass(frozen=True)
class HeldPosition(AccountPosition):
    """One open position, with its account's records and its instrument's entry."""

    entry: StockInstrument | NotFound


def is_inactive(entry: StockInstrument | NotFound) -> bool:
    """Whether an instruments-read entry is an inactive instrument."""
    return isinstance(entry, NotFound) or entry.state == INACTIVE


def _record(held: HeldPosition) -> StockInstrument | None:
    return held.entry if isinstance(held.entry, StockInstrument) else None


def _given(symbol: str | None) -> str | None:
    """``symbol``, or ``None`` when it is blank once trimmed or holds a comma.

    A blank symbol names no stock. The quotes and fundamentals reads send their symbols
    comma-joined, so one holding a comma would be asked as several.
    """
    return None if symbol is None or not symbol.strip() or "," in symbol else symbol


def symbol_of(held: HeldPosition) -> str | None:
    """The position's symbol, else its instrument record's, as received; an unusable one is none.

    An unusable symbol is blank once trimmed or holds a comma.
    """
    symbol = _given(held.position.symbol)
    if symbol is not None:
        return symbol
    record = _record(held)
    return None if record is None else _given(record.symbol)


def key_of(held: HeldPosition) -> str:
    """The holding's key in ``build_holdings``' result: its symbol, else its instrument id."""
    symbol = symbol_of(held)
    return held.instrument_id if symbol is None else symbol


def keyed(assembled: Iterable[tuple[HeldPosition, Holding]]) -> dict[str, Holding]:
    """Key each holding as ``build_holdings`` returns it, in order; a repeated key takes the id.

    Raises:
        UnreadableFieldError: Two positions in one instrument would be keyed alike.
    """
    holdings: dict[str, Holding] = {}
    for held, one in assembled:
        key = key_of(held)
        if key in holdings:
            key = held.instrument_id
        if key in holdings:
            msg = "StockPosition.instrument_id: expected a key no other holding has"
            raise UnreadableFieldError(msg)
        holdings[key] = one
    return holdings


def _asked_symbol(held: HeldPosition) -> str | None:
    """The normalized symbol the holding is asked for its quote with, or ``None``."""
    symbol = symbol_of(held)
    if symbol is None or is_inactive(held.entry):
        return None
    return normalize_symbol(symbol)


def asked_symbols(held_positions: Iterable[HeldPosition]) -> list[str]:
    """The distinct normalized symbols of the non-inactive holdings, first seen first.

    The quotes are asked for these symbols, in this order.
    """
    symbols: dict[str, None] = {}
    for held in held_positions:
        symbol = _asked_symbol(held)
        if symbol is not None:
            symbols.setdefault(symbol)
    return list(symbols)


class _QuoteMatch(Enum):
    """Whose instrument a holding's quote names, which decides the values the holding takes."""

    OWN = auto()
    """The holding's own instrument: the holding takes its price and its ``pe_ratio``."""

    NONE = auto()
    """No instrument: no quote, an unknown symbol, or a quote without an id.

    The quote cannot be tied to the holding's instrument, so it gives no price. Fundamentals
    are matched by instrument id, so the holding keeps its ``pe_ratio``.
    """

    OTHER = auto()
    """Another instrument, as when another stock takes a delisted stock's ticker: the holding
    takes neither."""


def _quote_match(quote: StockQuote | UnknownSymbol | None, held: HeldPosition) -> _QuoteMatch:
    if not isinstance(quote, StockQuote) or quote.instrument_id is None:
        return _QuoteMatch.NONE
    if quote.instrument_id.lower() == held.instrument_id:
        return _QuoteMatch.OWN
    return _QuoteMatch.OTHER


def fundamentals_refs(
    held_positions: Iterable[HeldPosition], quotes: Mapping[str, StockQuote | UnknownSymbol]
) -> list[InstrumentRef]:
    """One instrument ref per quoted symbol whose fundamentals a holding of it can take.

    The ref is the first holding's whose instrument the symbol's quote names, or, when the
    quote names none (unknown, or without an id), the symbol's first holding's. A symbol
    whose quote names an instrument none of its holdings has is left out: the fundamentals
    answered for it would be that other instrument's, and would match no ref.

    An instrument held under two symbols keeps only its first ref, so holdings ask for each
    instrument's fundamentals once. A second ref would add nothing: holdings take their
    fundamentals by instrument id, and the fundamentals read gives a shared instrument's
    record to each of its symbols.
    """
    chosen: dict[str, HeldPosition] = {}
    instruments: set[str] = set()
    for held in held_positions:
        symbol = _asked_symbol(held)
        if symbol is None or symbol in chosen or held.instrument_id in instruments:
            continue
        if _quote_match(quotes.get(symbol), held) is not _QuoteMatch.OTHER:
            chosen[symbol] = held
            instruments.add(held.instrument_id)
    return [_ref(symbol, held) for symbol, held in chosen.items()]


def _instrument_url(held: HeldPosition) -> str | None:
    """The position's instrument URL, else its instrument record's."""
    record = _record(held)
    return held.position.instrument or (None if record is None else record.url)


def _ref(symbol: str, held: HeldPosition) -> InstrumentRef:
    # Fundamentals are matched by id, never by URL, so an absent URL changes no match.
    return InstrumentRef(symbol=symbol, id=held.instrument_id, url=_instrument_url(held) or "")


def _price(quote: StockQuote | UnknownSymbol | None) -> Decimal | None:
    if not isinstance(quote, StockQuote):
        return None
    try:
        return select_price(quote)
    except IncompleteResponseError:
        # The quote has no trade price, the one failure of select_price, which sends nothing:
        # the holding is kept without its market values.
        return None


def _quote_values(
    held: HeldPosition,
    quotes: Mapping[str, StockQuote | UnknownSymbol],
    fundamentals: Mapping[str, Fundamentals | UnknownSymbol],
) -> tuple[Decimal | None, Decimal | None]:
    """The holding's price and ``pe_ratio``, each ``None`` when the holding lacks it."""
    asked = _asked_symbol(held)
    if asked is None:
        return None, None
    quote = quotes.get(asked)
    match = _quote_match(quote, held)
    if match is _QuoteMatch.OTHER:
        return None, None
    answer = fundamentals.get(held.instrument_id)
    pe_ratio = answer.pe_ratio if isinstance(answer, Fundamentals) else None
    return (_price(quote) if match is _QuoteMatch.OWN else None), pe_ratio


def build_holding(
    held: HeldPosition,
    *,
    quotes: Mapping[str, StockQuote | UnknownSymbol],
    fundamentals: Mapping[str, Fundamentals | UnknownSymbol],
    dividends: Mapping[str, Sequence[Dividend]] | None,
) -> Holding:
    """Compose one holding's values into a mapping and build the ``Holding`` from it.

    Args:
        held: The position, its account's records and its instrument's entry.
        quotes: The quotes answer's entries, by the normalized symbol sent.
        fundamentals: The fundamentals answer's entries, by the instrument id of the ref
            each was asked with.
        dividends: Each account's dividends, by its number; ``None`` without
            ``with_dividends``.

    Returns:
        The holding, whose ``.raw`` is the composed mapping.
    """
    price, pe_ratio = _quote_values(held, quotes, fundamentals)
    account_dividends = None if dividends is None else dividends[held.records.number]
    position, account, portfolio = held.position, held.records.account, held.records.portfolio
    record = _record(held)
    quantity = position.quantity
    total = figures.total_equity(portfolio.equity, portfolio.extended_hours_equity)
    cash = figures.account_cash(account.cash, account.uncleared_deposits)
    text: dict[str, str | None] = {
        "symbol": symbol_of(held),
        "account_number": held.records.number,
        "instrument_state": INACTIVE if record is None else record.state,
        "name": None if record is None else record.simple_name or record.name,
        "type": None if record is None else record.type,
        "id": held.instrument_id,
    }
    numbers: dict[str, Decimal | None] = {
        "quantity": quantity,
        "average_buy_price": position.average_buy_price,
        "price": price,
        "equity": figures.equity(quantity, price),
        "equity_change": figures.equity_change(quantity, price, position.average_buy_price),
        "percent_change": figures.percent_change(price, position.average_buy_price),
        "intraday_percent_change": figures.percent_change(
            price, position.intraday_average_buy_price
        ),
        "percentage": figures.percentage(quantity, price, total, cash),
        "pe_ratio": pe_ratio,
        **_dividend_figures(held, account_dividends),
    }
    mapping: dict[str, str] = {name: value for name, value in text.items() if value is not None}
    mapping |= {name: written(value) for name, value in numbers.items() if value is not None}
    return build(Holding, mapping)


def _dividend_figures(
    held: HeldPosition, dividends: Sequence[Dividend] | None
) -> dict[str, Decimal | None]:
    instrument = _instrument_url(held)
    if dividends is None or instrument is None:
        return {}
    summary = summarize_dividends(instrument, dividends)
    if summary is None:
        return {}
    return {
        "dividend_rate": summary.dividend_rate,
        "total_dividend": summary.total_dividend,
        "amount_paid_to_date": summary.amount_paid_to_date,
    }
