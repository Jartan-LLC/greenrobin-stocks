"""Stage 1 of a tax-lot sell, pure: the lot list, the check order, the exact total, the lot fields.

The rules without a client: the check order, the total and the lot fields. Every case calls
the builder directly, so a regression here fails without the harness.
"""

import random
from collections import deque
from collections.abc import Iterator
from decimal import Decimal, DefaultContext, Inexact, localcontext
from fractions import Fraction
from types import MappingProxyType

import pytest

from greenrobin_stocks._stock_orders._placement import LimitSpec, MarketSpec
from greenrobin_stocks._stock_orders._tax_lots.lots import (
    TaxLotSale,
    exact_total,
    lot_fields,
    tax_lot_sale,
)
from tests.stock_orders.tax_lots.support import LOT_A, LOT_B, LOTS, SYMBOL, WHOLE_LOTS

pytestmark = pytest.mark.unit

KEYS = "'open_lot_id' and 'quantity'"


def sale(lots: object = LOTS, **options: object) -> TaxLotSale:
    """``tax_lot_sale`` with the method's defaults, ``options`` replacing some."""
    arguments: dict[str, object] = {
        "limit_price": None,
        "time_in_force": "gfd",
        "market_hours": "regular_hours",
        **options,
    }
    symbol = arguments.pop("symbol", SYMBOL)
    return tax_lot_sale(symbol, lots, **arguments)  # pyright: ignore[reportArgumentType] -- options may be refused input


def lot(quantity: object, lot_id: object = LOT_A) -> dict[str, object]:
    return {"open_lot_id": lot_id, "quantity": quantity}


def generated() -> Iterator[dict[str, object]]:
    yield lot("1")


# The list's form


@pytest.mark.parametrize(
    ("lots", "type_name"),
    [
        (lot("1"), "dict"),
        ("lot-0a1b2c3d", "str"),
        (None, "NoneType"),
        (generated(), "generator"),
        ({lot("1")["open_lot_id"]}, "set"),
        (b"lot-0a1b2c3d", "bytes"),
        (bytearray(b"lot-0a1b2c3d"), "bytearray"),
    ],
    ids=["mapping", "str", "None", "generator", "set", "bytes", "bytearray"],
)
def test_lots_that_isnt_a_sequence_of_mappings_raises_type_error_naming_lots(
    lots: object, type_name: str
):
    with pytest.raises(TypeError) as raised:
        sale(lots)

    assert str(raised.value) == f"lots must be a sequence of mappings, not {type_name}"


@pytest.mark.parametrize(("entry", "type_name"), [("lot", "str"), (None, "NoneType"), (3, "int")])
def test_an_entry_that_isnt_a_mapping_raises_type_error_naming_its_position(
    entry: object, type_name: str
):
    with pytest.raises(TypeError) as raised:
        sale([lot("1"), entry])

    assert str(raised.value) == (f"lots[1] must be a mapping with the keys {KEYS}, not {type_name}")


@pytest.mark.parametrize("kind", [tuple, deque], ids=["tuple", "deque"])
def test_a_sequence_of_lots_and_a_mapping_that_isnt_a_dict_are_accepted(kind: type):
    checked = sale(kind([MappingProxyType(lot("1")), lot("2", LOT_B)]))

    assert checked.lots == ((LOT_A, Decimal(1)), (LOT_B, Decimal(2)))


# Emptiness and keys


def test_an_empty_list_raises_value_error():
    with pytest.raises(ValueError, match=r"^lots is empty") as raised:
        sale([])

    assert str(raised.value) == "lots is empty: pass at least one lot"


@pytest.mark.parametrize(
    ("entry", "parts"),
    [
        ({"quantity": "1"}, "missing 'open_lot_id'"),
        ({"open_lot_id": LOT_B}, "missing 'quantity'"),
        ({}, "missing 'open_lot_id'; missing 'quantity'"),
        ({"open_lot_id": LOT_B, "qty": "1"}, "missing 'quantity'; unknown key 'qty'"),
        (
            {"open_lot_id": LOT_B, "quantity": "1", "qty": "1", "price": "1"},
            "unknown key 'qty'; unknown key 'price'",
        ),
    ],
    ids=["no-id", "no-quantity", "neither", "qty", "two-extra"],
)
def test_an_entry_without_exactly_the_two_keys_names_its_position_and_each_key(
    entry: dict[str, object], parts: str
):
    with pytest.raises(ValueError, match=r"^lots\[1\]") as raised:
        sale([lot("1"), entry])

    assert str(raised.value) == f"lots[1] must have exactly the keys {KEYS}: {parts}"


# The ids


