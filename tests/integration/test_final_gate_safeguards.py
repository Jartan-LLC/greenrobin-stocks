"""The final-gate tool's safeguard functions, at their boundaries.

Expected prices and costs are written out by hand, not computed with the library's
shaping, so a change in how a far price is chosen fails here. The refusal words are
written out too.
"""

import datetime
from decimal import Decimal

import pytest

from greenrobin_stocks import (
    Account,
    DayTradeHistory,
    MarketHours,
    OptionInstrument,
    OptionTickSchedule,
    RequestRefusedError,
    StockInstrument,
    StockPosition,
    TaxLot,
    UnknownSymbol,
)
from greenrobin_stocks._models.base import build
from tests.integration.final_gate.refusals import is_refusal, sent_nothing
from tests.integration.final_gate.safeguards import (
    NO_QUOTE,
    STOCK_QUANTITY_STEP,
    TOO_NEAR,
    TRAIL_PERCENT,
    FittingPosition,
    OrderState,
    PriceSide,
    Quote,
    Session,
    covers,
    day_trade_count,
    far_enough,
    fitting_lot,
    fitting_positions,
    most_by_dollar,
    most_crypto_by_dollar,
    most_limit,
    most_market_buy,
    most_option,
    option_price,
    order_state,
    required_id,
    session_open,
    settled_cash,
    step_price,
    stock_price,
    stock_round_trips_allowed,
    tradable_stock,
)
from tests.integration.final_gate.spread_prices import (
    PriceKept,
    SpreadTicks,
    adverse_spread_quote,
    most_spread,
    price_kept,
    spread_price,
    spread_quote,
    ticked_spread_price,
)

pytestmark = pytest.mark.unit

D = Decimal


def schedule(below: str | None, above: str | None, cutoff: str | None) -> OptionTickSchedule:
    return build(
        OptionTickSchedule, {"below_tick": below, "above_tick": above, "cutoff_price": cutoff}
    )


def test_refusal_words_are_the_plans() -> None:
    assert NO_QUOTE == "no quote"
    assert TOO_NEAR == "too near the market"
    assert D(50) == TRAIL_PERCENT
    assert str(STOCK_QUANTITY_STEP) == "0.000001"


# far_enough: at most half the bid below, at least one and a half times the ask above.


@pytest.mark.parametrize(
    ("side", "price", "quote", "expected"),
    [
        pytest.param(PriceSide.BELOW, "0.50", Quote(D("1.00"), None), None, id="below-boundary"),
        pytest.param(
            PriceSide.BELOW, "0.51", Quote(D("1.00"), D("1.02")), TOO_NEAR, id="below-one-tick"
        ),
        pytest.param(
            PriceSide.BELOW, "0.1900", Quote(D("0.3800"), None), None, id="below-boundary-4-places"
        ),
        pytest.param(
            PriceSide.BELOW, "0.1901", Quote(D("0.3800"), None), TOO_NEAR, id="below-4-places-tick"
        ),
        pytest.param(PriceSide.BELOW, "0.25", Quote(D("1.00"), None), None, id="below-far"),
        pytest.param(PriceSide.ABOVE, "1.50", Quote(None, D("1.00")), None, id="above-boundary"),
        pytest.param(
            PriceSide.ABOVE, "1.49", Quote(D("0.98"), D("1.00")), TOO_NEAR, id="above-one-tick"
        ),
        pytest.param(PriceSide.ABOVE, "3.00", Quote(None, D("1.00")), None, id="above-far"),
        pytest.param(PriceSide.BELOW, "0.10", Quote(None, D("1.00")), NO_QUOTE, id="below-no-bid"),
        pytest.param(PriceSide.ABOVE, "9.00", Quote(D("1.00"), None), NO_QUOTE, id="above-no-ask"),
        pytest.param(PriceSide.BELOW, "0.10", Quote(None, None), NO_QUOTE, id="below-no-quote"),
        pytest.param(PriceSide.ABOVE, "9.00", Quote(None, None), NO_QUOTE, id="above-no-quote"),
    ],
)
def test_far_enough_at_each_sides_boundary(
    side: PriceSide, price: str, quote: Quote, expected: str | None
) -> None:
    assert far_enough(side, D(price), quote) == expected


