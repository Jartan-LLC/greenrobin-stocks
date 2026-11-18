"""Read cases of the stock-orders slot, and its order methods the live suite never calls.

``find_stock_orders`` asks for filled sell orders, the only kind with closed and selected
tax lots, so it is also the source of the accounts slot's tax-lot reads of one order.
"""

from typing import TypeVar, cast

from greenrobin_stocks import StockOrder
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase

_M = TypeVar("_M")


def _first(value: object, model: type[_M]) -> _M:
    """Return a source's first item, raising ``TypeError`` unless it is a ``model``."""
    if isinstance(value, list) and value:
        first: object = cast("list[object]", value)[0]
        if isinstance(first, model):
            return first
    raise TypeError(f"the source is not a list of {model.__name__}")


def _stock_order_info(ctx: CaseContext) -> object:
    # A missing id passes through, and the method's own argument check refuses it.
    return ctx.client.get_stock_order_info(cast("str", _first(ctx.source_value, StockOrder).id))


CASES = (
    ReadCase("get_all_stock_orders", lambda ctx: ctx.client.get_all_stock_orders()),
    ReadCase("get_all_open_stock_orders", lambda ctx: ctx.client.get_all_open_stock_orders()),
    ReadCase("get_stock_order_info", _stock_order_info, source="get_all_stock_orders"),
    ReadCase(
        "find_stock_orders",
        lambda ctx: ctx.client.find_stock_orders(side="sell", state="filled"),
    ),
)

NEVER_CALL = (
    NeverCall("order", Kind.ORDER),
    NeverCall("order_buy_fractional_by_price", Kind.ORDER),
    NeverCall("order_buy_fractional_by_quantity", Kind.ORDER),
    NeverCall("order_buy_limit", Kind.ORDER),
    NeverCall("order_buy_market", Kind.ORDER),
    NeverCall("order_buy_stop_limit", Kind.ORDER),
    NeverCall("order_buy_stop_loss", Kind.ORDER),
    NeverCall("order_buy_trailing_stop", Kind.ORDER),
    NeverCall("order_sell_fractional_by_price", Kind.ORDER),
    NeverCall("order_sell_fractional_by_quantity", Kind.ORDER),
    NeverCall("order_sell_limit", Kind.ORDER),
    NeverCall("order_sell_market", Kind.ORDER),
    NeverCall("order_sell_stop_limit", Kind.ORDER),
    NeverCall("order_sell_stop_loss", Kind.ORDER),
    NeverCall("order_sell_tax_lot", Kind.ORDER),
    NeverCall("order_sell_trailing_stop", Kind.ORDER),
    NeverCall("order_trailing_stop", Kind.ORDER),
    NeverCall("cancel_stock_order", Kind.ORDER),
    NeverCall("cancel_all_stock_orders", Kind.ORDER),
)
