"""Read cases and never-call entries of the crypto slot.

No case skips for a missing crypto account: the crypto reads return empty for one, and
``load_crypto_profile`` returns ``None``, so ``get_crypto_order_info`` reports
``skipped: nothing to read`` through its source.
"""

from typing import TypeVar, cast

from greenrobin_stocks._crypto.models import CryptoOrder, CurrencyPair
from tests.integration.registry import CaseContext, Kind, NeverCall, ReadCase

CRYPTO = "BTC"

_M = TypeVar("_M")


def _first(value: object, model: type[_M]) -> _M:
    """Return a source's first item (or the source itself), checked to be a ``model``."""
    item = cast("list[object]", value)[0] if isinstance(value, list) else value
    if not isinstance(item, model):
        raise TypeError(f"the source holds no {model.__name__}")
    return item


# A missing id is passed on below, and the method's own check fails the case.
def _crypto_info_by_id(ctx: CaseContext) -> object:
    pair = _first(ctx.source_value, CurrencyPair)
    return ctx.client.get_crypto_info_by_id(cast("str", pair.id))


def _crypto_quote_from_id(ctx: CaseContext) -> object:
    pair = _first(ctx.source_value, CurrencyPair)
    return ctx.client.get_crypto_quote_from_id(cast("str", pair.id))


def _crypto_order_info(ctx: CaseContext) -> object:
    order = _first(ctx.source_value, CryptoOrder)
    return ctx.client.get_crypto_order_info(cast("str", order.id))


CASES = (
    ReadCase("load_crypto_profile", lambda ctx: ctx.client.load_crypto_profile()),
    ReadCase("get_crypto_currency_pairs", lambda ctx: ctx.client.get_crypto_currency_pairs()),
    ReadCase("get_crypto_positions", lambda ctx: ctx.client.get_crypto_positions()),
    ReadCase("get_open_crypto_positions", lambda ctx: ctx.client.get_open_crypto_positions()),
    ReadCase("get_all_crypto_orders", lambda ctx: ctx.client.get_all_crypto_orders()),
    ReadCase("get_all_open_crypto_orders", lambda ctx: ctx.client.get_all_open_crypto_orders()),
    ReadCase("get_crypto_info", lambda ctx: ctx.client.get_crypto_info(CRYPTO)),
    ReadCase("get_crypto_id", lambda ctx: ctx.client.get_crypto_id(CRYPTO)),
    ReadCase("get_crypto_quote", lambda ctx: ctx.client.get_crypto_quote(CRYPTO)),
    ReadCase("get_crypto_historicals", lambda ctx: ctx.client.get_crypto_historicals(CRYPTO)),
    ReadCase("get_crypto_info_by_id", _crypto_info_by_id, source="get_crypto_info"),
    ReadCase("get_crypto_quote_from_id", _crypto_quote_from_id, source="get_crypto_info"),
    ReadCase("get_crypto_order_info", _crypto_order_info, source="get_all_crypto_orders"),
)

NEVER_CALL = (
    NeverCall("order_crypto", Kind.ORDER),
    NeverCall("order_buy_crypto_by_price", Kind.ORDER),
    NeverCall("order_buy_crypto_by_quantity", Kind.ORDER),
    NeverCall("order_buy_crypto_limit", Kind.ORDER),
    NeverCall("order_buy_crypto_limit_by_price", Kind.ORDER),
    NeverCall("order_sell_crypto_by_price", Kind.ORDER),
    NeverCall("order_sell_crypto_by_quantity", Kind.ORDER),
    NeverCall("order_sell_crypto_limit", Kind.ORDER),
    NeverCall("order_sell_crypto_limit_by_price", Kind.ORDER),
    NeverCall("cancel_crypto_order", Kind.ORDER),
    NeverCall("cancel_all_crypto_orders", Kind.ORDER),
)