@pytest.mark.parametrize(
    ("side", "quote", "tick", "expected"),
    [
        pytest.param(PriceSide.BELOW, Quote(D("0.7777"), None), None, "0.3888", id="below-1-4dp"),
        pytest.param(PriceSide.BELOW, Quote(D("3.33"), None), None, "1.66", id="above-1-2dp"),
        pytest.param(
            PriceSide.BELOW, Quote(D("3.33"), None), D("0.05"), "1.65", id="below-on-tick"
        ),
        pytest.param(PriceSide.ABOVE, Quote(None, D("0.5555")), None, "0.8333", id="up-4dp"),
        pytest.param(PriceSide.ABOVE, Quote(None, D("2.01")), None, "3.02", id="up-2dp"),
        pytest.param(PriceSide.ABOVE, Quote(None, D("2.01")), D("0.05"), "3.05", id="up-on-tick"),
        pytest.param(PriceSide.ABOVE, Quote(None, D("0.66665")), None, "1.00", id="up-crosses-1"),
    ],
)
def test_stock_price_is_far_and_on_its_increment(
    side: PriceSide, quote: Quote, tick: Decimal | None, expected: str
) -> None:
    price = stock_price(side, quote, tick)

    assert str(price) == expected
    assert isinstance(price, Decimal)
    assert far_enough(side, price, quote) is None


@pytest.mark.parametrize(
    ("side", "quote", "expected"),
    [
        pytest.param(PriceSide.BELOW, Quote(D("0.0001"), None), TOO_NEAR, id="shaped-to-zero"),
        pytest.param(PriceSide.BELOW, Quote(D("0"), D("1.00")), TOO_NEAR, id="zero-bid"),
        pytest.param(PriceSide.ABOVE, Quote(D("1.00"), D("0")), TOO_NEAR, id="zero-ask"),
        pytest.param(PriceSide.BELOW, Quote(None, D("1.00")), NO_QUOTE, id="no-bid"),
        pytest.param(PriceSide.ABOVE, Quote(D("1.00"), None), NO_QUOTE, id="no-ask"),
    ],
)
def test_stock_price_refuses_zero_and_a_missing_quote(
    side: PriceSide, quote: Quote, expected: str
) -> None:
    assert stock_price(side, quote, None) == expected


@pytest.mark.parametrize(
    ("bid", "ticks", "expected"),
    [
        pytest.param("0.37", schedule("0.01", "0.05", "3.00"), "0.18", id="below-cutoff"),
        pytest.param("0.37", schedule("0.05", "0.10", "3.00"), "0.15", id="below-cutoff-nickel"),
        pytest.param("8.38", schedule("0.01", "0.05", "3.00"), "4.15", id="above-cutoff"),
        pytest.param("0.30", schedule("0.05", "0.05", None), "0.15", id="no-cutoff-equal"),
    ],
)
def test_option_price_is_half_the_bid_floored_to_its_tick(
    bid: str, ticks: OptionTickSchedule, expected: str
) -> None:
    quote = Quote(D(bid), None)

    price = option_price(PriceSide.BELOW, quote, ticks)

    assert str(price) == expected
    assert isinstance(price, Decimal)
    assert far_enough(PriceSide.BELOW, price, quote) is None


@pytest.mark.parametrize(
    ("bid", "ticks", "expected"),
    [
        pytest.param("0.09", schedule("0.05", "0.10", "3.00"), TOO_NEAR, id="half-below-tick"),
        pytest.param("0", schedule("0.01", "0.05", "3.00"), TOO_NEAR, id="zero-bid"),
        pytest.param(None, schedule("0.01", "0.05", "3.00"), NO_QUOTE, id="no-bid"),
        pytest.param("0.37", None, NO_QUOTE, id="no-schedule"),
        pytest.param("0.37", schedule("0.01", "0.05", None), NO_QUOTE, id="no-tick-applies"),
    ],
)
def test_option_price_refuses_below_the_tick_and_without_a_bid_or_schedule(
    bid: str | None, ticks: OptionTickSchedule | None, expected: str
) -> None:
    quote = Quote(None if bid is None else D(bid), D("9.99"))

    assert option_price(PriceSide.BELOW, quote, ticks) == expected


