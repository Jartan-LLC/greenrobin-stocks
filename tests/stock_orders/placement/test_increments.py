"""Increments and exact arithmetic of stock placement.

The shaping and by-dollar properties are checked against oracles written with
``fractions.Fraction``, which no decimal context reaches: a parametrized grid of the
boundary values and a fixed-seed sample.
"""

import ast
import decimal
import inspect
import math
import random
from collections.abc import Callable
from decimal import ROUND_DOWN, Decimal, Inexact, InvalidOperation
from fractions import Fraction
from types import ModuleType

import pytest

from greenrobin_stocks._orders.increments import places
from greenrobin_stocks._stock_orders._placement import checks, increments
from greenrobin_stocks._stock_orders._placement.increments import (
    QUANTITY_PLACES,
    Rounding,
    band_places,
    dollar_quantity,
    on_band,
    on_tick,
    shape_price,
    trailing_buy_limit,
    trailing_stop,
    usable_tick,
)

pytestmark = pytest.mark.unit

DIRECTIONS: list[Rounding] = ["up", "down", "half_up"]


# places, band, tick


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0.38000", 2),
        ("0.37733", 5),
        ("1E+3", 0),
        ("1.0000", 0),
        ("12.500", 1),
        ("0.0001", 4),
        ("0", 0),
        ("0.000", 0),
        ("100", 0),
        ("1E-7", 7),
        ("-0.250", 2),
    ],
)
def test_places_count_the_value_not_the_written_zeros(text: str, expected: int) -> None:
    assert places(Decimal(text)) == expected


@pytest.mark.parametrize("text", ["NaN", "Infinity"])
def test_places_refuses_a_non_finite_value(text: str) -> None:
    with pytest.raises(ValueError, match="must be finite"):
        places(Decimal(text))


@pytest.mark.parametrize(
    ("text", "expected"),
    [("0", 4), ("0.9999", 4), ("0.99999999", 4), ("1", 2), ("1.0000", 2), ("353.56", 2)],
)
def test_the_band_is_4_places_below_one_dollar_and_2_from_one_up(text: str, expected: int) -> None:
    assert band_places(Decimal(text)) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [("0.3773", True), ("0.37733", False), ("1.0000", True), ("1.001", False), ("12.500", True)],
)
def test_on_band(text: str, expected: bool) -> None:
    assert on_band(Decimal(text)) is expected


@pytest.mark.parametrize(
    ("value", "tick", "expected"),
    [
        ("10.05", "0.05", True),
        ("10.07", "0.05", False),
        ("0.38", "0.01", True),
        ("0.3801", "0.01", False),
        ("0.3801", "0.0001", True),
        ("123456789.25", "0.25", True),
    ],
)
def test_on_tick_is_an_exact_remainder(value: str, tick: str, expected: bool) -> None:
    assert on_tick(Decimal(value), Decimal(tick)) is expected


@pytest.mark.parametrize(
    ("tick", "expected"),
    [
        ("0.01", True),
        ("0.0001", True),
        ("0", False),
        ("-0", False),
        ("-0.05", False),
        ("NaN", False),
        ("Infinity", False),
        ("-Infinity", False),
    ],
)
def test_usable_tick_is_finite_and_greater_than_zero(tick: str, expected: bool) -> None:
    assert usable_tick(Decimal(tick)) is expected


@pytest.mark.parametrize("tick", ["0", "-0.05", "NaN"])
def test_a_tick_that_isnt_positive_raises_rather_than_passing(tick: str) -> None:
    with pytest.raises(ValueError, match="tick must be"):
        on_tick(Decimal("10.05"), Decimal(tick))
    with pytest.raises(ValueError, match="tick must be"):
        shape_price(Decimal("10.05"), "up", tick=Decimal(tick))


def test_the_quantity_step_is_6_places() -> None:
    assert QUANTITY_PLACES == 6


# shape_price: worked values


