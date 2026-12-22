"""The tax-lot sell's routine: placement's stages, its own form version and the lot fields.

A sale sends what the matching sell sends, in placement's order and nothing else: the account
read, one instrument GET, one quotes GET and one POST. Nothing is caught.
"""

from typing import Final

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._stock_orders._history import StockOrder
from greenrobin_stocks._stock_orders._placement import prepare_order, send_order
from greenrobin_stocks._stock_orders._tax_lots.lots import TaxLotSale, lot_fields

# The version upstream robin_stocks PR 1648's ``order_sell_tax_lot`` sends, which Robinhood has
# accepted on a live sell. As of December 2026, no live read has confirmed the fee fields
# ``lot_fields`` adds; #174 tracks that check.
TAX_LOT_ORDER_FORM_VERSION: Final = 7


def sell_tax_lots(
    state: ClientState, sale: TaxLotSale, account_number: str | None, *, ref_id: str
) -> Routine[StockOrder]:
    """Sell a checked sale's lots with one POST.

    Args:
        state: The client's state.
        sale: The checked sale.
        account_number: The account to act on, or ``None`` for the default account.
        ref_id: The order's ``ref_id``, already checked, which the POST carries.

    Returns:
        The order Robinhood answered with.
    """
    body = yield from prepare_order(
        state,
        sale.spec,
        account_number,
        ref_id=ref_id,
        order_form_version=TAX_LOT_ORDER_FORM_VERSION,
    )
    body.update(lot_fields(sale))
    return (yield from send_order(state, body, ref_id=ref_id))