@pytest.mark.parametrize(
    ("ask", "ticks", "expected"),
    [
        pytest.param("0.19", schedule("0.01", "0.05", "3.00"), "0.29", id="below-cutoff"),
        pytest.param("0.37", schedule("0.05", "0.10", "3.00"), "0.65", id="below-cutoff-nickel"),
        pytest.param("0.02", schedule("0.01", "0.05", "3.00"), "0.07", id="ticks-above-a-penny"),
        pytest.param(
            "2.006", schedule("0.05", "0.10", "3.03"), "3.10", id="ceiling-reaches-the-next-band"
        ),
    ],
)
def test_option_price_above_is_the_further_of_half_again_and_stop_ticks_above_the_ask(
    ask: str, ticks: OptionTickSchedule, expected: str
) -> None:
    quote = Quote(D("0.01"), D(ask))

    price = option_price(PriceSide.ABOVE, quote, ticks)

    assert str(price) == expected
    assert isinstance(price, Decimal)
    assert far_enough(PriceSide.ABOVE, price, quote) is None


@pytest.mark.parametrize(
    ("ask", "ticks"),
    [
        pytest.param(None, schedule("0.01", "0.05", "3.00"), id="no-ask"),
        pytest.param("0.19", None, id="no-schedule"),
        pytest.param("2.006", schedule("0.05", None, "3.03"), id="next-band-without-a-tick"),
    ],
)
def test_option_price_above_refuses_without_an_ask_or_a_tick_for_its_price(
    ask: str | None, ticks: OptionTickSchedule | None
) -> None:
    quote = Quote(D("0.12"), None if ask is None else D(ask))

    assert option_price(PriceSide.ABOVE, quote, ticks) == NO_QUOTE


@pytest.mark.parametrize(
    ("bought", "sold", "expected"),
    [
        pytest.param(
            Quote(D("0.12"), D("0.19")), Quote(D("0.03"), D("0.05")), Quote(D("0.07"), D("0.16")),
            id="both-sides",
        ),
        pytest.param(
            Quote(None, D("0.19")), Quote(D("0.03"), D("0.05")), Quote(None, D("0.16")),
            id="no-bought-bid",
        ),
        pytest.param(
            Quote(D("0.12"), D("0.19")), Quote(None, D("0.05")), Quote(D("0.07"), None),
            id="no-sold-bid",
        ),
    ],
)  # fmt: skip
def test_spread_quote_is_the_bought_legs_price_less_the_sold_legs_opposite_one(
    bought: Quote, sold: Quote, expected: Quote
) -> None:
    assert spread_quote(bought, sold) == expected


@pytest.mark.parametrize(
    ("bought", "sold", "expected"),
    [
        pytest.param(
            Quote(D("0.30"), D("0.32")), Quote(D("0.10"), D("0.12")), Quote(D("0.14"), D("0.18")),
            id="each-leg-by-its-width",
        ),
        pytest.param(
            Quote(D("0.20"), D("0.20")), Quote(D("0.17"), D("0.17")), Quote(D("0.01"), D("0.01")),
            id="a-locked-leg-by-the-floor",
        ),
        pytest.param(
            Quote(D("0.21"), D("0.20")), Quote(D("0.10"), D("0.12")), Quote(D("0.06"), D("0.07")),
            id="a-crossed-leg-by-the-floor",
        ),
        pytest.param(
            Quote(None, D("0.32")), Quote(D("0.10"), D("0.12")), Quote(None, None),
            id="no-bought-bid",
        ),
        pytest.param(
            Quote(D("0.30"), D("0.32")), Quote(D("0.10"), None), Quote(None, None),
            id="no-sold-ask",
        ),
    ],
)  # fmt: skip
def test_the_adverse_spread_quote_moves_each_leg_against_the_spread_by_its_width(
    bought: Quote, sold: Quote, expected: Quote
) -> None:
    assert adverse_spread_quote(bought, sold) == expected