@pytest.mark.parametrize(("lot_id", "type_name"), [(None, "NoneType"), (123, "int")])
def test_an_id_that_isnt_a_str_raises_type_error(lot_id: object, type_name: str):
    with pytest.raises(TypeError) as raised:
        sale([lot("1"), lot("1", lot_id)])

    assert str(raised.value) == f'lots[1]["open_lot_id"] must be a str, not {type_name}'


@pytest.mark.parametrize("lot_id", ["", "  "])
def test_an_empty_id_raises_value_error(lot_id: str):
    with pytest.raises(ValueError, match=r"^lots\[1\]") as raised:
        sale([lot("1", LOT_B), lot("1", lot_id)])

    assert str(raised.value) == 'lots[1]["open_lot_id"] is empty after trimming'


def test_an_id_twice_names_every_position_of_it_and_not_the_id():
    lots = [lot("1"), lot("1", LOT_B), lot("2"), lot("3", LOT_B), lot("4")]

    with pytest.raises(ValueError, match=r"have the same open_lot_id") as raised:
        sale(lots)

    assert str(raised.value) == (
        "lots[0], lots[2], lots[4] have the same open_lot_id: each lot can appear once"
    )


def test_ids_are_kept_trimmed():
    checked = sale([lot("1", f" {LOT_A} "), lot("2", f"{LOT_B}\t")])

    assert checked.lots == ((LOT_A, Decimal(1)), (LOT_B, Decimal(2)))


def test_ids_are_compared_trimmed():
    with pytest.raises(ValueError, match=r"have the same open_lot_id") as raised:
        sale([lot("1", f" {LOT_A} "), lot("2")])

    assert str(raised.value) == (
        "lots[0], lots[1] have the same open_lot_id: each lot can appear once"
    )


# Each lot's quantity as a number


@pytest.mark.parametrize(
    ("quantity", "error", "says"),
    [
        (0.5, TypeError, "must be a Decimal, a str or an int, not float; to pass this number"),
        (True, TypeError, "must be a Decimal, a str or an int, not bool"),
        ("abc", ValueError, "must be a finite decimal number, not 'abc'"),
        ("NaN", ValueError, "must be a finite decimal number"),
        (0, ValueError, "must be greater than zero, not 0"),
        ("0.00", ValueError, "must be greater than zero, not 0.00"),
        ("-1", ValueError, "must be greater than zero, not -1"),
        ("0.0000001", ValueError, "is 0.0000001, but a quantity takes at most 6 decimal places"),
    ],
)
def test_a_refused_lot_quantity_names_lots_its_position_and_quantity(
    quantity: object, error: type[Exception], says: str
):
    with pytest.raises(error) as raised:
        sale([lot("1"), lot(quantity, LOT_B)])

    assert str(raised.value).startswith(f'lots[1]["quantity"] {says}')


# Whole shares on a limit sell or outside regular hours, per lot

KIND = "a limit order takes whole shares"
SESSION = "orders outside regular hours take whole shares"


@pytest.mark.parametrize(
    ("lots", "options", "reasons"),
    [
        ([lot("10"), lot("0.5", LOT_B)], {"limit_price": "0.3773"}, KIND),
        ([lot("0.5"), lot("0.5", LOT_B)], {"limit_price": "0.3773"}, KIND),
        ([lot("10"), lot("0.5", LOT_B)], {"market_hours": "extended_hours"}, SESSION),
        (
            [lot("10"), lot("0.5", LOT_B)],
            {"market_hours": "all_day_hours", "limit_price": "0.3773"},
            f"{KIND}, and {SESSION}",
        ),
    ],
    ids=["limit", "limit-whole-total", "extended-no-price", "all-day-limit"],
)
def test_a_fractional_lot_is_refused_naming_the_lot_even_with_a_whole_total(
    lots: list[dict[str, object]], options: dict[str, object], reasons: str
):
    with pytest.raises(ValueError, match=r"must be a whole number of shares") as raised:
        sale(lots, **options)

    index = 1 if lots[0]["quantity"] == "10" else 0
    assert str(raised.value) == (
        f'lots[{index}]["quantity"] must be a whole number of shares, not 0.5: {reasons}'
    )


def test_a_whole_quantity_written_with_decimals_is_whole():
    checked = sale([lot("3.000"), lot("2", LOT_B)], limit_price="0.3773")

    assert checked.lots == ((LOT_A, Decimal("3.000")), (LOT_B, Decimal(2)))


# The limit price, as order_sell_limit checks it


