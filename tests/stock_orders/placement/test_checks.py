"""Stage-1 checks of stock placement, and their messages."""

import re
from decimal import Decimal

import pytest

from greenrobin_stocks._market_data import normalize_symbol
from greenrobin_stocks._orders.choices import check_choice
from greenrobin_stocks._stock_orders._placement.checks import (
    SESSIONS,
    SIDES,
    TIMES_IN_FORCE,
    TRAIL_TYPES,
    OrderKind,
    Session,
    Side,
    caller_prices,
    check_dollar_cents,
    check_dollar_minimum,
    check_market_time_in_force,
    check_positive,
    check_prices,
    check_quantity,
    check_session,
    check_ticks,
    quantity_order,
)

pytestmark = pytest.mark.unit

NON_MARKET_KINDS: list[tuple[OrderKind, str]] = [
    ("limit", "limit"),
    ("stop_loss", "stop-loss"),
    ("stop_limit", "stop-limit"),
    ("trailing_stop", "trailing-stop"),
]
ALL_KINDS: list[OrderKind] = ["market", "limit", "stop_loss", "stop_limit", "trailing_stop"]
OUTSIDE_REGULAR: list[Session] = ["extended_hours", "all_day_hours"]
SESSION_WORDS = "orders outside regular hours take whole shares"


def _raises_exactly(kind: type[Exception], text: str) -> pytest.RaisesExc[Exception]:
    return pytest.raises(kind, match=f"^{re.escape(text)}$")


# The symbol: normalize_symbol, called by check_order itself


def test_a_symbol_is_trimmed_and_upper_cased() -> None:
    assert normalize_symbol(" aapl ") == "AAPL"


@pytest.mark.parametrize(("value", "type_name"), [(None, "NoneType"), (123, "int")])
def test_a_symbol_that_isnt_a_string_raises_type_error_naming_it(
    value: object, type_name: str
) -> None:
    with pytest.raises(TypeError) as caught:
        normalize_symbol(value)
    assert type(caught.value) is TypeError
    assert str(caught.value) == f"symbol must be a str, not {type_name}"


@pytest.mark.parametrize("value", ["", "  "])
def test_an_empty_symbol_raises_value_error_naming_it(value: str) -> None:
    with _raises_exactly(ValueError, "symbol must not be empty or blank") as caught:
        normalize_symbol(value)
    assert type(caught.value) is ValueError


# check_positive


@pytest.mark.parametrize("text", ["0.3800", "1", "10.000", "1E+3", "0.000001"])
def test_a_positive_number_is_returned_with_its_digits(text: str) -> None:
    result = check_positive(text, "limit_price")
    assert type(result) is Decimal
    assert str(result) == text


def test_an_int_and_a_decimal_are_accepted() -> None:
    assert str(check_positive(10, "quantity")) == "10"
    value = Decimal("0.38")
    assert check_positive(value, "quantity") == value


@pytest.mark.parametrize("value", [0.38, 10.0, True, None, [1]])
def test_a_refused_number_type_raises_the_numeric_rules_type_error(value: object) -> None:
    with pytest.raises(
        TypeError, match=r"^trail_amount must be a Decimal, a str or an int"
    ) as caught:
        check_positive(value, "trail_amount")
    assert type(caught.value) is TypeError


@pytest.mark.parametrize("value", ["abc", "NaN", "Infinity", Decimal("NaN"), Decimal("-Infinity")])
def test_a_non_finite_number_raises_the_numeric_rules_value_error(value: object) -> None:
    with pytest.raises(
        ValueError, match=r"^stop_price must be a finite decimal number, not "
    ) as caught:
        check_positive(value, "stop_price")
    assert type(caught.value) is ValueError


@pytest.mark.parametrize(
    ("value", "shown"),
    [(0, "0"), ("0.00", "0.00"), ("-1", "-1"), (Decimal("-0.38"), "-0.38"), ("-0", "-0")],
)
def test_zero_or_a_negative_number_is_refused_giving_the_value(value: object, shown: str) -> None:
    with _raises_exactly(
        ValueError, f"amount_in_dollars must be greater than zero, not {shown}"
    ) as caught:
        check_positive(value, "amount_in_dollars")
    assert type(caught.value) is ValueError