@pytest.mark.parametrize(
    ("bid", "expected"),
    [
        pytest.param("0.07", "0.03", id="half-floored-to-the-cent"),
        pytest.param("0.50", "0.25", id="whole-cents"),
        pytest.param(None, NO_QUOTE, id="no-bid"),
        pytest.param("0", TOO_NEAR, id="no-debit"),
        pytest.param("-0.03", TOO_NEAR, id="a-credit"),
        pytest.param("0.01", TOO_NEAR, id="half-under-a-cent"),
    ],
)
def test_spread_price_is_half_the_spreads_bid_in_whole_cents(
    bid: str | None, expected: str
) -> None:
    quote = Quote(None if bid is None else D(bid), D("0.16"))

    price = spread_price(quote)

    assert str(price) == expected
    if isinstance(price, Decimal):
        assert far_enough(PriceSide.BELOW, price, quote) is None


@pytest.mark.parametrize(
    ("side", "quote", "step", "expected"),
    [
        pytest.param(PriceSide.BELOW, Quote(D("0.3333"), None), D("0.01"), "0.16", id="floored"),
        pytest.param(
            PriceSide.BELOW, Quote(D("64123.47"), None), D("0.01"), "32061.73", id="floored-wide"
        ),
        pytest.param(PriceSide.ABOVE, Quote(None, D("0.3333")), D("0.01"), "0.50", id="ceiled"),
        pytest.param(PriceSide.ABOVE, Quote(None, D("2.00")), D("0.25"), "3.00", id="on-step"),
    ],
)
def test_step_price_is_far_and_on_the_given_increment(
    side: PriceSide, quote: Quote, step: Decimal, expected: str
) -> None:
    price = step_price(side, quote, step)

    assert price == D(expected)
    assert isinstance(price, Decimal)
    assert far_enough(side, price, quote) is None


@pytest.mark.parametrize(
    ("side", "quote", "expected"),
    [
        pytest.param(PriceSide.BELOW, Quote(D("0.01"), None), TOO_NEAR, id="floored-to-zero"),
        pytest.param(PriceSide.BELOW, Quote(D("0"), None), TOO_NEAR, id="zero-bid"),
        pytest.param(PriceSide.ABOVE, Quote(None, D("0")), TOO_NEAR, id="zero-ask"),
        pytest.param(PriceSide.BELOW, Quote(None, D("1.00")), NO_QUOTE, id="no-bid"),
        pytest.param(PriceSide.ABOVE, Quote(D("1.00"), None), NO_QUOTE, id="no-ask"),
    ],
)
def test_step_price_refuses_zero_and_a_missing_quote(
    side: PriceSide, quote: Quote, expected: str
) -> None:
    assert step_price(side, quote, D("0.01")) == expected


def test_most_limit_is_price_times_quantity() -> None:
    assert most_limit(D("0.3800"), D("3")) == D("1.14")


def test_most_option_is_price_times_quantity_times_the_multiplier() -> None:
    assert most_option(D("0.35"), D("1"), D("100")) == D("35")
    assert most_option(D("0.35"), D("2"), D("10")) == D("7")


def test_most_option_without_a_multiplier_uses_one_hundred() -> None:
    assert most_option(D("0.35"), D("1"), None) == D("35")


def test_most_market_buy_is_the_collar_times_the_quantity() -> None:
    assert most_market_buy(D("0.38123"), D("2"), None) == D("0.7626")
    assert most_market_buy(D("10.01"), D("1"), D("0.05")) == D("10.05")


def test_most_by_dollar_adds_one_step_at_the_ask() -> None:
    assert most_by_dollar(D("1"), STOCK_QUANTITY_STEP, D("353.56")) == D("1.00035356")
    assert most_by_dollar(D("1"), D("0.00000001"), D("64000")) == D("1.00064")


