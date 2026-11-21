"""Live read cases of the market-data area: markets, instruments, quotes and company data.

Public market inputs are the constants below, and a date is today's, read when the case
runs. The reads by instrument URL or id take theirs from the first instrument that
``get_instruments_by_symbols`` returns for ``STOCK``. The area has no method the suite
never calls.
"""

import datetime
from typing import TypeVar, cast

from greenrobin_stocks import StockInstrument
from tests.integration.registry import CaseContext, NeverCall, ReadCase

STOCK = "AAPL"
MARKET = "XNYS"
QUERY = "Apple"
DIRECTION = "up"

_INSTRUMENTS = "get_instruments_by_symbols"

_T = TypeVar("_T")


def _today() -> str:
    # The local date, as date.today() gives it, from a timezone-aware clock reading.
    return datetime.datetime.now(datetime.UTC).astimezone().date().isoformat()


def _given(value: _T | None) -> _T:
    # A None field still reaches the method, whose own argument check fails the case.
    return cast("_T", value)


def _instrument(ctx: CaseContext) -> StockInstrument:
    """Return the first item of the source's list; raise ``TypeError`` for another shape."""
    value = ctx.source_value
    if not isinstance(value, list):
        raise TypeError("the source's value is not a list")
    first = cast("list[object]", value)[0]
    if not isinstance(first, StockInstrument):
        raise TypeError("the source's first item is not a StockInstrument")
    return first


CASES: tuple[ReadCase, ...] = (
    ReadCase("get_markets", lambda ctx: ctx.client.get_markets()),
    ReadCase("get_market_hours", lambda ctx: ctx.client.get_market_hours(MARKET, _today())),
    ReadCase("get_market_today_hours", lambda ctx: ctx.client.get_market_today_hours(MARKET)),
    ReadCase(
        "get_market_next_open_hours", lambda ctx: ctx.client.get_market_next_open_hours(MARKET)
    ),
    ReadCase(
        "get_market_next_open_hours_after_date",
        lambda ctx: ctx.client.get_market_next_open_hours_after_date(MARKET, _today()),
    ),
    ReadCase("get_top_movers_sp500", lambda ctx: ctx.client.get_top_movers_sp500(DIRECTION)),
    ReadCase("find_instrument_data", lambda ctx: ctx.client.find_instrument_data(QUERY)),
    ReadCase(_INSTRUMENTS, lambda ctx: ctx.client.get_instruments_by_symbols(STOCK)),
    ReadCase(
        "get_instrument_by_url",
        lambda ctx: ctx.client.get_instrument_by_url(_given(_instrument(ctx).url)),
        source=_INSTRUMENTS,
    ),
    ReadCase(
        "get_name_by_url",
        lambda ctx: ctx.client.get_name_by_url(_given(_instrument(ctx).url)),
        source=_INSTRUMENTS,
    ),
    ReadCase(
        "get_symbol_by_url",
        lambda ctx: ctx.client.get_symbol_by_url(_given(_instrument(ctx).url)),
        source=_INSTRUMENTS,
    ),
    ReadCase(
        "get_stock_quote_by_id",
        lambda ctx: ctx.client.get_stock_quote_by_id(_given(_instrument(ctx).id)),
        source=_INSTRUMENTS,
    ),
    ReadCase(
        "get_pricebook_by_id",
        lambda ctx: ctx.client.get_pricebook_by_id(_given(_instrument(ctx).id)),
        source=_INSTRUMENTS,
    ),
    ReadCase("get_quotes", lambda ctx: ctx.client.get_quotes(STOCK)),
    ReadCase("get_latest_price", lambda ctx: ctx.client.get_latest_price(STOCK)),
    ReadCase("get_fundamentals", lambda ctx: ctx.client.get_fundamentals(STOCK)),
    ReadCase("get_stock_historicals", lambda ctx: ctx.client.get_stock_historicals(STOCK)),
    ReadCase("get_stock_quote_by_symbol", lambda ctx: ctx.client.get_stock_quote_by_symbol(STOCK)),
    ReadCase("get_pricebook_by_symbol", lambda ctx: ctx.client.get_pricebook_by_symbol(STOCK)),
    ReadCase("get_name_by_symbol", lambda ctx: ctx.client.get_name_by_symbol(STOCK)),
    ReadCase("get_earnings", lambda ctx: ctx.client.get_earnings(STOCK)),
    ReadCase("get_events", lambda ctx: ctx.client.get_events(STOCK)),
    ReadCase("get_news", lambda ctx: ctx.client.get_news(STOCK)),
    ReadCase("get_ratings", lambda ctx: ctx.client.get_ratings(STOCK)),
    ReadCase("get_splits", lambda ctx: ctx.client.get_splits(STOCK)),
)

NEVER_CALL: tuple[NeverCall, ...] = ()