# check_choice

CHOICES: list[tuple[str, tuple[str, ...], str]] = [
    ("side", SIDES, "'buy', 'sell'"),
    ("time_in_force", TIMES_IN_FORCE, "'gtc', 'gfd'"),
    ("trail_type", TRAIL_TYPES, "'amount', 'percentage'"),
    ("market_hours", SESSIONS, "'regular_hours', 'extended_hours', 'all_day_hours'"),
]
REFUSED_CHOICES: list[object] = [
    "BUY",
    " buy",
    "short",
    "GTC",
    "day",
    "percent",
    "Amount",
    "extended",
    "24h",
]


@pytest.mark.parametrize(("name", "accepted", "listed"), CHOICES)
def test_every_member_of_a_choice_is_accepted_as_the_member(
    name: str, accepted: tuple[str, ...], listed: str
) -> None:
    for member in accepted:
        # A new string object, so the identity check below proves the member is returned.
        given = "".join(member)
        assert check_choice(given, name, accepted) is member


@pytest.mark.parametrize("value", REFUSED_CHOICES)
@pytest.mark.parametrize(("name", "accepted", "listed"), CHOICES)
def test_any_other_choice_value_is_refused_listing_the_accepted_ones(
    name: str, accepted: tuple[str, ...], listed: str, value: object
) -> None:
    with _raises_exactly(ValueError, f"{name} must be one of {listed}, not {value!r}") as caught:
        check_choice(value, name, accepted)
    assert type(caught.value) is ValueError


@pytest.mark.parametrize(("value", "type_name"), [(None, "NoneType"), (1, "int"), (True, "bool")])
@pytest.mark.parametrize(("name", "accepted", "listed"), CHOICES)
def test_a_choice_that_isnt_a_str_raises_type_error_naming_its_type(
    name: str, accepted: tuple[str, ...], listed: str, value: object, type_name: str
) -> None:
    with _raises_exactly(TypeError, f"{name} must be a str, not {type_name}") as caught:
        check_choice(value, name, accepted)
    assert type(caught.value) is TypeError


def test_a_str_subclass_cant_pass_a_choice_by_its_own_equality() -> None:
    class Equal(str):
        __slots__ = ()

        def __eq__(self, other: object) -> bool:
            return True

        __hash__ = str.__hash__

    with pytest.raises(ValueError, match=r"^side must be one of"):
        check_choice(Equal("short"), "side", SIDES)


# check_quantity


@pytest.mark.parametrize("market_hours", SESSIONS)
@pytest.mark.parametrize("text", ["2.5", "0.1"])
@pytest.mark.parametrize(("kind", "words"), NON_MARKET_KINDS)
def test_a_fractional_quantity_on_a_non_market_kind_is_refused(
    kind: OrderKind, words: str, text: str, market_hours: Session
) -> None:
    reason = f"a {words} order takes whole shares"
    if market_hours != "regular_hours":
        reason += f", and {SESSION_WORDS}"
    with _raises_exactly(
        ValueError, f"quantity must be a whole number of shares, not {text}: {reason}"
    ) as caught:
        check_quantity(Decimal(text), "quantity", kind=kind, market_hours=market_hours)
    assert type(caught.value) is ValueError


@pytest.mark.parametrize("market_hours", OUTSIDE_REGULAR)
def test_a_fractional_market_quantity_outside_regular_hours_is_refused(
    market_hours: Session,
) -> None:
    with _raises_exactly(
        ValueError, f"quantity must be a whole number of shares, not 0.5: {SESSION_WORDS}"
    ):
        check_quantity(Decimal("0.5"), "quantity", kind="market", market_hours=market_hours)