@pytest.mark.parametrize(
    ("value", "rounding", "tick", "written"),
    [
        # Collar, up.
        ("0.381234", "up", None, "0.3813"),
        ("10.005", "up", None, "10.01"),
        ("0.99995", "up", None, "1.00"),
        ("0.38", "up", None, "0.3800"),
        ("10.01", "up", "0.05", "10.05"),
        # Trailing stops, toward the market.
        ("0.19055", "up", None, "0.1906"),
        ("0.57165", "down", None, "0.5716"),
        # Quote fields, half up.
        ("0.381250", "half_up", None, "0.3813"),
        ("0.381249", "half_up", None, "0.3812"),
        # A negative unused quote side, on the below-$1 band.
        ("-0.12346", "half_up", None, "-0.1235"),
        ("-0.12346", "up", None, "-0.1234"),
        ("-0.12346", "down", None, "-0.1235"),
        # A tick finer and coarser than the band.
        ("1.23456", "up", "0.0001", "1.24"),
        ("0.3801", "up", "0.01", "0.3900"),
        # Boundaries.
        ("1", "up", None, "1.00"),
        ("1.0000", "down", None, "1.00"),
        ("0.99995", "half_up", None, "1.00"),
        ("0.99994", "half_up", None, "0.9999"),
        ("0.99995", "down", None, "0.9999"),
        ("1.001", "down", None, "1.00"),
        ("0", "up", None, "0.0000"),
    ],
)
def test_shape_price_on_the_worked_values(
    value: str, rounding: Rounding, tick: str | None, written: str
) -> None:
    result = shape_price(Decimal(value), rounding, tick=None if tick is None else Decimal(tick))
    assert str(result) == written


def test_a_down_shape_from_one_dollar_up_falls_to_the_largest_value_under_one() -> None:
    # Band 2 on this tick steps by 0.03, so nothing in [1, 1.01] passes; band 4 steps by
    # 0.0003, so the nearest passing value below is the largest multiple under 1.
    result = shape_price(Decimal("1.01"), "down", tick=Decimal("0.0003"))
    assert str(result) == "0.9999"


def test_the_trailing_stops_of_the_worked_example() -> None:
    last = Decimal("0.3811")
    sell = trailing_stop(last, Decimal(50), percentage=True, sell=True)
    buy = trailing_stop(last, Decimal(50), percentage=True, sell=False)
    assert sell == Decimal("0.19055")
    assert buy == Decimal("0.57165")
    assert str(shape_price(sell, "up")) == "0.1906"
    stop = shape_price(buy, "down")
    assert str(stop) == "0.5716"
    assert str(trailing_buy_limit(stop, tick=None)) == "0.6002"


def test_an_amount_trail_is_added_or_subtracted_exactly() -> None:
    last = Decimal("0.3811")
    assert trailing_stop(last, Decimal("0.0500"), percentage=False, sell=True) == Decimal("0.3311")
    assert trailing_stop(last, Decimal("0.0500"), percentage=False, sell=False) == Decimal("0.4311")


def test_a_trailing_sell_stop_can_reach_zero_or_below_unshaped() -> None:
    last = Decimal("0.3811")
    assert trailing_stop(last, Decimal(100), percentage=True, sell=True) == 0
    assert trailing_stop(last, Decimal("0.5"), percentage=False, sell=True) < 0


def test_the_trailing_buy_limit_lands_on_the_tick() -> None:
    assert str(trailing_buy_limit(Decimal("10.00"), tick=Decimal("0.25"))) == "10.50"
    assert str(trailing_buy_limit(Decimal("10.01"), tick=Decimal("0.25"))) == "10.75"


# dollar_quantity


@pytest.mark.parametrize(
    ("amount", "price", "written"),
    [
        ("1", "353.56", "0.002829"),
        ("10", "2.50", "4.000000"),
        ("1", "0.3812", "2.623295"),
        ("1", "353.55", "0.002829"),
        ("1.00", "1", "1.000000"),
    ],
)
def test_dollar_quantity_on_the_worked_values(amount: str, price: str, written: str) -> None:
    assert str(dollar_quantity(Decimal(amount), Decimal(price))) == written


@pytest.mark.parametrize("price", ["0", "0.00", "-1"])
def test_dollar_quantity_refuses_a_price_that_isnt_positive(price: str) -> None:
    with pytest.raises(ValueError, match="price must be greater than zero"):
        dollar_quantity(Decimal(1), Decimal(price))


# Properties against Fraction oracles

GRID_VALUES = [
    "0",
    "0.0001",
    "0.00005",
    "0.005",
    "0.3773",
    "0.381234",
    "0.381250",
    "0.381249",
    "0.9999",
    "0.99994",
    "0.99995",
    "0.999999",
    "1",
    "1.0000",
    "1.001",
    "1.005",
    "1.01",
    "1.23456",
    "10.005",
    "10.01",
    "10.07",
    "353.565",
    "12345.6789",
]
TICKS: list[str | None] = [None, "0.0001", "0.01", "0.05", "0.0003", "0.03", "0.25", "1"]


