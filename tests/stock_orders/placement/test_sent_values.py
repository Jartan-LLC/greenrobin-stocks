"""The values each POST carries: sessions, caller numbers as written, ticks, by-dollar and computed.

The accepted values, a new ref_id for each order, the tick refusals after the instrument read,
the by-dollar sizing and the computed prices.
"""

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from greenrobin_stocks import Client, IncompleteResponseError, RequestRefusedError
from greenrobin_stocks._stock_orders import _placement
from tests.conftest import UUID, HttpMock, posts
from tests.stock_orders.placement.support import (
    CALLS,
    LISTING_REQUEST,
    PLACEMENT_REQUESTS,
    SYMBOL,
    Call,
    answer_instrument,
    answer_listing,
    answer_placement,
    answer_post,
    answer_quote,
    arguments,
    call_ids,
    instrument_request,
    parameters,
    posted,
    quote_request,
    requests,
    taking,
)

pytestmark = pytest.mark.unit


def place(client: Client, name: str, **overrides: object) -> object:
    return getattr(client, name)(**arguments(name, **overrides))


# The body field each caller price lands in, for a method taking it.
PRICE_FIELD = {"limit_price": "price", "stop_price": "stop_price"}


def price_cases(values: list[str]) -> list[Any]:
    return [
        pytest.param(name, argument, value, id=f"{name}-{argument}-{value}")
        for argument in ("limit_price", "stop_price")
        for name in taking(argument)
        for value in values
    ]


def order_with(argument: str, value: str, name: str, other: str | None = None) -> dict[str, object]:
    """Keywords putting ``value`` in ``argument``, and ``other`` in a stop-limit's other price."""
    overrides: dict[str, object] = {argument: value}
    takes = parameters(name)
    if other is not None and "limit_price" in takes and "stop_price" in takes and name != "order":
        overrides["stop_price" if argument == "limit_price" else "limit_price"] = other
    return overrides


# Session fields

DOLLAR_BUY = "order_buy_fractional_by_price"
DOLLAR_SELL = "order_sell_fractional_by_price"
DOLLAR_ORDERS = [DOLLAR_BUY, DOLLAR_SELL]
# A by-dollar order sends Robinhood's dollar body, which has no extended_hours flag.
FLAGGED_CALLS = [call for call in CALLS if call[0] not in DOLLAR_ORDERS]


@pytest.mark.parametrize("call", FLAGGED_CALLS, ids=call_ids)
def test_the_default_session_is_sent_as_regular_hours(client: Client, http: HttpMock, call: Call):
    answer_placement(http)

    place(client, call[0])

    body = posted(http)
    assert (body["market_hours"], body["extended_hours"]) == ("regular_hours", False)


@pytest.mark.parametrize("name", DOLLAR_ORDERS)
def test_a_dollar_order_sends_regular_hours_and_no_extended_hours_flag(
    client: Client, http: HttpMock, name: str
):
    answer_placement(http)

    place(client, name)

    body = posted(http)
    assert body["market_hours"] == "regular_hours"
    assert "extended_hours" not in body


@pytest.mark.parametrize("session", ["extended_hours", "all_day_hours"])
def test_a_limit_buy_outside_regular_hours_sends_the_session_and_the_flag(
    client: Client, http: HttpMock, session: str
):
    answer_placement(http)

    place(client, "order_buy_limit", market_hours=session)

    body = posted(http)
    assert (body["market_hours"], body["extended_hours"]) == (session, True)
    assert requests(http) == PLACEMENT_REQUESTS


# A new ref_id for each order


@pytest.mark.parametrize("call", CALLS, ids=call_ids)
def test_each_order_sends_a_new_uuid_ref_id(client: Client, http: HttpMock, call: Call):
    answer_placement(http)

    place(client, call[0])
    place(client, call[0])

    ref_ids = [body["ref_id"] for _, _, body in posts(http)]
    assert len(ref_ids) == 2
    assert all(UUID.match(ref_id) for ref_id in ref_ids)
    assert ref_ids[0] != ref_ids[1]


# Caller numbers as written


def test_caller_numbers_are_sent_as_written_trailing_zeros_kept(client: Client, http: HttpMock):
    answer_placement(http)
    place(client, "order_buy_limit", quantity=10, limit_price="0.3800")
    answer_placement(http)
    place(client, "order_buy_stop_loss", stop_price=Decimal("0.4"))
    answer_placement(http)
    place(client, "order_sell_trailing_stop", trail_amount="0.0500", trail_type="amount")

    limit, stop, trailing = (body for _, _, body in posts(http))
    assert (limit["quantity"], limit["price"]) == ("10", "0.3800")
    assert stop["stop_price"] == "0.4"
    assert trailing["trailing_peg"]["price"]["amount"] == "0.0500"