@pytest.mark.parametrize("market_hours", SESSIONS)
@pytest.mark.parametrize("kind", ALL_KINDS)
@pytest.mark.parametrize("text", ["10.000", "2.0", "1", "1E+3"])
def test_a_whole_valued_quantity_is_accepted_on_every_kind_and_session(
    text: str, kind: OrderKind, market_hours: Session
) -> None:
    check_quantity(Decimal(text), "quantity", kind=kind, market_hours=market_hours)


@pytest.mark.parametrize("text", ["0.000001", "1.123456", "0.5000000", "0.5"])
def test_a_regular_hours_market_quantity_takes_up_to_6_places(text: str) -> None:
    check_quantity(Decimal(text), "quantity", kind="market", market_hours="regular_hours")


@pytest.mark.parametrize("text", ["0.0000001", "1.1234567"])
def test_a_quantity_past_6_places_is_refused(text: str) -> None:
    with _raises_exactly(
        ValueError, f"quantity is {text}, but a quantity takes at most 6 decimal places"
    ):
        check_quantity(Decimal(text), "quantity", kind="market", market_hours="regular_hours")


def test_the_label_is_shown_verbatim() -> None:
    with _raises_exactly(
        ValueError,
        "lots[1].quantity must be a whole number of shares, not 0.5: a limit order takes "
        f"whole shares, and {SESSION_WORDS}",
    ):
        check_quantity(
            Decimal("0.5"), "lots[1].quantity", kind="limit", market_hours="extended_hours"
        )
    with _raises_exactly(
        ValueError, "lots[0].quantity is 0.0000001, but a quantity takes at most 6 decimal places"
    ):
        check_quantity(
            Decimal("1E-7"), "lots[0].quantity", kind="market", market_hours="regular_hours"
        )


# check_prices

BELOW = "prices below $1 take at most 4 decimal places"
FROM_ONE = "prices from $1 up take at most 2 decimal places"


@pytest.mark.parametrize(
    "text",
    ["0.3773", "0.0001", "0.005", "0.9999", "1", "1.00", "353.56", "0.38000", "12.500", "1.0000"],
)
def test_a_price_on_its_band_passes(text: str) -> None:
    check_prices({"limit_price": Decimal(text)})


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("0.37733", BELOW),
        ("0.00005", BELOW),
        ("0.99995", BELOW),
        ("1.001", FROM_ONE),
        ("353.565", FROM_ONE),
    ],
)
def test_a_price_off_its_band_is_refused_naming_it(text: str, words: str) -> None:
    with _raises_exactly(ValueError, f"stop_price is {text}, but {words}") as caught:
        check_prices({"stop_price": Decimal(text)})
    assert type(caught.value) is ValueError


def test_each_price_is_checked_in_its_own_band() -> None:
    check_prices({"limit_price": Decimal("1.05"), "stop_price": Decimal("0.9999")})
    with _raises_exactly(ValueError, f"stop_price is 1.005, but {FROM_ONE}"):
        check_prices({"limit_price": Decimal("0.9999"), "stop_price": Decimal("1.005")})


def test_every_failing_price_is_named_in_one_refusal_in_mapping_order() -> None:
    with _raises_exactly(
        ValueError, f"limit_price is 1.001, but {FROM_ONE}; stop_price is 0.37733, but {BELOW}"
    ):
        check_prices({"limit_price": Decimal("1.001"), "stop_price": Decimal("0.37733")})


def test_no_price_passes() -> None:
    check_prices({})


# check_ticks


def test_a_price_on_the_tick_passes() -> None:
    check_ticks({"limit_price": Decimal("10.05")}, Decimal("0.05"))
    check_ticks({"limit_price": Decimal("0.38")}, Decimal("0.01"))


@pytest.mark.parametrize(("price", "tick"), [("10.07", "0.05"), ("0.3801", "0.01")])
def test_a_price_off_the_tick_is_refused_naming_it_and_the_tick(price: str, tick: str) -> None:
    with _raises_exactly(
        ValueError, f"limit_price is {price}, not a multiple of the instrument's tick {tick}"
    ) as caught:
        check_ticks({"limit_price": Decimal(price)}, Decimal(tick))
    assert type(caught.value) is ValueError


