"""Exact crypto increment and sizing arithmetic (#70, #44)."""

import ast
import decimal
import inspect
import math
import random
import sys
from collections.abc import Callable, Iterator
from decimal import ROUND_CEILING, ROUND_DOWN, Context, Decimal
from fractions import Fraction

import pytest

from greenrobin_stocks._crypto import arithmetic
from greenrobin_stocks._crypto.arithmetic import is_multiple, shortest
from greenrobin_stocks._orders import increments
from greenrobin_stocks._orders.increments import by_dollar_quantity, round_down, round_up
from tests.support import BUG_PATTERN

pytestmark = pytest.mark.unit

# Each grid value, step and amount is a nonnegative or positive Decimal string; the grid
# mixes sub-$1 values, values with as many places as Robinhood writes its increments,
# integers, an exponent form and a value with many digits on both sides of the point.
GRID_VALUES = [
    "0",
    "0.05555555",
    "0.100000000000000000",
    "0.000000123456789012",
    "7",
    "1E+3",
    "123456789.123456789",
]
GRID_STEPS = [
    "0.000001000000000000",
    "0.100000000000000000",
    "0.000000000000000001",
    "1",
    "0.25",
]
GRID_AMOUNTS = ["1", "0.01", "1E-12", "1000000"]

# (amount, reference, step)
SMALL_TRIPLES = [
    ("0.000001", "0.000001", "0.000001"),
    ("1E-7", "1E-7", "1E-7"),
    ("1E-12", "1E-12", "0.000000000000000001"),
    ("0.00000123", "0.0000045", "0.000000000000000001"),
]

Triple = tuple[Decimal, Decimal, Decimal]


def _random_operand(rng: random.Random) -> Decimal:
    digits = rng.randint(1, 20)
    integer = rng.randint(10 ** (digits - 1), 10**digits - 1)
    return Decimal(f"{integer}E{rng.randint(-30, 10)}")


def _random_triples() -> list[Triple]:
    rng = random.Random(0)  # noqa: S311 -- a seeded test sample, not a secret
    return [(_random_operand(rng), _random_operand(rng), _random_operand(rng)) for _ in range(3000)]


RANDOM_TRIPLES = _random_triples()


def _small_triples() -> list[Triple]:
    return [(Decimal(a), Decimal(r), Decimal(s)) for a, r, s in SMALL_TRIPLES]


def _value_step_pairs() -> Iterator[tuple[Decimal, Decimal]]:
    for value in GRID_VALUES:
        for step in GRID_STEPS:
            yield Decimal(value), Decimal(step)
    for amount, reference, step in [*_small_triples(), *RANDOM_TRIPLES]:
        yield amount, step
        yield reference, step


def _by_dollar_triples() -> Iterator[Triple]:
    for amount in GRID_AMOUNTS:
        for reference in GRID_VALUES[1:]:
            for step in GRID_STEPS:
                yield Decimal(amount), Decimal(reference), Decimal(step)
    yield from _small_triples()
    yield from RANDOM_TRIPLES


def _oracle_by_dollar(amount: Decimal, reference: Decimal, step: Decimal) -> Fraction:
    return math.ceil(Fraction(amount) / (Fraction(step) * Fraction(reference))) * Fraction(step)


def test_is_multiple_matches_oracle() -> None:
    for value, step in _value_step_pairs():
        expected = Fraction(value) % Fraction(step) == 0
        assert is_multiple(value, step) is expected, (value, step)


def test_is_multiple_on_and_off_the_step() -> None:
    step = Decimal("0.000001000000000000")
    assert is_multiple(Decimal("0.010000"), step)
    assert not is_multiple(Decimal("0.0100005"), step)


def test_round_up_matches_oracle() -> None:
    for value, step in _value_step_pairs():
        expected = math.ceil(Fraction(value) / Fraction(step)) * Fraction(step)
        assert Fraction(round_up(value, step)) == expected, (value, step)


