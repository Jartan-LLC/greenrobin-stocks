"""Read cases of the accounts area: profiles, positions, holdings, dividends and tax lots.

Every public method of the area only reads, so ``NEVER_CALL`` is empty. The open tax lots
are read for the first active, priced holding of ``build_holdings``, in its account. The
tax-lot reads of one order take the first filled sell from ``find_stock_orders``, a case of
the stock-orders module, whose lots were chosen, and read it in its account; they skip when
there is none. The portfolio history notes how many points hold each point field, and fails
on each of the exceptions below.
"""

from itertools import pairwise
from typing import cast

from greenrobin_stocks import (
    Dividend,
    Holding,
    PortfolioHistoricalAmount,
    PortfolioHistoricalPoint,
    PortfolioHistoricalSeries,
    StockOrder,
)
from greenrobin_stocks._models.base import declared_fields
from tests.integration.cases import first, given
from tests.integration.registry import CaseContext, NeverCall, Noted, ReadCase


class NoPointsError(Exception):
    """The portfolio history holds no points."""


class PointFieldMissingError(Exception):
    """Fewer points hold a point field than there are points; the message names the fields."""


class SpanNotListedError(Exception):
    """The portfolio history's span list doesn't list ``week``."""


class PointOrderError(Exception):
    """The portfolio history's timestamps don't strictly increase."""


class NoChosenLotSell(Exception):  # noqa: N818 -- the skip line names it as the reason
    """No filled sell the source read had its lots chosen, so no order has lots to read.

    Robinhood refuses both order-lot reads for a sell whose lots weren't chosen. The account's
    state, not a failure: the order-lot cases skip on it.
    """


def _held(point: PortfolioHistoricalPoint, name: str) -> bool:
    value = getattr(point, name)
    if isinstance(value, PortfolioHistoricalAmount):
        return value.amount is not None
    return value is not None


def _historical_portfolio(ctx: CaseContext) -> Noted:
    # A moved amount reads None and the drift check can't see it, so the counts fail the case;
    # the history is never sorted, so a reordered or repeated point fails it too.
    series: PortfolioHistoricalSeries = ctx.client.get_historical_portfolio()
    points = series.points or []
    if not points:
        raise NoPointsError
    counts = {
        name: sum(_held(point, name) for point in points)
        for name in declared_fields(PortfolioHistoricalPoint)
    }
    short = [name for name, count in counts.items() if count < len(points)]
    if short:
        raise PointFieldMissingError(", ".join(short))
    spans = (series.spans.available_spans if series.spans else None) or []
    if "week" not in {entry.query_value for entry in spans}:
        raise SpanNotListedError
    # Every point holds a timestamp by now; the filter only narrows the type.
    times = [point.timestamp for point in points if point.timestamp is not None]
    if any(later <= earlier for earlier, later in pairwise(times)):
        raise PointOrderError
    held = ", ".join(f"{name} {count}" for name, count in counts.items())
    return Noted(series, (f"get_historical_portfolio: points {len(points)}; {held}",))


def _tax_lots(ctx: CaseContext) -> object:
    holdings = ctx.source_value
    if not isinstance(holdings, dict):
        raise TypeError("the source holds no Holding dict")
    readable: list[Holding] = []
    for holding in cast("dict[str, object]", holdings).values():
        if not isinstance(holding, Holding):
            raise TypeError("the source holds no Holding dict")
        if holding.instrument_state == "active" and holding.price is not None and holding.symbol:
            readable.append(holding)
    if not readable:
        raise TypeError("the source holds no active, priced holding")
    holding = readable[0]
    return ctx.client.get_tax_lots(given(holding.symbol), account_number=holding.account_number)


def _dividends_by_instrument(ctx: CaseContext) -> object:
    dividend = first(ctx.source_value, Dividend)
    dividends = cast("list[Dividend]", ctx.source_value)
    return ctx.client.get_dividends_by_instrument(given(dividend.instrument), dividends)


def _chosen_lot_sell(ctx: CaseContext) -> tuple[str, str]:
    """The first source sell whose lots were chosen: its id and its account's number."""
    sells = ctx.source_value
    if not isinstance(sells, list):
        raise TypeError("the source holds no StockOrder list")
    for sell in cast("list[object]", sells):
        if not isinstance(sell, StockOrder):
            raise TypeError("the source holds no StockOrder list")
        if sell.tax_lot_selection_type not in {"fifo", None}:
            if sell.account is None:
                raise TypeError("the source's sell names no account")
            return given(sell.id), sell.account.rstrip("/").rsplit("/", 1)[-1]
    raise NoChosenLotSell("no filled sell had its lots chosen")


def _closed_tax_lots(ctx: CaseContext) -> object:
    order_id, account_number = _chosen_lot_sell(ctx)
    return ctx.client.get_closed_tax_lots(order_id, account_number=account_number)


def _selected_tax_lots(ctx: CaseContext) -> object:
    order_id, account_number = _chosen_lot_sell(ctx)
    return ctx.client.get_selected_tax_lots(order_id, account_number=account_number)


CASES = (
    ReadCase("build_all_holdings", lambda ctx: ctx.client.build_all_holdings()),
    ReadCase("build_holdings", lambda ctx: ctx.client.build_holdings()),
    ReadCase("build_user_profile", lambda ctx: ctx.client.build_user_profile()),
    ReadCase("get_all_accounts", lambda ctx: ctx.client.get_all_accounts()),
    ReadCase("get_all_positions", lambda ctx: ctx.client.get_all_positions()),
    ReadCase("get_day_trades", lambda ctx: ctx.client.get_day_trades()),
    ReadCase("get_dividends", lambda ctx: ctx.client.get_dividends()),
    ReadCase("get_historical_portfolio", _historical_portfolio),
    ReadCase("get_margin_calls", lambda ctx: ctx.client.get_margin_calls()),
    ReadCase("get_open_stock_positions", lambda ctx: ctx.client.get_open_stock_positions()),
    ReadCase("get_total_dividends", lambda ctx: ctx.client.get_total_dividends()),
    ReadCase("load_account_profile", lambda ctx: ctx.client.load_account_profile()),
    ReadCase("load_basic_profile", lambda ctx: ctx.client.load_basic_profile()),
    ReadCase("load_investment_profile", lambda ctx: ctx.client.load_investment_profile()),
    ReadCase("load_phoenix_account", lambda ctx: ctx.client.load_phoenix_account()),
    ReadCase("load_portfolio_profile", lambda ctx: ctx.client.load_portfolio_profile()),
    ReadCase("load_security_profile", lambda ctx: ctx.client.load_security_profile()),
    ReadCase("load_user_profile", lambda ctx: ctx.client.load_user_profile()),
    ReadCase("get_tax_lots", _tax_lots, source="build_holdings"),
    ReadCase("get_dividends_by_instrument", _dividends_by_instrument, source="get_dividends"),
    ReadCase(
        "get_closed_tax_lots",
        _closed_tax_lots,
        source="find_stock_orders",
        skip_on=(NoChosenLotSell,),
    ),
    ReadCase(
        "get_selected_tax_lots",
        _selected_tax_lots,
        source="find_stock_orders",
        skip_on=(NoChosenLotSell,),
    ),
)

NEVER_CALL: tuple[NeverCall, ...] = ()
