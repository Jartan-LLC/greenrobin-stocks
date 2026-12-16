"""On both clients: a stock order reads only the quote side its kind needs.

A market buy is collared from the ask, a by-dollar buy is sized and collared from the ask, and a
by-dollar sell is sized from the bid. Every other quoted kind takes the caller's prices or none.
A needed side the quote lacks refuses the order before its POST; a side the order doesn't need
is sent as Robinhood quoted it, ``null`` when the quote has none. A trailing stop is computed
from the last trade price and sends neither side (``test_sent_values.py``).
"""

from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client, IncompleteResponseError
from tests.conftest import HttpMock, posts
from tests.docstring_raises import entries
from tests.stock_orders.placement.support import (
    LISTING_REQUEST,
    METHODS,
    PLACEMENT_REQUESTS,
    SYMBOL,
    answer_instrument,
    answer_listing,
    answer_placement,
    answer_quote,
    arguments,
    instrument_request,
    quote_request,
    requests,
)

pytestmark = pytest.mark.unit

ASK, BID = "ask_price", "bid_price"
SIDES = (ASK, BID)
# The default quote's sides, rounded half up on their band, as a body sends them.
SENT = {ASK: "0.3813", BID: "0.3812"}

# Each quoted order: its method, the keywords changed from its valid call, and the side it
# needs, or None.
ORDERS: list[tuple[str, dict[str, object], str | None]] = [
    ("order_buy_market", {}, ASK),
    ("order_buy_fractional_by_quantity", {}, ASK),
    ("order_buy_fractional_by_price", {}, ASK),
    ("order_sell_market", {}, None),
    ("order_sell_fractional_by_quantity", {}, None),
    ("order_sell_fractional_by_price", {}, BID),
    ("order_buy_limit", {}, None),
    ("order_sell_limit", {}, None),
    ("order_buy_stop_loss", {}, None),
    ("order_sell_stop_loss", {}, None),
    ("order_buy_stop_limit", {}, None),
    ("order_sell_stop_limit", {}, None),
    ("order", {"side": "buy"}, ASK),
    ("order", {"side": "sell"}, None),
    ("order", {"side": "buy", "limit_price": "0.3800"}, None),
    ("order", {"side": "sell", "limit_price": "0.3800"}, None),
    ("order", {"side": "sell", "stop_price": "0.37"}, None),
]

# The quote field each method's IncompleteResponseError entry names: the side its valid call
# needs, the same the cases above raise, or the last trade price for a trailing stop. ``order``
# names the ask its market buy needs; a method needing no quote price names none.
ENTRY_FIELD: dict[str, str | None] = {
    **{name: needed for name, overrides, needed in ORDERS if not overrides},
    "order": ASK,
    **{name: "last_trade_price" for name in METHODS if "trailing" in name},
}


def case_id(name: str, overrides: dict[str, object]) -> str:
    return "-".join([name, *(f"{key}={value}" for key, value in overrides.items())])


UNNEEDED = [
    pytest.param(name, overrides, side, id=f"{case_id(name, overrides)}-{side}")
    for name, overrides, needed in ORDERS
    for side in SIDES
    if side != needed
]
NEEDED = [
    pytest.param(name, overrides, needed, id=case_id(name, overrides))
    for name, overrides, needed in ORDERS
    if needed is not None
]


def place(client: Client, name: str, overrides: dict[str, object]) -> object:
    return getattr(client, name)(**arguments(name, **overrides))


def without(body: dict[str, Any], *fields: str) -> dict[str, Any]:
    return {key: value for key, value in body.items() if key not in fields}


@pytest.mark.parametrize(("name", "overrides", "side"), UNNEEDED)
def test_a_side_the_order_does_not_need_is_sent_as_null_when_the_quote_lacks_it(
    client: Client, http: HttpMock, name: str, overrides: dict[str, object], side: str
):
    answer_placement(http)
    answer_placement(http, **{side.removesuffix("_price"): None})

    place(client, name, overrides)
    place(client, name, overrides)

    [(_, _, quoted), (_, _, one_sided)] = posts(http)
    [other] = [field for field in SIDES if field != side]
    assert (one_sided[side], one_sided[other]) == (None, SENT[other])
    assert list(one_sided) == list(quoted)
    assert without(one_sided, side, "ref_id") == without(quoted, side, "ref_id")
    assert requests(http) == PLACEMENT_REQUESTS * 2


@pytest.mark.parametrize(("name", "overrides", "side"), NEEDED)
def test_a_needed_side_the_quote_lacks_raises_naming_it_with_no_post(
    client: Client, http: HttpMock, name: str, overrides: dict[str, object], side: str
):
    answer_listing(http)
    answer_instrument(http)
    answer_quote(http, **{side.removesuffix("_price"): None})

    with pytest.raises(IncompleteResponseError) as raised:
        place(client, name, overrides)

    assert (raised.value.field, raised.value.subject) == (side, SYMBOL)
    assert requests(http) == [LISTING_REQUEST, instrument_request(), quote_request()]
    assert posts(http) == []


def test_the_entry_table_covers_every_placement_method():
    assert sorted(ENTRY_FIELD) == sorted(METHODS)


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize(("name", "field"), ENTRY_FIELD.items())
def test_each_incomplete_response_entry_names_the_quote_field_its_kind_needs(
    cls: type, name: str, field: str | None
):
    entry = entries(getattr(cls, name))["IncompleteResponseError"]

    named = {quoted for quoted in (ASK, BID, "last_trade_price") if f"``{quoted}``" in entry}
    assert named == ({field} if field else set())