def _sample_values() -> list[str]:
    rng = random.Random(80)  # noqa: S311 -- a seeded test sample, not a secret
    values: list[str] = []
    for _ in range(300):
        exponent = rng.randint(-8, 0)
        integer = rng.randint(0, 10 ** rng.randint(1, 7))
        values.append(str(Decimal(integer).scaleb(exponent)))
    values.extend(f"0.99{rng.randint(0, 999999):06d}" for _ in range(60))
    values.extend(f"1.00{rng.randint(0, 9999):04d}" for _ in range(40))
    return values


SHAPE_VALUES = GRID_VALUES + _sample_values()


def _lcm(first: Fraction, second: Fraction) -> Fraction:
    denominator = math.lcm(first.denominator, second.denominator)
    numerator = math.lcm(int(first * denominator), int(second * denominator))
    return Fraction(numerator, denominator)


def _passes(price: Fraction, tick: Fraction | None) -> bool:
    band = 10_000 if price < 1 else 100
    on_band_places = (price * band).denominator == 1
    return on_band_places and (tick is None or (price / tick).denominator == 1)


def _oracle(value: Fraction, rounding: Rounding, tick: Fraction | None) -> Fraction:
    # Every passing price is a multiple of this grid; walk it to the nearest passing one.
    grid = Fraction(1, 10_000) if tick is None else _lcm(Fraction(1, 10_000), tick)
    up = math.ceil(value / grid) * grid
    while not _passes(up, tick):
        up += grid
    down = math.floor(value / grid) * grid
    while down > 0 and not _passes(down, tick):
        down -= grid
    if rounding == "up":
        return up
    if rounding == "down":
        return down
    return up if up - value <= value - down else down


@pytest.mark.parametrize("tick", TICKS)
@pytest.mark.parametrize("rounding", DIRECTIONS)
def test_every_shaped_price_is_the_nearest_passing_value_in_its_direction(
    rounding: Rounding, tick: str | None
) -> None:
    tick_value = None if tick is None else Decimal(tick)
    tick_fraction = None if tick is None else Fraction(tick)
    for text in SHAPE_VALUES:
        value = Decimal(text)
        result = shape_price(value, rounding, tick=tick_value)
        expected = _oracle(Fraction(value), rounding, tick_fraction)
        assert Fraction(result) == expected, (text, rounding, tick)
        assert on_band(result), text
        assert result.as_tuple().exponent == -band_places(result), text
        if tick_value is not None:
            assert on_tick(result, tick_value), text
        if rounding == "up":
            assert result >= value
        elif rounding == "down":
            assert result <= value


def _sample_dollar_pairs() -> list[tuple[str, str]]:
    rng = random.Random(44)  # noqa: S311 -- a seeded test sample, not a secret
    pairs: list[tuple[str, str]] = []
    for _ in range(300):
        amount = Decimal(rng.randint(100, 100_000)).scaleb(-2)
        if rng.random() < 0.5:
            price = Decimal(rng.randint(1, 9999)).scaleb(-4)
        else:
            price = Decimal(rng.randint(100, 500_000)).scaleb(-2)
        pairs.append((str(amount), str(price)))
    return pairs


DOLLAR_PAIRS = [
    ("1", "353.56"),
    ("10", "2.50"),
    ("1", "0.3812"),
    ("1", "0.0001"),
    ("1000", "0.0001"),
    ("1", "5000.00"),
    *_sample_dollar_pairs(),
]


def test_every_dollar_quantity_is_never_under_the_amount_and_one_step_over_at_most() -> None:
    step = Fraction(1, 10**6)
    for amount_text, price_text in DOLLAR_PAIRS:
        amount, price = Fraction(amount_text), Fraction(price_text)
        result = dollar_quantity(Decimal(amount_text), Decimal(price_text))
        assert result.as_tuple().exponent == -6, (amount_text, price_text)
        quantity = Fraction(result)
        assert quantity * price >= amount, (amount_text, price_text)
        assert (quantity - step) * price < amount, (amount_text, price_text)


# The caller's decimal context

ContextCall = Callable[[], object]