def test_most_crypto_by_dollar_is_the_quantity_at_the_collared_ask() -> None:
    # $1 at 45704.24 is 0.00002188 in steps of 0.00000001; 45704.24 * 1.01 = 46161.2824,
    # rounded down to the cent; 0.00002188 * 46161.28 = 1.0100088064.
    assert most_crypto_by_dollar(D("1"), D("0.00000001"), D("45704.24"), D("0.01")) == D(
        "1.0100088064"
    )
    # $1 at 0.083196 is 12.02 in steps of 0.01; 0.083196 * 1.01 = 0.08402796, rounded down.
    assert most_crypto_by_dollar(D("1"), D("0.01"), D("0.083196"), D("0.000001")) == D("1.01000454")


def account(cash: str | None, unsettled: str | None) -> Account:
    return build(Account, {"cash": cash, "unsettled_funds": unsettled})


def test_settled_cash_is_cash_less_unsettled_funds() -> None:
    assert settled_cash(account("100.00", "64.99")) == D("35.01")


@pytest.mark.parametrize(("cash", "unsettled"), [(None, "1.00"), ("1.00", None), (None, None)])
def test_settled_cash_is_none_without_either_field(cash: str | None, unsettled: str | None) -> None:
    assert settled_cash(account(cash, unsettled)) is None


def test_covers_at_the_option_boundary() -> None:
    most = most_option(D("0.35"), D("1"), None)

    assert covers(most, D("35.00"))
    assert not covers(most, D("34.99"))
    assert not covers(most, None)


def day_trades(count: int | None) -> list[dict[str, object]] | None:
    return None if count is None else [{} for _ in range(count)]


def history(equity: int | None, option: int | None) -> DayTradeHistory:
    return build(
        DayTradeHistory,
        {"equity_day_trades": day_trades(equity), "option_day_trades": day_trades(option)},
    )


def test_day_trade_count_adds_equity_and_option_day_trades() -> None:
    assert day_trade_count(history(2, 1)) == 3
    assert day_trade_count(history(0, 0)) == 0


@pytest.mark.parametrize(("equity", "option"), [(None, 0), (0, None), (None, None)])
def test_day_trade_count_is_none_without_either_list(
    equity: int | None, option: int | None
) -> None:
    assert day_trade_count(history(equity, option)) is None


@pytest.mark.parametrize(("count", "allowed"), [(0, 2), (1, 2), (2, 1), (3, 0), (4, 0)])
def test_stock_round_trips_on_margin_keep_below_four(count: int, allowed: int) -> None:
    assert stock_round_trips_allowed("margin", count) == allowed


@pytest.mark.parametrize("count", [0, 1, 2, 3, 4])
def test_stock_round_trips_on_cash_are_both(count: int) -> None:
    assert stock_round_trips_allowed("cash", count) == 2


OPENS = datetime.datetime(2026, 11, 18, 14, 30, tzinfo=datetime.UTC)
CLOSES = datetime.datetime(2026, 11, 18, 21, 0, tzinfo=datetime.UTC)
EXTENDED_OPENS = datetime.datetime(2026, 11, 18, 13, 0, tzinfo=datetime.UTC)
EXTENDED_CLOSES = datetime.datetime(2026, 11, 19, 1, 0, tzinfo=datetime.UTC)
SECOND = datetime.timedelta(seconds=1)


def hours(*, is_open: bool | None = True, drop: str | None = None) -> MarketHours:
    fields: dict[str, object] = {
        "is_open": is_open,
        "opens_at": OPENS.isoformat(),
        "closes_at": CLOSES.isoformat(),
        "extended_opens_at": EXTENDED_OPENS.isoformat(),
        "extended_closes_at": EXTENDED_CLOSES.isoformat(),
    }
    if drop is not None:
        fields[drop] = None
    return build(MarketHours, fields)