@pytest.mark.parametrize(
    ("price", "error", "says"),
    [
        (0.38, TypeError, "limit_price must be a Decimal, a str or an int, not float"),
        (True, TypeError, "limit_price must be a Decimal, a str or an int, not bool"),
        ("abc", ValueError, "limit_price must be a finite decimal number"),
        ("0", ValueError, "limit_price must be greater than zero, not 0"),
        ("-0.38", ValueError, "limit_price must be greater than zero, not -0.38"),
        (
            "0.37733",
            ValueError,
            "limit_price is 0.37733, but prices below $1 take at most 4 decimal places",
        ),
        ("1.001", ValueError, "limit_price is 1.001, but prices from $1 up take at most 2"),
    ],
)
def test_a_refused_limit_price_raises_as_a_limit_sell_does(
    price: object, error: type[Exception], says: str
):
    with pytest.raises(error) as raised:
        sale(WHOLE_LOTS, limit_price=price)

    assert str(raised.value).startswith(says)


# Time in force and sessions per branch

GTC_ON_MARKET_SELL = (
    "time_in_force 'gtc' is refused for a market sell, which takes 'gfd': "
    'pass time_in_force="gfd"'
)


def test_gtc_without_a_limit_price_is_refused_telling_the_caller_to_pass_gfd():
    with pytest.raises(ValueError, match=r"^time_in_force") as raised:
        sale(time_in_force="gtc")

    assert str(raised.value) == GTC_ON_MARKET_SELL


def test_gtc_with_a_limit_price_is_accepted():
    assert sale(WHOLE_LOTS, limit_price="0.3773", time_in_force="gtc").spec.time_in_force == "gtc"


@pytest.mark.parametrize("value", ["day", "GFD"])
def test_a_time_in_force_outside_gtc_and_gfd_is_refused_listing_them(value: object):
    with pytest.raises(ValueError, match=r"^time_in_force") as raised:
        sale(time_in_force=value)

    assert str(raised.value) == f"time_in_force must be one of 'gtc', 'gfd', not {value!r}"


@pytest.mark.parametrize("session", ["extended_hours", "all_day_hours"])
def test_a_session_without_a_limit_price_is_refused(session: str):
    with pytest.raises(ValueError, match=r"^market_hours") as raised:
        sale(WHOLE_LOTS, market_hours=session)

    assert str(raised.value) == (
        f"market_hours is {session!r}, but this library sends only limit orders outside regular hours"
    )


@pytest.mark.parametrize("value", ["night", "Regular_Hours"])
def test_a_market_hours_outside_the_three_sessions_is_refused_listing_them(value: object):
    with pytest.raises(ValueError, match=r"^market_hours") as raised:
        sale(WHOLE_LOTS, limit_price="0.3773", market_hours=value)

    assert str(raised.value) == (
        "market_hours must be one of 'regular_hours', 'extended_hours', 'all_day_hours', "
        f"not {value!r}"
    )


@pytest.mark.parametrize(
    ("argument", "value", "type_name"),
    [("time_in_force", None, "NoneType"), ("market_hours", 1, "int")],
)
def test_a_choice_that_isnt_a_str_raises_type_error_naming_its_type(
    argument: str, value: object, type_name: str
):
    with pytest.raises(TypeError, match=rf"^{argument}") as raised:
        sale(WHOLE_LOTS, limit_price="0.3773", **{argument: value})

    assert str(raised.value) == f"{argument} must be a str, not {type_name}"


# The symbol


@pytest.mark.parametrize(("symbol", "error"), [(123, TypeError), ("  ", ValueError)])
def test_a_refused_symbol_raises_naming_it(symbol: object, error: type[Exception]):
    with pytest.raises(error, match=r"^symbol"):
        sale(symbol=symbol)


# Placement's order, the lot list in the number step


@pytest.mark.parametrize(
    ("lots", "options", "error", "first"),
    [
        ([lot("1")], {"symbol": 123, "limit_price": "abc"}, TypeError, "symbol"),
        ("lots", {"limit_price": "abc"}, TypeError, "lots must be"),
        ([{"qty": "1"}], {"time_in_force": "day"}, ValueError, "lots[0] must have exactly"),
        ([lot("0"), lot("1")], {"limit_price": "abc"}, ValueError, 'lots[0]["quantity"] must be'),
        ([lot("1"), lot("2")], {"limit_price": "abc"}, ValueError, "lots[0], lots[1] have"),
        (
            [lot("1"), lot("2", LOT_B)],
            {"limit_price": "0", "time_in_force": "day"},
            ValueError,
            "limit_price must be greater",
        ),
        (
            [lot("0.5")],
            {"limit_price": "0.3773", "market_hours": "night"},
            ValueError,
            "market_hours must be one of",
        ),
        (
            [lot("0.5")],
            {"limit_price": "0.37733"},
            ValueError,
            'lots[0]["quantity"] must be a whole',
        ),
        (
            [lot("0.5")],
            {"market_hours": "extended_hours"},
            ValueError,
            'lots[0]["quantity"] must be a whole',
        ),
        (
            [lot("1")],
            {"time_in_force": "gtc", "market_hours": "extended_hours"},
            ValueError,
            "time_in_force 'gtc' is refused",
        ),
    ],
    ids=[
        "symbol-before-lots",
        "lots-before-price",
        "lot-keys-before-choice",
        "lot-quantity-before-price",
        "duplicate-before-price",
        "price-before-choice",
        "choice-before-whole-share",
        "whole-share-before-band",
        "whole-share-before-session",
        "market-sell-before-session",
    ],
)
def test_two_faults_raise_the_first_in_placements_order(
    lots: object, options: dict[str, object], error: type[Exception], first: str
):
    with pytest.raises(error) as raised:
        sale(lots, **options)

    assert str(raised.value).startswith(first)


