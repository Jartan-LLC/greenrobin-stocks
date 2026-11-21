"""Read cases of the accounts area: profiles, positions, holdings, dividends and tax lots.

Every public method of the area only reads, so ``NEVER_CALL`` is empty. The tax-lot reads
of one order take a filled sell order from ``find_stock_orders``, a case of the stock-orders
module.
"""

from typing import TypeVar, cast

from greenrobin_stocks import Dividend, StockOrder, StockPosition
from tests.integration.registry import CaseContext, NeverCall, ReadCase

_M = TypeVar("_M")


def _first(value: object, model: type[_M]) -> _M:
    """Return a source's first item, raising ``TypeError`` unless it is a ``model``."""
    if isinstance(value, list) and value:
        first: object = cast("list[object]", value)[0]
        if isinstance(first, model):
            return first
    raise TypeError(f"the source is not a list of {model.__name__}")


# In the sourced calls below, a missing field passes through, and the method's own argument
# check refuses it.


def _tax_lots(ctx: CaseContext) -> object:
    return ctx.client.get_tax_lots(cast("str", _first(ctx.source_value, StockPosition).symbol))


def _dividends_by_instrument(ctx: CaseContext) -> object:
    dividend = _first(ctx.source_value, Dividend)
    dividends = cast("list[Dividend]", ctx.source_value)
    return ctx.client.get_dividends_by_instrument(cast("str", dividend.instrument), dividends)


def _closed_tax_lots(ctx: CaseContext) -> object:
    return ctx.client.get_closed_tax_lots(cast("str", _first(ctx.source_value, StockOrder).id))


def _selected_tax_lots(ctx: CaseContext) -> object:
    return ctx.client.get_selected_tax_lots(cast("str", _first(ctx.source_value, StockOrder).id))


CASES = (
    ReadCase("build_all_holdings", lambda ctx: ctx.client.build_all_holdings()),
    ReadCase("build_holdings", lambda ctx: ctx.client.build_holdings()),
    ReadCase("build_user_profile", lambda ctx: ctx.client.build_user_profile()),
    ReadCase("get_all_accounts", lambda ctx: ctx.client.get_all_accounts()),
    ReadCase("get_all_positions", lambda ctx: ctx.client.get_all_positions()),
    ReadCase("get_day_trades", lambda ctx: ctx.client.get_day_trades()),
    ReadCase("get_dividends", lambda ctx: ctx.client.get_dividends()),
    ReadCase("get_historical_portfolio", lambda ctx: ctx.client.get_historical_portfolio()),
    ReadCase("get_margin_calls", lambda ctx: ctx.client.get_margin_calls()),
    ReadCase("get_open_stock_positions", lambda ctx: ctx.client.get_open_stock_positions()),
    ReadCase("get_total_dividends", lambda ctx: ctx.client.get_total_dividends()),
    ReadCase("load_account_profile", lambda ctx: ctx.client.load_account_profile()),
    ReadCase("load_basic_profile", lambda ctx: ctx.client.load_basic_profile()),
    ReadCase("load_investment_profile", lambda ctx: ctx.client.load_investment_profile()),
    ReadCase("load_portfolio_profile", lambda ctx: ctx.client.load_portfolio_profile()),
    ReadCase("load_security_profile", lambda ctx: ctx.client.load_security_profile()),
    ReadCase("load_user_profile", lambda ctx: ctx.client.load_user_profile()),
    ReadCase("get_tax_lots", _tax_lots, source="get_open_stock_positions"),
    ReadCase("get_dividends_by_instrument", _dividends_by_instrument, source="get_dividends"),
    ReadCase("get_closed_tax_lots", _closed_tax_lots, source="find_stock_orders"),
    ReadCase("get_selected_tax_lots", _selected_tax_lots, source="find_stock_orders"),
)

NEVER_CALL: tuple[NeverCall, ...] = ()