def test_round_down_matches_oracle() -> None:
    for value, step in _value_step_pairs():
        expected = math.floor(Fraction(value) / Fraction(step)) * Fraction(step)
        assert Fraction(round_down(value, step)) == expected, (value, step)


def test_by_dollar_quantity_matches_oracle() -> None:
    for amount, reference, step in _by_dollar_triples():
        expected = _oracle_by_dollar(amount, reference, step)
        assert Fraction(by_dollar_quantity(amount, reference, step)) == expected, (
            amount,
            reference,
            step,
        )


def test_small_operands_round_exactly() -> None:
    for amount, reference, step in _small_triples():
        assert Fraction(round_up(amount, step)) == math.ceil(
            Fraction(amount) / Fraction(step)
        ) * Fraction(step)
        assert Fraction(by_dollar_quantity(amount, reference, step)) == _oracle_by_dollar(
            amount, reference, step
        )


def test_by_dollar_bounds_hold() -> None:
    for amount, reference, step in _by_dollar_triples():
        quantity = Fraction(by_dollar_quantity(amount, reference, step))
        assert quantity * Fraction(reference) >= Fraction(amount)
        assert (quantity - Fraction(step)) * Fraction(reference) < Fraction(amount)
        assert quantity % Fraction(step) == 0


def test_by_dollar_sub_dollar_quote() -> None:
    quantity = by_dollar_quantity(
        Decimal(1), Decimal("0.05555555"), Decimal("0.100000000000000000")
    )

    assert quantity == Decimal("18.1")
    assert quantity * Decimal("0.05555555") >= 1
    assert (quantity - Decimal("0.1")) * Decimal("0.05555555") < 1


def test_by_dollar_exact_division_gives_exactly_that_many_steps() -> None:
    step = Decimal("0.100000000000000000")

    quantity = by_dollar_quantity(Decimal(1), Decimal("0.05"), step)

    assert Fraction(quantity) / Fraction(step) == 200
    assert quantity == Decimal(20)


def test_by_dollar_amount_zero_is_zero() -> None:
    assert by_dollar_quantity(Decimal(0), Decimal("0.05"), Decimal("0.1")) == 0


def _all_results() -> list[object]:
    results: list[object] = []
    for value, step in _value_step_pairs():
        results.append(is_multiple(value, step))
        results.append(round_up(value, step).as_tuple())
        results.append(round_down(value, step).as_tuple())
        results.append(shortest(value).as_tuple())
    for amount, reference, step in _by_dollar_triples():
        results.append(by_dollar_quantity(amount, reference, step).as_tuple())
    return results


def _snapshot(context: Context) -> tuple[object, ...]:
    return (
        context.prec,
        context.rounding,
        context.Emin,
        context.Emax,
        context.capitals,
        context.clamp,
        dict(context.flags),
        dict(context.traps),
    )


HOSTILE_CONTEXTS: list[Callable[[], Context]] = [
    lambda: Context(prec=6, rounding=ROUND_DOWN),
    lambda: Context(prec=3, rounding=ROUND_CEILING, traps=[]),
]


@pytest.mark.parametrize("make_context", HOSTILE_CONTEXTS, ids=["prec6-down", "prec3-untrapped"])
def test_results_ignore_the_callers_context(make_context: Callable[[], Context]) -> None:
    expected = _all_results()
    hostile = make_context()
    before = _snapshot(hostile)

    with decimal.localcontext(hostile) as active:
        results = _all_results()
        after = _snapshot(active)

    assert results == expected
    assert after == before


def test_default_context_is_unchanged() -> None:
    before = _snapshot(decimal.getcontext())

    _all_results()

    assert _snapshot(decimal.getcontext()) == before


