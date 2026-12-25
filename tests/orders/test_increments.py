"""The exact increment arithmetic every order area shares."""

import ast
import decimal
import re
from decimal import (
    MAX_EMAX,
    MIN_EMIN,
    ROUND_DOWN,
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    Inexact,
    Overflow,
)
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks._orders import increments
from greenrobin_stocks._orders.increments import (
    by_dollar_quantity,
    exact_context,
    finite_exponent,
    is_multiple,
    places,
    sized_context,
)
from tests.support import BUG_CLAUSE

pytestmark = pytest.mark.unit

# Ends every refusal here: order code passes only checked operands, so one is a library bug.
BUG = re.escape(f"; {BUG_CLAUSE}")

PACKAGE = Path(greenrobin_stocks.__file__).parent

# Each area's own increments module, by the package directory that holds it.
AREA_INCREMENTS = {
    "_stock_orders": "greenrobin_stocks._stock_orders._placement.increments",
    "_option_orders": "greenrobin_stocks._option_orders._placement.ticks",
    "_crypto": "greenrobin_stocks._crypto.arithmetic",
}


def _snapshot(context: Context) -> tuple[object, ...]:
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


# places and the finite-exponent check


@pytest.mark.parametrize(
    ("text", "expected"), [("0.38000", 2), ("1E+3", 0), ("-0.250", 2), ("0", 0)]
)
def test_places_counts_the_value_not_the_written_zeros(text: str, expected: int) -> None:
    assert places(Decimal(text)) == expected


@pytest.mark.parametrize("text", ["NaN", "Infinity"])
def test_places_refuses_a_non_finite_value_naming_it(text: str) -> None:
    with pytest.raises(ValueError, match=rf"^value must be finite, not {text}{BUG}$"):
        places(Decimal(text))


@pytest.mark.parametrize("text", ["NaN", "Infinity"])
def test_finite_exponent_refuses_a_non_finite_value_under_its_name(text: str) -> None:
    with pytest.raises(ValueError, match=rf"^tick must be finite, not {text}{BUG}$"):
        finite_exponent(Decimal(text), "tick")


def test_finite_exponent_returns_the_exponent_as_written() -> None:
    assert finite_exponent(Decimal("0.38000"), "price") == -5


# The context builder


def test_exact_context_sets_every_field_and_reads_none_from_the_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a DefaultContext changed in every field a new Context could take from it
    default = decimal.DefaultContext
    monkeypatch.setattr(default, "prec", 5)
    monkeypatch.setattr(default, "rounding", ROUND_DOWN)
    monkeypatch.setattr(default, "Emin", -9)
    monkeypatch.setattr(default, "Emax", 9)
    monkeypatch.setattr(default, "capitals", 0)
    monkeypatch.setattr(default, "clamp", 1)

    # WHEN a context is built inside a hostile caller context
    with decimal.localcontext(Context(prec=3, rounding=ROUND_DOWN, capitals=0, clamp=1)):
        context = exact_context(40, [Inexact, Overflow])

    # THEN only the precision and traps vary, and no flag is set
    assert _snapshot(context) == (
        40,
        ROUND_HALF_EVEN,
        MIN_EMIN,
        MAX_EMAX,
        1,
        0,
        {signal: signal in (Inexact, Overflow) for signal in context.traps},
        dict.fromkeys(context.flags, False),
    )


def test_sized_context_refuses_a_non_finite_operand() -> None:
    with pytest.raises(ValueError, match=rf"^value must be finite, not Infinity{BUG}$"):
        sized_context(Decimal(1), Decimal("Infinity"))


def test_by_dollar_quantity_reports_a_failed_bound_check_as_a_bug(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Checked operands never fail the bound check, so the test shadows the module's divmod: a
    # quotient of 19 in place of 20 sizes 1.9, worth 0.95 at 0.5, below the amount of 1.
    def one_short(*_: Decimal) -> tuple[Decimal, Decimal]:
        return Decimal(19), Decimal(0)

    monkeypatch.setattr(increments, "divmod", one_short, raising=False)

    with pytest.raises(
        ArithmeticError,
        match=(
            "^the by-dollar quantity isn't the smallest multiple of the step worth at least the "
            f"amount{BUG}$"
        ),
    ):
        by_dollar_quantity(Decimal(1), Decimal("0.5"), Decimal("0.1"))


def test_sized_context_traps_every_inexact_or_impossible_step() -> None:
    context = sized_context(Decimal("0.05"))

    assert {signal for signal, on in context.traps.items() if on} == {
        Inexact,
        decimal.InvalidOperation,
        DivisionByZero,
        Overflow,
    }


# The multiple test

MULTIPLE_CASES = [
    ("1.60", "0.05", True),
    ("1.61", "0.05", False),
    ("0.000000123456789012", "0.000000000000000001", True),
    ("123456789.123456789", "0.000000000000000001", True),
    ("123456789.123456789", "0.01", False),
    ("0", "0.25", True),
]


@pytest.mark.parametrize(("value", "step", "expected"), MULTIPLE_CASES)
def test_is_multiple_is_an_exact_remainder(value: str, step: str, expected: bool) -> None:
    assert is_multiple(Decimal(value), Decimal(step)) is expected


@pytest.mark.parametrize(("value", "step", "expected"), MULTIPLE_CASES)
def test_is_multiple_ignores_and_keeps_a_hostile_callers_context(
    value: str, step: str, expected: bool
) -> None:
    # GIVEN a caller context too small for the operands, rounding down, trapping nothing
    hostile = Context(prec=3, rounding=ROUND_DOWN, traps=[])
    before = _snapshot(hostile)

    # WHEN the test runs inside it
    with decimal.localcontext(hostile) as active:
        result = is_multiple(Decimal(value), Decimal(step))
        after = _snapshot(active)

    # THEN the result is the exact one, and the caller's fields and flags are unchanged
    assert result is expected
    assert after == before


def test_is_multiple_raises_rather_than_rounds_on_an_undersized_precision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # No public input gets an undersized precision, so the private bound is patched.
    def undersized(*operands: Decimal) -> int:
        return 3

    monkeypatch.setattr(increments, "_precision", undersized)

    # The integer quotient, 1, fits in three digits; the remainder, 0.23456, would round.
    with pytest.raises(Inexact):
        is_multiple(Decimal("1.23456"), Decimal(1))


# The sizing helpers' one home

SIZING_HELPERS = {"round_up", "round_down", "by_dollar_quantity"}


def test_the_sizing_helpers_are_defined_only_here() -> None:
    # GIVEN every function definition in the package's source files
    defined = sorted(
        (path.relative_to(PACKAGE).as_posix(), node.name)
        for path in sorted(PACKAGE.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name in SIZING_HELPERS
    )

    # THEN each helper is defined once, in the shared module
    assert defined == sorted(("_orders/increments.py", name) for name in SIZING_HELPERS)


# Imports


def _imported(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


@pytest.mark.parametrize("area", sorted(AREA_INCREMENTS))
def test_no_area_imports_another_areas_increments(area: str) -> None:
    others = {module for owner, module in AREA_INCREMENTS.items() if owner != area}
    refused = sorted(
        f"{path.relative_to(PACKAGE)}: {name}"
        for path in sorted((PACKAGE / area).rglob("*.py"))
        for name in _imported(ast.parse(path.read_text(encoding="utf-8")))
        if name in others
    )

    assert refused == []
