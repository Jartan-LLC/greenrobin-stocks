"""On both clients: what a tax-lot sell sends, the account it acts on, its refusals.

Every case runs on ``Client`` and on ``AsyncClient`` through the harness. The listing is the
copied one with its marked default listed last, so a sale that took the first account listed
would send the wrong account's URL. A refusal case registers every reply a sale would read,
so a check that let the call through would show up as requests sent.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    IncompleteResponseError,
    LoginRequiredError,
    RequestRefusedError,
    StockOrder,
    UnknownSymbolError,
)
from greenrobin_stocks._market_data._lookups.urls import INSTRUMENTS
from tests.conftest import UUID, HttpMock, posts
from tests.request.leak_check import leak_check
from tests.stock_orders.tax_lots.support import (
    DEFAULT_URL,
    INSTRUMENT_REQUEST,
    LISTING_REQUEST,
    LOT_A,
    LOT_B,
    LOTS,
    PLANTED,
    QUOTE_REQUEST,
    SALE_REQUESTS,
    SECOND,
    SECOND_URL,
    SYMBOL,
    WHOLE_LOTS,
    answer_listing,
    answer_sale,
    entries,
    marked,
    order_answer,
    page,
    posted,
    rejection,
    requests,
)

pytestmark = pytest.mark.unit

LOT_FIELDS: dict[str, Any] = {
    "tax_lot_selection_type": "custom",
    "position_effect": "close",
    "order_form_version": 7,
    "estimated_fees": [],
    "estimated_total_fee": "0.00",
}


def subset(body: dict[str, Any], expected: dict[str, Any]) -> dict[str, Any]:
    return {field: body.get(field, "<absent>") for field in expected}


def lot(quantity: object, lot_id: object = LOT_A) -> dict[str, object]:
    return {"open_lot_id": lot_id, "quantity": quantity}


# The market branch


def test_without_a_limit_price_it_places_the_market_sell_of_the_total_with_the_lot_fields(
    client: Client, http: HttpMock
):
    answer_sale(http)

    order = client.order_sell_tax_lot(SYMBOL, LOTS)

    expected = {
        **LOT_FIELDS,
        "tax_lots": [
            {"open_lot_id": LOT_A, "quantity": "10"},
            {"open_lot_id": LOT_B, "quantity": "0.5"},
        ],
        "account": DEFAULT_URL,
        "quantity": "10.5",
        "type": "market",
        "trigger": "immediate",
        "side": "sell",
        "time_in_force": "gfd",
        "market_hours": "regular_hours",
    }
    body = posted(http)
    assert subset(body, expected) == expected
    assert "price" not in body
    assert requests(http) == SALE_REQUESTS
    assert isinstance(order, StockOrder)
    assert order.raw == order_answer()


# The limit branch


def test_with_a_limit_price_it_places_the_limit_sell_of_the_total_with_the_lot_fields(
    client: Client, http: HttpMock
):
    answer_sale(http)

    client.order_sell_tax_lot(SYMBOL, WHOLE_LOTS, limit_price="0.3773")

    expected = {
        **LOT_FIELDS,
        "tax_lots": [
            {"open_lot_id": LOT_A, "quantity": "10"},
            {"open_lot_id": LOT_B, "quantity": "5"},
        ],
        "account": DEFAULT_URL,
        "quantity": "15",
        "type": "limit",
        "trigger": "immediate",
        "price": "0.3773",
        "stop_price": None,
        "side": "sell",
        "time_in_force": "gfd",
    }
    assert subset(posted(http), expected) == expected
    assert requests(http) == SALE_REQUESTS


# Each lot's quantity and the total as written


@pytest.mark.parametrize(
    ("quantities", "sent", "total"),
    [
        (("2", "3.000"), ["2", "3.000"], "5.000"),
        ((2, "0.50"), ["2", "0.50"], "2.50"),
        (("0.000001", "0.25"), ["0.000001", "0.25"], "0.250001"),
    ],
)
def test_lot_quantities_and_the_total_are_sent_exactly_as_written(
    client: Client, http: HttpMock, quantities: tuple[object, object], sent: list[str], total: str
):
    answer_sale(http)

    client.order_sell_tax_lot(SYMBOL, [lot(quantities[0]), lot(quantities[1], LOT_B)])

    body = posted(http)
    assert [entry["quantity"] for entry in body["tax_lots"]] == sent
    assert body["quantity"] == total


# Each lot's id, trimmed, and a new ref_id for each sale


def test_each_lot_id_is_sent_trimmed(client: Client, http: HttpMock):
    answer_sale(http)

    client.order_sell_tax_lot(SYMBOL, [lot("10", f" {LOT_A} "), lot("0.5", f"{LOT_B}\t")])

    assert [entry["open_lot_id"] for entry in posted(http)["tax_lots"]] == [LOT_A, LOT_B]


def test_each_sale_sends_a_new_uuid_ref_id(client: Client, http: HttpMock):
    answer_sale(http)

    client.order_sell_tax_lot(SYMBOL, LOTS)
    client.order_sell_tax_lot(SYMBOL, LOTS)

    ref_ids = [body["ref_id"] for _, _, body in posts(http)]
    assert len(ref_ids) == 2
    assert all(UUID.match(ref_id) for ref_id in ref_ids)
    assert ref_ids[0] != ref_ids[1]


# The account, on the selection's operations


def test_with_a_number_it_sells_in_that_account_read_from_the_listing(
    client: Client, http: HttpMock
):
    answer_sale(http, accounts=entries())

    client.order_sell_tax_lot(SYMBOL, LOTS, account_number=SECOND)

    assert posted(http)["account"] == SECOND_URL
    assert requests(http) == SALE_REQUESTS


def test_an_unlisted_number_raises_value_error_after_the_listing_and_sends_no_order(
    client: Client, http: HttpMock
):
    answer_sale(http, accounts=entries())

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        client.order_sell_tax_lot(SYMBOL, LOTS, account_number="900000009")

    assert str(raised.value) == (
        "account_number isn't one of the accounts Robinhood lists for this login"
    )
    assert requests(http) == [LISTING_REQUEST]
    assert posts(http) == []


@pytest.mark.parametrize(
    "markers", [(False, False, False), (True, True, False)], ids=["none", "two"]
)
def test_no_single_marked_default_raises_after_the_listing_and_sends_no_order(
    client: Client, http: HttpMock, markers: tuple[bool, ...]
):
    answer_listing(http, marked(*markers))

    with pytest.raises(DefaultAccountError):
        client.order_sell_tax_lot(SYMBOL, LOTS)

    assert requests(http) == [LISTING_REQUEST]
    assert posts(http) == []


@pytest.mark.parametrize(
    ("number", "error"),
    [("9-1", ValueError), ("", ValueError), (12345, TypeError)],
    ids=["dash", "empty", "int"],
)
def test_a_malformed_number_raises_the_selections_refusal_and_sends_nothing(
    client: Client, http: HttpMock, number: object, error: type[Exception]
):
    answer_sale(http)

    with pytest.raises(error, match=r"^account_number"):
        client.order_sell_tax_lot(SYMBOL, LOTS, account_number=number)  # pyright: ignore[reportArgumentType] -- refused input

    assert http.calls == []


# Every refusal through the method sends nothing

REFUSALS: list[Any] = [
    pytest.param(
        {"lots": lot("1")}, TypeError, r"^lots must be a sequence of mappings", id="mapping"
    ),
    pytest.param({"lots": "lot"}, TypeError, r"^lots must be a sequence of mappings", id="str"),
    pytest.param({"lots": None}, TypeError, r"^lots must be a sequence of mappings", id="None"),
    pytest.param(
        {"lots": iter([lot("1")])},
        TypeError,
        r"^lots must be a sequence of mappings",
        id="iterator",
    ),
    pytest.param({"lots": [lot("1"), "x"]}, TypeError, r"^lots\[1\] must be a mapping", id="entry"),
    pytest.param({"lots": []}, ValueError, r"^lots is empty", id="empty"),
    pytest.param(
        {"lots": [{"open_lot_id": LOT_A}]}, ValueError, r"missing 'quantity'$", id="no-quantity"
    ),
    pytest.param({"lots": [{"quantity": "1"}]}, ValueError, r"missing 'open_lot_id'$", id="no-id"),
    pytest.param(
        {"lots": [{"open_lot_id": LOT_A, "qty": "1"}]},
        ValueError,
        r"unknown key 'qty'$",
        id="qty",
    ),
    pytest.param(
        {"lots": [lot("1", None)]}, TypeError, r'^lots\[0\]\["open_lot_id"\]', id="None-id"
    ),
    pytest.param({"lots": [lot("1", 123)]}, TypeError, r'^lots\[0\]\["open_lot_id"\]', id="int-id"),
    pytest.param({"lots": [lot("1", " ")]}, ValueError, r"is empty after trimming$", id="blank-id"),
    pytest.param(
        {"lots": [lot("1"), lot("2")]}, ValueError, r"^lots\[0\], lots\[1\] have", id="duplicate"
    ),
    pytest.param(
        {"lots": [lot("1"), lot("2", f" {LOT_A} ")]},
        ValueError,
        r"^lots\[0\], lots\[1\] have",
        id="duplicate-after-trimming",
    ),
    *(
        pytest.param(
            {"lots": [lot("1"), lot(quantity, LOT_B)]},
            error,
            r'^lots\[1\]\["quantity"\]',
            id=f"quantity-{label}",
        )
        for label, quantity, error in (
            ("float", 0.5, TypeError),
            ("bool", True, TypeError),
            ("abc", "abc", ValueError),
            ("NaN", "NaN", ValueError),
            ("zero", 0, ValueError),
            ("zeros", "0.00", ValueError),
            ("negative", "-1", ValueError),
            ("seven-places", "0.0000001", ValueError),
        )
    ),
    pytest.param(
        {"lots": [lot("10"), lot("0.5", LOT_B)], "limit_price": "0.3773"},
        ValueError,
        r'^lots\[1\]\["quantity"\] must be a whole number of shares, not 0.5: a limit order',
        id="fractional-limit",
    ),
    pytest.param(
        {"lots": [lot("0.5"), lot("0.5", LOT_B)], "limit_price": "0.3773"},
        ValueError,
        r'^lots\[0\]\["quantity"\] must be a whole number',
        id="half-and-half-limit",
    ),
    pytest.param(
        {"lots": LOTS, "market_hours": "extended_hours"},
        ValueError,
        r'^lots\[1\]\["quantity"\] must be a whole number of shares, not 0.5: orders outside',
        id="fractional-extended",
    ),
    *(
        pytest.param(
            {"lots": WHOLE_LOTS, "limit_price": price},
            error,
            r"^limit_price",
            id=f"price-{label}",
        )
        for label, price, error in (
            ("float", 0.38, TypeError),
            ("bool", True, TypeError),
            ("abc", "abc", ValueError),
            ("zero", "0", ValueError),
            ("negative", "-1", ValueError),
            ("five-places", "0.37733", ValueError),
            ("three-places", "1.001", ValueError),
        )
    ),
    pytest.param({"time_in_force": "gtc"}, ValueError, r'pass time_in_force="gfd"$', id="gtc"),
    pytest.param({"time_in_force": "day"}, ValueError, r"^time_in_force must be one of", id="tif"),
    *(
        pytest.param(
            {"lots": WHOLE_LOTS, "market_hours": session},
            ValueError,
            r"^market_hours is .*, but this library sends only limit orders outside regular hours$",
            id=f"market-{session}",
        )
        for session in ("extended_hours", "all_day_hours")
    ),
    pytest.param(
        {"lots": WHOLE_LOTS, "limit_price": "0.3773", "market_hours": "night"},
        ValueError,
        r"^market_hours must be one of",
        id="session",
    ),
    pytest.param({"symbol": 123}, TypeError, r"^symbol", id="symbol-int"),
    pytest.param({"symbol": ""}, ValueError, r"^symbol", id="symbol-empty"),
]


def sell(client: Client, **overrides: Any) -> StockOrder:
    arguments: dict[str, Any] = {"symbol": SYMBOL, "lots": LOTS, **overrides}
    return client.order_sell_tax_lot(arguments.pop("symbol"), arguments.pop("lots"), **arguments)


@pytest.mark.parametrize(("overrides", "error", "match"), REFUSALS)
def test_each_refusal_raises_before_any_request(
    client: Client, http: HttpMock, overrides: dict[str, Any], error: type[Exception], match: str
):
    answer_sale(http)

    with pytest.raises(error, match=match):
        sell(client, **overrides)

    assert http.calls == []


@pytest.mark.parametrize(("overrides", "error", "match"), REFUSALS)
def test_no_refusal_message_carries_an_account_number_url_or_lot_id(
    client: Client, http: HttpMock, overrides: dict[str, Any], error: type[Exception], match: str
):
    answer_sale(http, accounts=entries())

    with pytest.raises(error, match=match), leak_check(*PLANTED):
        sell(client, account_number=SECOND, **overrides)

    assert http.calls == []


# The instrument's tick, after its read


def test_a_price_off_the_instruments_tick_raises_after_its_read_with_no_post(
    client: Client, http: HttpMock
):
    answer_sale(http, tick="0.05")

    with pytest.raises(ValueError, match=r"^limit_price") as raised:
        client.order_sell_tax_lot(SYMBOL, WHOLE_LOTS, limit_price="10.07")

    assert str(raised.value) == "limit_price is 10.07, not a multiple of the instrument's tick 0.05"
    assert requests(http) == [LISTING_REQUEST, INSTRUMENT_REQUEST]
    assert posts(http) == []


@pytest.mark.parametrize("arguments", [{}, {"limit_price": "0.3900"}], ids=["market", "limit"])
@pytest.mark.parametrize("tick", ["0.00", "-0.01"])
def test_a_zero_or_negative_tick_raises_the_absent_field_error_after_its_read_with_no_post(
    client: Client, http: HttpMock, tick: str, arguments: dict[str, Any]
):
    answer_sale(http, tick=tick)

    with pytest.raises(IncompleteResponseError) as raised:
        client.order_sell_tax_lot(SYMBOL, WHOLE_LOTS, **arguments)

    assert (raised.value.field, raised.value.subject) == ("min_tick_size", SYMBOL)
    assert requests(http) == [LISTING_REQUEST, INSTRUMENT_REQUEST]
    assert posts(http) == []


def test_a_price_on_the_instruments_tick_is_sent_as_written(client: Client, http: HttpMock):
    answer_sale(http, tick="0.05")

    client.order_sell_tax_lot(SYMBOL, WHOLE_LOTS, limit_price="10.10")

    assert posted(http)["price"] == "10.10"


# Placed with the limit sell's time in force and session fields


def test_gtc_with_a_limit_price_is_placed_as_gtc(client: Client, http: HttpMock):
    answer_sale(http)

    client.order_sell_tax_lot(SYMBOL, WHOLE_LOTS, limit_price="0.3773", time_in_force="gtc")

    assert posted(http)["time_in_force"] == "gtc"


@pytest.mark.parametrize(
    ("session", "extended"),
    [("regular_hours", False), ("extended_hours", True), ("all_day_hours", True)],
)
def test_a_limit_sale_in_each_session_sends_the_session_fields(
    client: Client, http: HttpMock, session: str, extended: bool
):
    answer_sale(http)

    client.order_sell_tax_lot(SYMBOL, WHOLE_LOTS, limit_price="0.3773", market_hours=session)

    body = posted(http)
    assert (body["market_hours"], body["extended_hours"]) == (session, extended)


# The login guard and an unknown symbol


def test_a_logged_out_client_raises_and_sends_nothing(logged_out_client: Client, http: HttpMock):
    answer_sale(http)

    with pytest.raises(LoginRequiredError):
        logged_out_client.order_sell_tax_lot(SYMBOL, LOTS)

    assert http.calls == []


def test_an_unknown_symbol_raises_after_the_account_and_instrument_reads_with_no_post(
    client: Client, http: HttpMock
):
    answer_listing(http)
    http.get(INSTRUMENTS, query={"symbol": SYMBOL}, json=page())

    with pytest.raises(UnknownSymbolError) as raised:
        client.order_sell_tax_lot(SYMBOL, LOTS)

    assert raised.value.symbol == SYMBOL
    assert requests(http) == [LISTING_REQUEST, INSTRUMENT_REQUEST]
    assert posts(http) == []


@pytest.mark.parametrize("field", ["ask_price", "bid_price"])
@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param({"lots": LOTS}, id="market"),
        pytest.param({"lots": WHOLE_LOTS, "limit_price": "0.3900"}, id="limit"),
    ],
)
def test_an_absent_quote_price_raises_the_lookups_error_with_no_post(
    client: Client, http: HttpMock, arguments: dict[str, Any], field: str
):
    answer_sale(http, **{field.removesuffix("_price"): None})

    with pytest.raises(IncompleteResponseError) as raised:
        client.order_sell_tax_lot(SYMBOL, **arguments)

    assert raised.value.field == field
    assert requests(http) == [LISTING_REQUEST, INSTRUMENT_REQUEST, QUOTE_REQUEST]
    assert posts(http) == []


# Lots Robinhood refuses, after one POST and no tax-lot request


def test_lots_robinhood_refuses_raise_its_status_and_body_after_one_post(
    client: Client, http: HttpMock
):
    body = rejection("synthetic: lot not available")
    answer_sale(http, post={"status": 400, "json": body})

    with pytest.raises(RequestRefusedError) as raised:
        client.order_sell_tax_lot(SYMBOL, LOTS)

    assert (raised.value.status, raised.value.body) == (400, body)
    assert requests(http) == SALE_REQUESTS