def test_every_price_off_the_tick_is_named_in_one_refusal() -> None:
    with _raises_exactly(
        ValueError,
        "limit_price is 10.07, not a multiple of the instrument's tick 0.05; "
        "stop_price is 10.01, not a multiple of the instrument's tick 0.05",
    ):
        check_ticks(
            {"limit_price": Decimal("10.07"), "stop_price": Decimal("10.01")}, Decimal("0.05")
        )


def test_caller_prices_lists_the_limit_then_the_stop_price_given() -> None:
    spec = quantity_order(
        "abcd",
        "1",
        "buy",
        stop_price="0.40",
        limit_price="0.38",
        time_in_force="gtc",
        market_hours="regular_hours",
    )
    assert list(caller_prices(spec).items()) == [
        ("limit_price", Decimal("0.38")),
        ("stop_price", Decimal("0.40")),
    ]
    market = quantity_order("abcd", "1", "buy", time_in_force="gfd", market_hours="regular_hours")
    assert caller_prices(market) == {}


# check_dollar_minimum


@pytest.mark.parametrize("text", ["1", "1.00", "1000"])
def test_an_amount_of_at_least_one_dollar_passes(text: str) -> None:
    check_dollar_minimum(Decimal(text))


@pytest.mark.parametrize("text", ["0.99", "0.5", "0.999999"])
def test_an_amount_under_one_dollar_is_refused(text: str) -> None:
    with _raises_exactly(
        ValueError, f"amount_in_dollars must be at least $1, not {text}"
    ) as caught:
        check_dollar_minimum(Decimal(text))
    assert type(caught.value) is ValueError


# check_dollar_cents


@pytest.mark.parametrize("text", ["1", "1.5", "1.25", "1.2500", "1E+3"])
def test_an_amount_in_whole_cents_passes(text: str) -> None:
    check_dollar_cents(Decimal(text))


@pytest.mark.parametrize("text", ["1.005", "1.251", "1.000001"])
def test_an_amount_past_whole_cents_is_refused(text: str) -> None:
    with _raises_exactly(
        ValueError,
        f"amount_in_dollars is {text}, but a dollar amount takes at most 2 decimal places",
    ) as caught:
        check_dollar_cents(Decimal(text))
    assert type(caught.value) is ValueError


# check_market_time_in_force


@pytest.mark.parametrize("side", SIDES)
def test_gtc_on_a_market_order_is_refused(side: Side) -> None:
    with _raises_exactly(
        ValueError,
        f"time_in_force 'gtc' is refused for a market {side}, which takes 'gfd': "
        'pass time_in_force="gfd"',
    ) as caught:
        check_market_time_in_force("gtc", kind="market", side=side)
    assert type(caught.value) is ValueError


@pytest.mark.parametrize("kind", ALL_KINDS)
@pytest.mark.parametrize("side", SIDES)
def test_every_other_time_in_force_kind_and_side_passes(kind: OrderKind, side: Side) -> None:
    check_market_time_in_force("gfd", kind=kind, side=side)
    if kind != "market":
        check_market_time_in_force("gtc", kind=kind, side=side)


# check_session


@pytest.mark.parametrize("market_hours", OUTSIDE_REGULAR)
@pytest.mark.parametrize("kind", ["market", "stop_loss", "stop_limit", "trailing_stop"])
def test_a_non_limit_kind_outside_regular_hours_is_refused(
    kind: OrderKind, market_hours: Session
) -> None:
    with _raises_exactly(
        ValueError,
        f"market_hours is {market_hours!r}, but this library sends only limit orders outside regular hours",
    ) as caught:
        check_session(market_hours, kind=kind)
    assert type(caught.value) is ValueError


@pytest.mark.parametrize("market_hours", SESSIONS)
def test_a_limit_order_trades_in_every_session(market_hours: Session) -> None:
    check_session(market_hours, kind="limit")


@pytest.mark.parametrize("kind", ALL_KINDS)
def test_every_kind_trades_in_regular_hours(kind: OrderKind) -> None:
    check_session("regular_hours", kind=kind)
