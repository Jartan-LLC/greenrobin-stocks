"""Read cases of the option-orders area, and its order methods the live suite never calls."""

from greenrobin_stocks import OptionOrder
from tests.integration.cases import first, given
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase


def _option_order_info(ctx: CaseContext) -> object:
    return ctx.client.get_option_order_info(given(first(ctx.source_value, OptionOrder).id))


CASES = (
    ReadCase("get_all_option_orders", lambda ctx: ctx.client.get_all_option_orders()),
    ReadCase("get_all_open_option_orders", lambda ctx: ctx.client.get_all_open_option_orders()),
    ReadCase("get_option_order_info", _option_order_info, source="get_all_option_orders"),
)

NEVER_CALL = (
    NeverCall("order_buy_option_limit", Kind.ORDER),
    NeverCall("order_buy_option_limit_by_id", Kind.ORDER),
    NeverCall("order_buy_option_market", Kind.ORDER),
    NeverCall("order_buy_option_market_by_id", Kind.ORDER),
    NeverCall("order_buy_option_stop_limit", Kind.ORDER),
    NeverCall("order_buy_option_stop_limit_by_id", Kind.ORDER),
    NeverCall("order_option_credit_spread", Kind.ORDER),
    NeverCall("order_option_debit_spread", Kind.ORDER),
    NeverCall("order_option_spread", Kind.ORDER),
    NeverCall("order_sell_option_limit", Kind.ORDER),
    NeverCall("order_sell_option_limit_by_id", Kind.ORDER),
    NeverCall("order_sell_option_market", Kind.ORDER),
    NeverCall("order_sell_option_market_by_id", Kind.ORDER),
    NeverCall("order_sell_option_stop_limit", Kind.ORDER),
    NeverCall("order_sell_option_stop_limit_by_id", Kind.ORDER),
    NeverCall("cancel_option_order", Kind.ORDER),
    NeverCall("cancel_all_option_orders", Kind.ORDER),
)
