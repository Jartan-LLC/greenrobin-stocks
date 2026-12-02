"""Read cases of the stock-orders area, and its order methods the live suite never calls.

``find_stock_orders`` asks for filled sell orders, the source of the accounts area's tax-lot reads
of one order: they read only a sell whose lots were chosen (its ``tax_lot_selection_type`` neither
``"fifo"`` nor ``None``) and skip when the login has none.
"""

from greenrobin_stocks import StockOrder
from tests.integration.cases import first, given
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase


def _stock_order_info(ctx: CaseContext) -> object:
    return ctx.client.get_stock_order_info(given(first(ctx.source_value, StockOrder).id))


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