def test_undersized_precision_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    # A precision too small for the operands raises; it never rounds. No public input gets
    # an undersized precision, so the test patches the private _precision on purpose.
    def undersized(*operands: Decimal) -> int:
        return 3

    monkeypatch.setattr(increments, "_precision", undersized)
    step = Decimal("0.000001000000000000")

    with pytest.raises(ArithmeticError):
        round_up(Decimal("0.05555555"), step)
    with pytest.raises(ArithmeticError):
        by_dollar_quantity(Decimal(1), Decimal("0.05555555"), Decimal("0.1"))


def test_shortest_drops_trailing_zeros() -> None:
    result = shortest(Decimal("0.055556000000000000"))

    assert result.as_tuple() == Decimal("0.055556").as_tuple()
    assert format(result, "f") == "0.055556"


def test_shortest_keeps_the_value_in_plain_form() -> None:
    result = shortest(Decimal("20.0"))

    assert result == 20
    assert format(result, "f") == "20"
    assert format(shortest(Decimal("18.100000000000000000")), "f") == "18.1"
    assert format(shortest(Decimal(0)), "f") == "0"


NON_FINITE = ["NaN", "sNaN", "Infinity", "-Infinity"]


def _call(function: str, name: str, bad: Decimal) -> None:
    good = {
        "value": Decimal(1),
        "step": Decimal("0.1"),
        "amount": Decimal(1),
        "reference": Decimal("0.5"),
    }
    arguments = {**good, name: bad}
    if function == "is_multiple":
        is_multiple(arguments["value"], arguments["step"])
    elif function == "round_up":
        round_up(arguments["value"], arguments["step"])
    elif function == "round_down":
        round_down(arguments["value"], arguments["step"])
    elif function == "by_dollar_quantity":
        by_dollar_quantity(arguments["amount"], arguments["reference"], arguments["step"])
    else:
        shortest(arguments["value"])


ARGUMENTS = [
    ("is_multiple", "value"),
    ("is_multiple", "step"),
    ("round_up", "value"),
    ("round_up", "step"),
    ("round_down", "value"),
    ("round_down", "step"),
    ("by_dollar_quantity", "amount"),
    ("by_dollar_quantity", "reference"),
    ("by_dollar_quantity", "step"),
    ("shortest", "value"),
]


@pytest.mark.parametrize(("function", "name"), ARGUMENTS)
@pytest.mark.parametrize("text", NON_FINITE)
def test_non_finite_operand_refused(function: str, name: str, text: str) -> None:
    with pytest.raises(ValueError, match=rf"^{name} must be finite, not {text}; {BUG_PATTERN}$"):
        _call(function, name, Decimal(text))


@pytest.mark.parametrize(
    ("function", "name"), [(f, n) for f, n in ARGUMENTS if n in ("step", "reference")]
)
@pytest.mark.parametrize("text", ["0", "-0", "-0.1", "-1"])
def test_non_positive_step_or_reference_refused(function: str, name: str, text: str) -> None:
    with pytest.raises(
        ValueError, match=rf"^{name} must be greater than zero, not {text}; {BUG_PATTERN}$"
    ):
        _call(function, name, Decimal(text))


@pytest.mark.parametrize(
    ("function", "name"), [(f, n) for f, n in ARGUMENTS if n in ("value", "amount")]
)
@pytest.mark.parametrize("text", ["-0.000001", "-1"])
def test_negative_value_or_amount_refused(function: str, name: str, text: str) -> None:
    with pytest.raises(
        ValueError, match=rf"^{name} must be zero or greater, not {text}; {BUG_PATTERN}$"
    ):
        _call(function, name, Decimal(text))


def test_imports_stdlib_and_shared_increments_only() -> None:
    tree = ast.parse(inspect.getsource(arithmetic))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            assert node.module is not None
            imported.extend(f"{node.module}.{alias.name}" for alias in node.names)

    assert imported
    # The one exception: the exact increments every order area shares.
    shared = [module for module in imported if module.startswith("greenrobin_stocks")]
    assert shared == ["greenrobin_stocks._orders.increments"]
    for module in imported:
        if module not in shared:
            assert module.split(".")[0] in sys.stdlib_module_names, module
