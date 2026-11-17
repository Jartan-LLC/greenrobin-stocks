"""The tax-lot sell's routine: placement's stages, with the lot fields added to the body.

A sale sends what the matching sell sends, in placement's order and nothing else: the account
read, one instrument GET, one quotes GET and one POST. Nothing is caught.
"""

from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._stock_orders._history import StockOrder
from greenrobin_stocks._stock_orders._placement import prepare_order, send_order
from greenrobin_stocks._stock_orders._tax_lots.lots import TaxLotSale, lot_fields


def sell_tax_lots(
    state: ClientState, sale: TaxLotSale, account_number: str | None
) -> Routine[StockOrder]:
    """Sell a checked sale's lots with one POST.

    Args:
        state: The client's state.
        sale: The checked sale.
        account_number: The account to act on, or ``None`` for the marked default.

    Returns:
        The order Robinhood answered with.
    """
    body = yield from prepare_order(state, sale.spec, account_number)
    body.update(lot_fields(sale))
    return (yield from send_order(state, body))