FRACTIONAL_MARKETS: list[tuple[str, dict[str, object]]] = [
    ("order_buy_market", {}),
    ("order_sell_market", {}),
    ("order_buy_fractional_by_quantity", {}),
    ("order_sell_fractional_by_quantity", {}),
    ("order", {"side": "buy"}),
    ("order", {"side": "sell", "time_in_force": "gfd"}),
]


@pytest.mark.parametrize(
    ("name", "extra"), FRACTIONAL_MARKETS, ids=[f"{n}-{e}" for n, e in FRACTIONAL_MARKETS]
)
@pytest.mark.parametrize("value", ["0.5", "0.000001", "1.123456", "0.5000000"])
def test_a_fractional_quantity_on_a_regular_hours_market_order_is_sent_as_written(
    client: Client, http: HttpMock, name: str, extra: dict[str, object], value: str
):
    answer_placement(http)

    place(client, name, quantity=value, **extra)

    assert posted(http)["quantity"] == value
    assert requests(http) == PLACEMENT_REQUESTS


@pytest.mark.parametrize(("value", "written"), [("10.000", "10.000"), (Decimal("2.0"), "2.0")])
@pytest.mark.parametrize(
    "name",
    ["order_buy_limit", "order_sell_stop_loss", "order_buy_stop_limit", "order_trailing_stop"],
)
def test_a_whole_quantity_written_with_decimals_is_whole_and_sent_as_written(
    client: Client, http: HttpMock, name: str, value: object, written: str
):
    answer_placement(http)

    place(client, name, quantity=value)

    assert posted(http)["quantity"] == written


# Prices on their band, sent as written

ON_BAND = [
    "0.3773",
    "0.0001",
    "0.005",
    "0.9999",
    "1",
    "1.00",
    "353.56",
    "0.38000",
    "12.500",
    "1.0000",
]


@pytest.mark.parametrize(("name", "argument", "value"), price_cases(ON_BAND))
def test_a_price_on_its_band_is_sent_as_written(
    client: Client, http: HttpMock, name: str, argument: str, value: str
):
    answer_placement(http)

    place(client, name, **order_with(argument, value, name))

    assert posted(http)[PRICE_FIELD[argument]] == value


@pytest.mark.parametrize(
    ("name", "extra"),
    [("order_buy_stop_limit", {}), ("order_sell_stop_limit", {}), ("order", {"side": "buy"})],
)
def test_each_stop_limit_price_is_checked_and_sent_in_its_own_band(
    client: Client, http: HttpMock, name: str, extra: dict[str, object]
):
    answer_placement(http)

    place(client, name, limit_price="1.05", stop_price="0.9999", **extra)

    body = posted(http)
    assert (body["price"], body["stop_price"]) == ("1.05", "0.9999")


# The tick, after the instrument read


@pytest.mark.parametrize(("name", "argument", "value"), price_cases(["10.05"]))
def test_a_price_on_the_tick_is_sent(
    client: Client, http: HttpMock, name: str, argument: str, value: str
):
    answer_placement(http, tick="0.05", ask="10.00", bid="9.95", last="10.00")

    place(client, name, **order_with(argument, value, name, other=value))

    assert posted(http)[PRICE_FIELD[argument]] == value


@pytest.mark.parametrize(
    ("name", "argument", "value", "tick", "other"),
    [
        pytest.param(name, argument, value, tick, other, id=f"{name}-{argument}-{value}-{tick}")
        for argument in ("limit_price", "stop_price")
        for name in taking(argument)
        for value, tick, other in (("10.07", "0.05", "10.05"), ("0.3801", "0.01", "0.38"))
    ],
)
def test_a_price_off_the_tick_is_refused_after_the_instrument_read_and_before_the_quote(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client, http: HttpMock, name: str, argument: str, value: str, tick: str, other: str
):
    answer_listing(http)
    answer_instrument(http, tick=tick)

    with pytest.raises(ValueError, match=f"^{argument}") as raised:
        place(client, name, **order_with(argument, value, name, other=other))

    assert (
        str(raised.value)
        == f"{argument} is {value}, not a multiple of the instrument's tick {tick}"
    )
    assert requests(http) == [LISTING_REQUEST, instrument_request()]
    assert posts(http) == []