@pytest.mark.parametrize(
    ("session", "at", "expected"),
    [
        pytest.param(Session.REGULAR, OPENS, True, id="regular-opens"),
        pytest.param(Session.REGULAR, OPENS - SECOND, False, id="regular-before"),
        pytest.param(Session.REGULAR, CLOSES - SECOND, True, id="regular-last-second"),
        pytest.param(Session.REGULAR, CLOSES, False, id="regular-closes"),
        pytest.param(Session.EXTENDED, EXTENDED_OPENS, True, id="extended-opens"),
        pytest.param(Session.EXTENDED, EXTENDED_OPENS - SECOND, False, id="extended-before"),
        pytest.param(Session.EXTENDED, OPENS, True, id="extended-in-regular"),
        pytest.param(Session.EXTENDED, EXTENDED_CLOSES - SECOND, True, id="extended-last-second"),
        pytest.param(Session.EXTENDED, EXTENDED_CLOSES, False, id="extended-closes"),
    ],
)
def test_session_open_at_each_bound(
    session: Session, at: datetime.datetime, expected: bool
) -> None:
    assert session_open(hours(), session, at.timestamp()) is expected


@pytest.mark.parametrize("is_open", [False, None])
@pytest.mark.parametrize("session", [Session.REGULAR, Session.EXTENDED])
def test_session_closed_when_the_market_doesnt_open(session: Session, is_open: bool | None) -> None:
    assert not session_open(hours(is_open=is_open), session, OPENS.timestamp())


@pytest.mark.parametrize(
    ("session", "drop"),
    [
        (Session.REGULAR, "opens_at"),
        (Session.REGULAR, "closes_at"),
        (Session.EXTENDED, "extended_opens_at"),
        (Session.EXTENDED, "extended_closes_at"),
    ],
)
def test_session_closed_with_a_bound_missing(session: Session, drop: str) -> None:
    assert not session_open(hours(drop=drop), session, OPENS.timestamp())


def test_session_closed_without_hours() -> None:
    assert not session_open(None, Session.REGULAR, OPENS.timestamp())
    assert not session_open(None, Session.EXTENDED, OPENS.timestamp())


def test_no_session_is_always_open() -> None:
    assert session_open(None, Session.NONE, OPENS.timestamp())
    assert session_open(hours(is_open=False), Session.NONE, CLOSES.timestamp())


def position(
    symbol: str | None, available: str | None, *, halted: bool | None = None
) -> StockPosition:
    return build(
        StockPosition,
        {"symbol": symbol, "shares_available_for_sells": available, "instrument_is_halted": halted},
    )


def instrument(tradability: str | None = "tradable") -> StockInstrument:
    return build(StockInstrument, {"symbol": "KEEP", "tradability": tradability})


def test_the_fitting_positions_pass_over_fractional_held_unnamed_and_halted_ones_in_order() -> None:
    first, later = position("KEEP", "1"), position("LATER", "9", halted=False)
    positions = [
        position("FRAC", "0.75"),
        position("HELD", "0"),
        position("NONE", None),
        position(None, "5"),
        position("HALT", "4", halted=True),
        first,
        later,
    ]

    assert list(fitting_positions(positions)) == [
        FittingPosition("KEEP", D("1")),
        FittingPosition("LATER", D("9")),
    ]


def test_no_position_fits_an_empty_or_fractional_listing() -> None:
    assert list(fitting_positions([position("FRAC", "0.999999"), position("HELD", "0")])) == []
    assert list(fitting_positions([])) == []


def test_a_tradable_instrument_takes_a_sell() -> None:
    found = instrument()

    assert tradable_stock(found) is found


@pytest.mark.parametrize(
    "found",
    [
        pytest.param(UnknownSymbol("KEEP"), id="unknown-symbol"),
        pytest.param(None, id="no-lookup"),
        pytest.param(instrument("untradable"), id="untradable"),
        pytest.param(instrument("position_closing_only"), id="position-closing-only"),
        pytest.param(instrument(None), id="no-tradability"),
    ],
)
def test_no_other_lookup_takes_a_sell(found: StockInstrument | UnknownSymbol | None) -> None:
    assert tradable_stock(found) is None