CONTEXT_CALLS: list[tuple[str, ContextCall]] = [
    ("places", lambda: places(Decimal("0.38000"))),
    ("band_places", lambda: band_places(Decimal("0.99995"))),
    ("on_band", lambda: on_band(Decimal("0.37733"))),
    ("on_tick", lambda: on_tick(Decimal("123456789.25"), Decimal("0.05"))),
    ("shape_price up", lambda: shape_price(Decimal("0.381234"), "up")),
    ("shape_price crossing", lambda: shape_price(Decimal("0.99995"), "up")),
    ("shape_price tick", lambda: shape_price(Decimal("12345.01"), "up", tick=Decimal("0.05"))),
    ("shape_price half_up", lambda: shape_price(Decimal("0.381250"), "half_up")),
    ("shape_price down", lambda: shape_price(Decimal("1.01"), "down", tick=Decimal("0.0003"))),
    ("dollar_quantity", lambda: dollar_quantity(Decimal(1), Decimal("0.3812"))),
    ("dollar_quantity big", lambda: dollar_quantity(Decimal("1000.00"), Decimal("0.0001"))),
    (
        "trailing_stop",
        lambda: trailing_stop(Decimal("0.3811"), Decimal(50), percentage=True, sell=True),
    ),
    ("trailing_buy_limit", lambda: trailing_buy_limit(Decimal("0.5716"), tick=None)),
    ("check_positive", lambda: checks.check_positive("0.3800", "limit_price")),
    ("check_positive refused", lambda: checks.check_positive("-0.38", "limit_price")),
    (
        "check_quantity refused",
        lambda: checks.check_quantity(
            Decimal("1.1234567"), "quantity", kind="market", market_hours="regular_hours"
        ),
    ),
    (
        "check_prices refused",
        lambda: checks.check_prices({"limit_price": Decimal("0.37733")}),
    ),
    ("check_ticks refused", lambda: checks.check_ticks({"p": Decimal("10.07")}, Decimal("0.05"))),
    ("check_dollar_minimum", lambda: checks.check_dollar_minimum(Decimal("0.999"))),
    (
        "quantity_order",
        lambda: checks.quantity_order(
            "abcd",
            "1.123456",
            "buy",
            time_in_force="gtc",
            market_hours="regular_hours",
        ),
    ),
    (
        "dollar_order",
        lambda: checks.dollar_order(
            "abcd", "12.345", "buy", time_in_force="gfd", market_hours="regular_hours"
        ),
    ),
    (
        "trailing_order",
        lambda: checks.trailing_order(
            "abcd",
            "100",
            "sell",
            "12.3456789",
            trail_type="amount",
            time_in_force="gtc",
            market_hours="regular_hours",
        ),
    ),
]


def _outcome(call: ContextCall) -> tuple[str, str]:
    try:
        result = call()
    except Exception as error:
        return (type(error).__name__, str(error))
    return ("result", repr(result))


def _snapshot(context: decimal.Context) -> tuple[object, ...]:
    return (
        context.prec,
        context.rounding,
        context.Emin,
        context.Emax,
        context.capitals,
        context.clamp,
        dict(context.traps),
        dict(context.flags),
    )


@pytest.mark.parametrize(
    ("label", "call"), CONTEXT_CALLS, ids=[label for label, _ in CONTEXT_CALLS]
)
def test_results_and_refusals_ignore_and_keep_the_callers_context(
    label: str, call: ContextCall
) -> None:
    expected = _outcome(call)
    with decimal.localcontext() as caller:
        caller.prec = 3
        caller.rounding = ROUND_DOWN
        caller.traps[InvalidOperation] = False
        caller.traps[Inexact] = True
        caller.clear_flags()
        before = _snapshot(caller)
        assert _outcome(call) == expected, label
        assert _snapshot(caller) == before, label


# Sources


def _source_tree(module: ModuleType) -> ast.Module:
    return ast.parse(inspect.getsource(module))


@pytest.mark.parametrize("module", [checks, increments], ids=["checks", "increments"])
def test_neither_module_rounds_with_round_price_or_imports_3_4_16_orders(
    module: ModuleType,
) -> None:
    imported: set[str] = set()
    for node in ast.walk(_source_tree(module)):
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.add(node.module)
            imported.update(f"{node.module}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    assert not {name for name in imported if name.startswith("greenrobin_stocks.orders")}
    assert "round_price" not in inspect.getsource(module)


def test_increments_imports_nothing_of_the_sub_package() -> None:
    imported = {
        node.module
        for node in ast.walk(_source_tree(increments))
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }
    assert not {name for name in imported if name.startswith("greenrobin_stocks._stock_orders")}
    assert {name for name in imported if name.startswith("greenrobin_stocks")} == {
        "greenrobin_stocks._orders.increments"
    }