@pytest.mark.parametrize("name", [name for name, _, _ in CALLS])
@pytest.mark.parametrize("tick", ["0.00", "-0.01"])
def test_a_zero_or_negative_tick_raises_the_absent_field_error_before_the_quote(
    client: Client, http: HttpMock, name: str, tick: str
):
    answer_listing(http)
    answer_instrument(http, tick=tick)

    with pytest.raises(IncompleteResponseError) as raised:
        place(client, name)

    assert (raised.value.field, raised.value.subject) == ("min_tick_size", SYMBOL)
    assert requests(http) == [LISTING_REQUEST, instrument_request()]
    assert posts(http) == []


@pytest.mark.parametrize("name", taking("limit_price"))
def test_a_sub_dollar_price_on_a_one_cent_tick_is_sent(client: Client, http: HttpMock, name: str):
    answer_placement(http, tick="0.01")

    place(client, name, **order_with("limit_price", "0.38", name, other="0.38"))

    assert posted(http)["price"] == "0.38"


def test_no_placement_module_rounds_with_round_price():
    for path in Path(_placement.__file__).parent.rglob("*.py"):
        assert "round_price" not in path.read_text(encoding="utf-8"), path


# By-dollar orders


@pytest.mark.parametrize(
    ("amount", "sent"),
    [
        ("1", "1"),
        ("1.00", "1.00"),
        ("1.5", "1.5"),
        ("1.000", "1.000"),
        ("12.34", "12.34"),
        ("1E+2", "100"),
        (Decimal("2.10"), "2.10"),
        (25, "25"),
    ],
)
@pytest.mark.parametrize(("ask", "bid"), [("353.56", "353.55"), ("0.3812", "0.3811")])
@pytest.mark.parametrize(("name", "effect"), [(DOLLAR_BUY, "open"), (DOLLAR_SELL, "close")])
def test_a_dollar_order_sends_the_amount_as_written_and_no_quantity_whatever_the_quote(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    name: str,
    effect: str,
    amount: object,
    sent: str,
    ask: str,
    bid: str,
):
    answer_placement(http, ask=ask, bid=bid)

    place(client, name, amount_in_dollars=amount)

    body = posted(http)
    assert body["dollar_based_amount"] == {"amount": sent, "currency_code": "USD"}
    assert (body["type"], body["trigger"], body["position_effect"]) == (
        "market",
        "immediate",
        effect,
    )
    assert body["order_form_version"] == 7
    assert {"quantity", "price", "preset_percent_limit", "stop_price", "extended_hours"}.isdisjoint(
        body
    )
    assert requests(http) == PLACEMENT_REQUESTS


@pytest.mark.parametrize(("price", "sent"), [("0.00", "0.0000"), ("-1", "-1.0000")])
@pytest.mark.parametrize("side", ["ask", "bid"])
@pytest.mark.parametrize("name", DOLLAR_ORDERS)
def test_a_dollar_order_against_a_zero_or_negative_quote_side_is_sent_with_it_as_quoted(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client, http: HttpMock, name: str, side: str, price: str, sent: str
):
    answer_placement(http, **{side: price})

    place(client, name)

    assert posted(http)[f"{side}_price"] == sent
    assert requests(http) == PLACEMENT_REQUESTS


@pytest.mark.parametrize("name", ["order_buy_market", "order_buy_fractional_by_quantity", "order"])
@pytest.mark.parametrize("price", ["0.00", "-1"])
def test_a_market_buy_against_a_zero_or_negative_ask_raises_the_absent_price_error_with_no_post(
    client: Client, http: HttpMock, name: str, price: str
):
    answer_listing(http)
    answer_instrument(http)
    answer_quote(http, ask=price)

    with pytest.raises(IncompleteResponseError) as raised:
        place(client, name)

    assert (raised.value.field, raised.value.subject) == ("ask_price", SYMBOL)
    assert requests(http) == [LISTING_REQUEST, instrument_request(), quote_request()]
    assert posts(http) == []


# A trailing stop is computed from the last trade price and sends no bid or ask. Every other
# kind sends both, needing only the side it is collared from (test_quote_sides.py).
TRAILING = [name for name, _, _ in CALLS if "trailing" in name]
QUOTE_SIDES = ["ask_price", "bid_price"]