def lot(lot_id: str | None, available: str | None, *, selectable: bool | None = True) -> TaxLot:
    return build(
        TaxLot,
        {"open_lot_id": lot_id, "quantity_available": available, "is_selectable": selectable},
    )


def test_fitting_lot_skips_lots_that_dont_fit() -> None:
    lots = [
        lot("lot-not-selectable", "1", selectable=False),
        lot("lot-selectable-unknown", "1", selectable=None),
        lot(None, "1"),
        lot("lot-too-big", "3.5"),
        lot("lot-empty", "0"),
        lot("lot-no-quantity", None),
        lot("lot-fits", "2"),
        lot("lot-later", "1"),
    ]

    assert fitting_lot(lots, D("3")) == {"open_lot_id": "lot-fits", "quantity": D("2")}


def test_fitting_lot_at_exactly_the_available_shares() -> None:
    exact = lot("lot-exact", "3")

    assert fitting_lot([exact], D("3")) == {"open_lot_id": "lot-exact", "quantity": D("3")}


def test_fitting_lot_passes_over_a_fractional_lot_for_a_whole_one_after_it() -> None:
    lots = [
        lot("lot-fractional", "0.91387200"),
        lot("lot-mixed", "1.5"),
        lot("lot-whole", "1.00000000"),
    ]

    assert fitting_lot(lots, D("3")) == {"open_lot_id": "lot-whole", "quantity": D("1")}


def test_fitting_lot_of_fractional_lots_only_is_none() -> None:
    assert fitting_lot([lot("lot-fractional", "0.91387200")], D("1.91387200")) is None


def test_fitting_lot_none_fits() -> None:
    assert fitting_lot([lot("lot-too-big", "3.000001")], D("3")) is None
    assert fitting_lot([], D("3")) is None


@pytest.mark.parametrize(
    ("state", "filled", "expected"),
    [
        ("filled", "1", OrderState.FILLED),
        ("filled", None, OrderState.FILLED),
        ("partially_filled", "0.5", OrderState.PARTLY_FILLED),
        ("confirmed", "0.000001", OrderState.PARTLY_FILLED),
        ("cancelled", "0.5", OrderState.PARTLY_FILLED),
        ("cancelled", "0", OrderState.CANCELLED),
        ("cancelled", None, OrderState.CANCELLED),
        ("canceled", None, OrderState.CANCELLED),
        ("rejected", None, OrderState.REJECTED),
        ("failed", "0", OrderState.FAILED),
        ("queued", "0", OrderState.OPEN),
        ("unconfirmed", None, OrderState.OPEN),
        ("confirmed", None, OrderState.OPEN),
        (None, None, OrderState.OPEN),
    ],
)
def test_order_state_kinds(state: str | None, filled: str | None, expected: OrderState) -> None:
    assert order_state(state, None if filled is None else D(filled)) is expected


@pytest.mark.parametrize(
    ("status", "refused"),
    [
        pytest.param(302, False, id="a-redirect-left-unfollowed"),
        pytest.param(400, True, id="400"),
        pytest.param(404, True, id="404"),
        pytest.param(408, False, id="408"),
        pytest.param(409, False, id="409"),
        pytest.param(499, True, id="499"),
        pytest.param(500, False, id="500"),
    ],
)
def test_only_a_4xx_but_408_and_409_shows_a_write_changed_nothing(
    status: int, refused: bool
) -> None:
    # The library raises RequestRefusedError for any status outside 2xx, a 3xx included
    exc = RequestRefusedError(
        method="POST", url="https://api.robinhood.com/orders/", status=status, body=""
    )

    assert is_refusal(exc) is refused
    assert sent_nothing(exc) is refused


@pytest.mark.parametrize("missing", [None, ""])
def test_an_order_id_the_run_checked_must_be_there(missing: str | None) -> None:
    # A missing id would leave nothing to cancel by: the run stops on the tool's own error
    with pytest.raises(RuntimeError, match="order id"):
        required_id(missing)


