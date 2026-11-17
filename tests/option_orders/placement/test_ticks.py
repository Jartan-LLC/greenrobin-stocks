"""Decimal places and the option tick rule (PD-5), exact under any caller decimal context.

The worked values are the stories' (AC-002-6b to AC-002-6d). Every case runs again inside a
caller context of precision 2, rounding down, ``InvalidOperation`` untrapped and ``Inexact``
trapped, and must give the same outcome and leave that context and its flags unchanged.
"""

import decimal
from collections.abc import Callable
from decimal import ROUND_DOWN, Decimal, Inexact, InvalidOperation

import pytest

from greenrobin_stocks._option_orders._placement.ticks import (
    band_tick,
    check_tick,
    is_multiple,
    places,
)
from greenrobin_stocks._options import OptionTickSchedule
from tests.option_orders.placement.support import COMMITTED_TICKS, SPLIT_TICKS, exactly, schedule

pytestmark = pytest.mark.unit

COMMITTED = schedule(**COMMITTED_TICKS)
SPLIT = schedule(**SPLIT_TICKS)
EQUAL_NO_CUTOFF = schedule(above_tick="0.05", below_tick="0.05")


@pytest.mark.parametrize(
    ("value", "expected"),
    [("0.350", 2), ("2.0", 0), ("1.60", 1), ("0.37733", 5), ("1E+3", 0), ("0.05", 2), ("0.00", 0)],
)
def test_places_counts_digits_after_the_point_without_trailing_zeros(value: str, expected: int):
    assert places(Decimal(value)) == expected


def test_places_refuses_a_value_that_isnt_finite():
    with pytest.raises(ValueError, match="finite"):
        places(Decimal("NaN"))


# The committed ticks: 0.05 below and above 1.55 (AC-002-6b)


@pytest.mark.parametrize("price", ["0.35", "0.350", "1.60", "1.55", "1234.55"])
def test_a_price_on_the_committed_tick_passes(price: str):
    check_tick(Decimal(price), "price", COMMITTED)


@pytest.mark.parametrize(("price", "band"), [("0.37", "below 1.55"), ("1.62", "at or above 1.55")])
def test_a_price_off_the_committed_tick_is_refused_naming_value_tick_and_cutoff(
    price: str, band: str
):
    with pytest.raises(
        ValueError,
        match=exactly(
            f"limit_price is {price}, not a multiple of the option's tick 0.05 for prices {band}"
        ),
    ) as raised:
        check_tick(Decimal(price), "limit_price", COMMITTED)

    assert type(raised.value) is ValueError


def test_the_refusal_shows_the_price_as_given():
    with pytest.raises(ValueError, match=r"^price is 0\.370, "):
        check_tick(Decimal("0.370"), "price", schedule(below_tick="0.10", cutoff_price="3"))


# Differing ticks: 0.01 below 3.00, 0.05 at or above (AC-002-6c)


@pytest.mark.parametrize("price", ["0.37", "3.05", "3.00", "2.99"])
def test_a_price_on_its_bands_tick_passes(price: str):
    check_tick(Decimal(price), "price", SPLIT)


def test_a_price_at_or_above_the_cutoff_takes_the_above_tick():
    with pytest.raises(
        ValueError,
        match=exactly(
            "stop_price is 3.01, not a multiple of the option's tick 0.05 for prices at or above 3.00"
        ),
    ) as raised:
        check_tick(Decimal("3.01"), "stop_price", SPLIT)

    assert type(raised.value) is ValueError


# No tick applies: whole cents is the whole rule (AC-002-6d)


@pytest.mark.parametrize(
    "ticks",
    [
        pytest.param(None, id="min-ticks-null"),
        pytest.param(schedule(above_tick="0.05", cutoff_price="1.55"), id="below-tick-absent"),
        pytest.param(schedule(below_tick="0.05", cutoff_price="0.10"), id="above-tick-absent"),
        pytest.param(
            schedule(below_tick="0", above_tick="0.05", cutoff_price="1.55"), id="zero-tick"
        ),
        pytest.param(
            schedule(below_tick="-0.05", above_tick="0.05", cutoff_price="1.55"),
            id="negative-tick",
        ),
        pytest.param(schedule(above_tick="0.05", below_tick="0.01"), id="no-cutoff-differing"),
        pytest.param(schedule(), id="all-absent"),
    ],
)
def test_where_no_tick_applies_any_price_passes(ticks: OptionTickSchedule | None):
    check_tick(Decimal("0.37"), "price", ticks)
    assert band_tick(Decimal("0.37"), ticks) is None