@pytest.mark.parametrize("field", QUOTE_SIDES)
@pytest.mark.parametrize("name", TRAILING)
def test_a_trailing_stop_is_placed_against_a_one_sided_quote(
    client: Client, http: HttpMock, name: str, field: str
):
    answer_placement(http, **{field.removesuffix("_price"): None})

    place(client, name)

    assert requests(http) == PLACEMENT_REQUESTS
    assert field not in posted(http)


def test_a_by_dollar_sell_robinhood_refuses_raises_its_status_and_body_after_one_post(
    client: Client, http: HttpMock
):
    refusal = {"non_field_errors": ["synthetic: not enough shares"]}
    answer_listing(http)
    answer_instrument(http)
    answer_quote(http)
    answer_post(http, status=400, json=refusal)

    with pytest.raises(RequestRefusedError) as raised:
        place(client, "order_sell_fractional_by_price")

    assert (raised.value.status, raised.value.body) == (400, refusal)
    assert requests(http) == PLACEMENT_REQUESTS


# Computed prices

MARKET_BUYS: list[tuple[str, dict[str, object]]] = [
    ("order_buy_market", {}),
    ("order_buy_fractional_by_quantity", {}),
    ("order", {"side": "buy"}),
]


@pytest.mark.parametrize(("name", "extra"), MARKET_BUYS, ids=[n for n, _ in MARKET_BUYS])
@pytest.mark.parametrize(
    ("ask", "tick", "collar"),
    [
        ("0.381234", None, "0.3813"),
        ("10.005", None, "10.01"),
        ("0.99995", None, "1.00"),
        ("0.38", None, "0.3800"),
        ("10.01", "0.05", "10.05"),
    ],
)
def test_a_market_buys_collar_is_the_ask_rounded_up_to_its_increment(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    name: str,
    extra: dict[str, object],
    ask: str,
    tick: str | None,
    collar: str,
):
    answer_placement(http, tick=tick, ask=ask)

    place(client, name, **extra)

    assert posted(http)["price"] == collar


@pytest.mark.parametrize(
    ("name", "extra", "sell"),
    [
        ("order_buy_trailing_stop", {}, False),
        ("order_sell_trailing_stop", {}, True),
        ("order_trailing_stop", {"side": "buy"}, False),
        ("order_trailing_stop", {"side": "sell"}, True),
    ],
)
@pytest.mark.parametrize(
    ("last", "tick", "sell_stop", "buy_stop", "buy_limit"),
    [
        ("0.3811", None, "0.1906", "0.5716", "0.6002"),
        ("10.03", "0.05", "5.05", "15.00", "15.75"),
    ],
)
def test_a_trailing_stops_prices_are_rounded_toward_the_market(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    name: str,
    extra: dict[str, object],
    sell: bool,
    last: str,
    tick: str | None,
    sell_stop: str,
    buy_stop: str,
    buy_limit: str,
):
    answer_placement(http, tick=tick, last=last)

    place(client, name, trail_amount="50", **extra)

    body = posted(http)
    if sell:
        assert body["stop_price"] == sell_stop
        assert "price" not in body
    else:
        assert (body["stop_price"], body["price"]) == (buy_stop, buy_limit)


@pytest.mark.parametrize("call", [c for c in CALLS if "trailing" not in c[0]], ids=call_ids)
def test_the_quote_fields_are_on_their_band_rounded_to_the_nearest_half_up(
    client: Client, http: HttpMock, call: Call
):
    answer_placement(http, ask="0.381250", bid="0.381249")

    place(client, call[0])

    body = posted(http)
    assert (body["ask_price"], body["bid_price"]) == ("0.3813", "0.3812")


def test_the_quote_fields_ignore_the_tick(client: Client, http: HttpMock):
    answer_placement(http, tick="0.05", ask="0.381250", bid="0.381249")

    place(client, "order_buy_market")

    body = posted(http)
    assert (body["ask_price"], body["bid_price"], body["price"]) == ("0.3813", "0.3812", "0.4000")


@pytest.mark.parametrize(
    ("name", "field"), [("order_buy_market", "bid_price"), ("order_sell_market", "ask_price")]
)
def test_a_negative_unused_quote_side_is_sent_rounded_to_the_nearest(
    client: Client, http: HttpMock, name: str, field: str
):
    answer_placement(http, **{field.removesuffix("_price"): "-0.12346"})

    place(client, name)

    assert posted(http)[field] == "-0.1235"