@pytest.mark.parametrize(
    ("placed", "reread", "expected"),
    [
        pytest.param("0.25", "0.25", PriceKept.YES, id="both-show-the-price-sent"),
        pytest.param("0.250", "0.25", PriceKept.YES, id="compared-as-numbers"),
        pytest.param("0.25", "0.20", PriceKept.NO, id="the-re-read-differs"),
        pytest.param("0.20", "0.25", PriceKept.NO, id="the-placement-differs"),
        pytest.param(None, "0.25", PriceKept.UNKNOWN, id="no-placement-price"),
        pytest.param("0.25", None, PriceKept.UNKNOWN, id="no-re-read-price"),
        pytest.param("0.20", None, PriceKept.UNKNOWN, id="a-differing-price-and-none"),
    ],
)
def test_price_kept_needs_both_answers_to_show_the_price_sent(
    placed: str | None, reread: str | None, expected: PriceKept
) -> None:
    def price(text: str | None) -> Decimal | None:
        return None if text is None else D(text)

    assert price_kept(D("0.25"), price(placed), price(reread)) is expected


def leg(below: str, above: str, multiplier: str | None) -> OptionInstrument:
    return build(
        OptionInstrument,
        {
            "min_ticks": {"below_tick": below, "above_tick": above, "cutoff_price": "3.00"},
            "trade_value_multiplier": multiplier,
        },
    )


@pytest.mark.parametrize(
    ("price", "bought", "sold", "expected"),
    [
        # Off the legs' ten cents above $3.00: Robinhood may re-price it up to $3.10
        pytest.param(
            "3.05", leg("0.05", "0.10", "100"), leg("0.05", "0.10", "100"), "310", id="up"
        ),
        pytest.param("0.25", leg("0.05", "0.10", "100"), leg("0.05", "0.10", "100"), "25", id="on"),
        # The larger multiplier of the two legs counts
        pytest.param(
            "0.25", leg("0.05", "0.10", "100"), leg("0.05", "0.10", "101"), "25.25", id="sold"
        ),
        # A leg with no multiplier counts as 100
        pytest.param(
            "3.05", leg("0.05", "0.10", "100"), leg("0.05", "0.10", None), "310", id="default"
        ),
    ],
)
def test_a_spreads_most_cost_is_at_its_held_price_and_its_legs_larger_multiplier(
    price: str, bought: OptionInstrument, sold: OptionInstrument, expected: str
) -> None:
    multileg = schedule("0.05", "0.05", "3.00")

    assert most_spread(D(price), bought, sold, multileg) == D(expected)


def test_a_spreads_most_cost_is_none_where_a_schedule_gives_no_tick() -> None:
    # A re-price can't be counted there, so the cost isn't known
    bought = leg("0.05", "0.10", "100")

    assert most_spread(D("3.05"), bought, bought, None) is None


CENT = schedule("0.01", "0.01", "3.00")


@pytest.mark.parametrize(
    ("bid", "bought", "sold", "multileg", "expected"),
    [
        pytest.param("0.50", CENT, CENT, CENT, "0.25", id="every-schedule-ticks"),
        pytest.param("0.50", CENT, CENT, None, NO_QUOTE, id="no-multi-leg-schedule"),
        pytest.param("0.50", None, CENT, CENT, NO_QUOTE, id="no-bought-schedule"),
        pytest.param("0.50", CENT, schedule(None, None, None), CENT, NO_QUOTE, id="no-tick"),
        pytest.param(None, CENT, CENT, CENT, NO_QUOTE, id="no-bid"),
        pytest.param("0.01", CENT, CENT, CENT, TOO_NEAR, id="half-under-a-cent"),
    ],
)
def test_a_ticked_spread_price_is_spread_price_only_where_every_schedule_gives_a_tick(
    bid: str | None,
    bought: OptionTickSchedule | None,
    sold: OptionTickSchedule | None,
    multileg: OptionTickSchedule | None,
    expected: str,
) -> None:
    quote = Quote(None if bid is None else D(bid), D("0.60"))

    assert (
        str(ticked_spread_price(quote, SpreadTicks(bought=bought, sold=sold, multileg=multileg)))
        == expected
    )