def test_without_a_cutoff_equal_ticks_apply_and_the_text_names_no_cutoff():
    with pytest.raises(
        ValueError, match=exactly("price is 0.37, not a multiple of the option's tick 0.05")
    ) as raised:
        check_tick(Decimal("0.37"), "price", EQUAL_NO_CUTOFF)

    assert type(raised.value) is ValueError
    check_tick(Decimal("0.35"), "price", EQUAL_NO_CUTOFF)


def test_band_tick_returns_the_tick_with_the_cutoff_that_chose_it():
    assert band_tick(Decimal("0.37"), SPLIT) == (Decimal("0.01"), Decimal("3.00"))
    assert band_tick(Decimal("3.00"), SPLIT) == (Decimal("0.05"), Decimal("3.00"))
    assert band_tick(Decimal("0.37"), EQUAL_NO_CUTOFF) == (Decimal("0.05"), None)


@pytest.mark.parametrize(
    ("value", "step", "expected"),
    [
        ("1234.55", "0.05", True),
        ("1234.56", "0.05", False),
        ("0.05", "3", False),
        ("1E+3", "0.05", True),
        ("0.0000001", "0.0000001", True),
        ("98765432109876543210.05", "0.05", True),
    ],
)
def test_is_multiple_is_exact(value: str, step: str, expected: bool):
    assert is_multiple(Decimal(value), Decimal(step)) is expected


# The caller's decimal context is neither read nor changed


def _outcome(call: Callable[[], object]) -> tuple[str, str]:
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


CONTEXT_CASES: list[tuple[str, Callable[[], object]]] = [
    ("places 0.37733", lambda: places(Decimal("0.37733"))),
    ("places 0.350", lambda: places(Decimal("0.350"))),
    ("on tick 0.35", lambda: check_tick(Decimal("0.35"), "price", COMMITTED)),
    ("on tick 1234.55", lambda: check_tick(Decimal("1234.55"), "price", COMMITTED)),
    ("off tick 1234.56", lambda: check_tick(Decimal("1234.56"), "price", COMMITTED)),
    ("off tick 0.37", lambda: check_tick(Decimal("0.37"), "price", COMMITTED)),
    ("off tick 1.62", lambda: check_tick(Decimal("1.62"), "price", COMMITTED)),
    ("split 3.00", lambda: check_tick(Decimal("3.00"), "price", SPLIT)),
    ("split 3.01", lambda: check_tick(Decimal("3.01"), "price", SPLIT)),
    ("split 2.999", lambda: band_tick(Decimal("2.999"), SPLIT)),
    ("no cutoff 0.37", lambda: check_tick(Decimal("0.37"), "price", EQUAL_NO_CUTOFF)),
    ("multiple", lambda: is_multiple(Decimal("98765432109876543210.05"), Decimal("0.05"))),
]


@pytest.mark.parametrize(
    ("label", "call"), CONTEXT_CASES, ids=[label for label, _ in CONTEXT_CASES]
)
def test_results_ignore_and_keep_the_callers_context(label: str, call: Callable[[], object]):
    expected = _outcome(call)
    with decimal.localcontext() as caller:
        caller.prec = 2
        caller.rounding = ROUND_DOWN
        caller.traps[InvalidOperation] = False
        caller.traps[Inexact] = True
        caller.clear_flags()
        before = _snapshot(caller)

        assert _outcome(call) == expected, label
        assert _snapshot(caller) == before, label


def test_a_large_price_is_judged_exactly_outside_the_callers_context():
    with decimal.localcontext() as caller:
        caller.prec = 2
        on = _outcome(lambda: check_tick(Decimal("1234.55"), "price", COMMITTED))
        off = _outcome(lambda: check_tick(Decimal("1234.56"), "price", COMMITTED))

    assert on == ("result", "None")
    assert off == (
        "ValueError",
        "price is 1234.56, not a multiple of the option's tick 0.05 for prices at or above 1.55",
    )