# Placement's spec for the exact total, built here


def test_a_market_sale_builds_the_market_sells_spec_for_the_total():
    checked = sale(symbol=" ocgn ")

    assert checked.spec == MarketSpec(
        symbol="OCGN",
        side="sell",
        quantity=Decimal("10.5"),
        time_in_force="gfd",
        market_hours="regular_hours",
    )
    assert checked.lots == ((LOT_A, Decimal(10)), (LOT_B, Decimal("0.5")))


@pytest.mark.parametrize("session", ["regular_hours", "extended_hours", "all_day_hours"])
def test_a_limit_sale_builds_the_limit_sells_spec_for_the_total(session: str):
    checked = sale(WHOLE_LOTS, limit_price="0.3773", time_in_force="gtc", market_hours=session)

    assert checked.spec == LimitSpec(
        symbol="OCGN",
        side="sell",
        quantity=Decimal(15),
        limit_price=Decimal("0.3773"),
        time_in_force="gtc",
        market_hours=session,  # pyright: ignore[reportArgumentType] -- a parametrized str session
    )
    assert isinstance(checked.spec, LimitSpec)
    assert str(checked.spec.limit_price) == "0.3773"


# The exact total


@pytest.mark.parametrize(
    ("quantities", "total"),
    [
        (["2", "3.000"], "5.000"),
        (["10", "0.5"], "10.5"),
        (["0.000001", "999999999999"], "999999999999.000001"),
        (["1E+3", "2E+3"], "3E+3"),
        (["7"], "7"),
    ],
)
def test_the_total_is_the_exact_sum_written_with_the_smallest_exponent(
    quantities: list[str], total: str
):
    result = exact_total([Decimal(q) for q in quantities])

    assert str(result) == total


def test_a_sample_of_lot_lists_totals_exactly_with_the_smallest_exponent():
    generator = random.Random(73)  # noqa: S311 -- a seeded test sample, not a secret

    for _ in range(300):
        count = generator.randint(1, 25)
        quantities = [
            Decimal(f"{generator.randint(1, 10**12)}E{generator.randint(-6, 3)}")
            for _ in range(count)
        ]

        result = exact_total(quantities)

        assert Fraction(result) == sum(Fraction(q) for q in quantities)
        assert result.as_tuple().exponent == min(q.as_tuple().exponent for q in quantities)  # pyright: ignore[reportArgumentType] -- a finite value's exponent is an int


def test_the_total_reads_and_changes_no_caller_context():
    with localcontext() as context:
        context.prec = 3
        context.traps[Inexact] = True
        context.clear_flags()
        before = (context.prec, context.rounding, dict(context.traps), dict(context.flags))

        total = exact_total([Decimal("1234.5"), Decimal("0.25")])
        built = sale([lot("1234.5"), lot("0.25", LOT_B)]).spec.quantity

        after = (context.prec, context.rounding, dict(context.traps), dict(context.flags))
    assert after == before
    assert str(total) == "1234.75"
    assert str(built) == "1234.75"


def test_the_total_takes_nothing_from_a_changed_default_context(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(DefaultContext, "Emax", 1)

    assert str(exact_total([Decimal(100), Decimal(200)])) == "300"


# The lot fields


def test_the_lot_fields_are_in_the_callers_order_quantities_as_written():
    checked = sale([lot("3.000", LOT_B), lot("2")], limit_price="0.3773")

    assert lot_fields(checked) == {
        "tax_lot_selection_type": "custom",
        "tax_lots": [
            {"open_lot_id": LOT_B, "quantity": "3.000"},
            {"open_lot_id": LOT_A, "quantity": "2"},
        ],
        "position_effect": "close",
        "estimated_fees": [],
        "estimated_total_fee": "0.00",
    }


def test_each_call_gives_new_lot_fields():
    checked = sale()

    first, second = lot_fields(checked), lot_fields(checked)

    assert first == second
    assert first is not second
    assert first["tax_lots"] is not second["tax_lots"]
    assert first["estimated_fees"] is not second["estimated_fees"]
