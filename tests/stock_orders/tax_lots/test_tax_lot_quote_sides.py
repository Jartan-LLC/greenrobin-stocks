"""On both clients: a tax-lot sell needs no quote side, and sends one the quote lacks as ``null``.

A tax-lot sell is a market or limit sell: neither is sized or collared from the quote, so a
quote with no ask or no bid refuses nothing, and the body carries the side as ``null`` beside
the lot fields.
"""

from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client
from tests.conftest import HttpMock, posts
from tests.docstring_raises import entries
from tests.stock_orders.tax_lots.support import (
    LOTS,
    SALE_REQUESTS,
    SYMBOL,
    WHOLE_LOTS,
    answer_sale,
    requests,
)

pytestmark = pytest.mark.unit

NAME = "order_sell_tax_lot"
SIDES = ("ask_price", "bid_price")
# The default quote's sides, rounded half up on their band, as a body sends them.
SENT = {"ask_price": "0.3813", "bid_price": "0.3812"}
SALES = [
    pytest.param({"lots": LOTS}, id="market"),
    pytest.param({"lots": WHOLE_LOTS, "limit_price": "0.3900"}, id="limit"),
]


def without(body: dict[str, Any], *fields: str) -> dict[str, Any]:
    return {key: value for key, value in body.items() if key not in fields}


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("sale", SALES)
def test_a_side_the_quote_lacks_is_sent_as_null_with_the_lot_fields(
    client: Client, http: HttpMock, sale: dict[str, Any], side: str
):
    answer_sale(http)
    answer_sale(http, **{side.removesuffix("_price"): None})

    client.order_sell_tax_lot(SYMBOL, **sale)
    client.order_sell_tax_lot(SYMBOL, **sale)

    [(_, _, quoted), (_, _, one_sided)] = posts(http)
    [other] = [field for field in SIDES if field != side]
    assert (one_sided[side], one_sided[other]) == (None, SENT[other])
    assert one_sided["tax_lot_selection_type"] == "custom"
    assert list(one_sided) == list(quoted)
    assert without(one_sided, side, "ref_id") == without(quoted, side, "ref_id")
    assert requests(http) == SALE_REQUESTS * 2


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
def test_the_incomplete_response_entry_names_no_quote_side(cls: type):
    entry = entries(getattr(cls, NAME))["IncompleteResponseError"]

    assert [side for side in SIDES if side in entry] == []
