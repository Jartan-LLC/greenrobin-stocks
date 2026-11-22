"""The caller numeric-input rule (#44): accepted and refused types, the exact value and its
plain string.
"""

import ast
import decimal
import inspect
import numbers
import re
import sys
import typing
from collections.abc import Generator
from contextlib import contextmanager
from decimal import Decimal
from fractions import Fraction

import pytest

import greenrobin_stocks
import greenrobin_stocks._models as models_slot
from greenrobin_stocks._models import numeric_input
from greenrobin_stocks._models.numeric_input import check_number, plain_decimal

pytestmark = pytest.mark.unit


@numbers.Integral.register
class SampleInt:
    """An integral type that is not ``int``, registered with the ABC only."""

    def __init__(self, value: int) -> None:
        self._value = value

    def __index__(self) -> int:
        return self._value

    def __int__(self) -> int:
        return self._value


@numbers.Integral.register
class BrokenInt:
    """Registered as integral, but its ``__index__`` fails."""

    def __init__(self, value: int) -> None:
        self._value = value

    def __index__(self) -> int:
        raise ValueError(f"no int value for {self._value}")


@numbers.Integral.register
class NoIntIntegral:
    """Registered as integral, with neither ``__index__`` nor ``__int__``."""


class DecimalSub(Decimal):
    pass


class IntSub(int):
    pass


class StrSub(str):
    __slots__ = ()


class FloatSub(float):
    pass


BOOLS = [pytest.param(True, id="True"), pytest.param(False, id="False")]
FLOATS = [
    pytest.param(0.38, id="0.38"),
    pytest.param(2.0, id="2.0"),
    pytest.param(float("nan"), id="nan"),
    pytest.param(FloatSub(0.38), id="FloatSub"),
]
OTHER_TYPES = [
    pytest.param(None, id="None"),
    pytest.param(b"1", id="bytes"),
    pytest.param(1 + 0j, id="complex"),
    pytest.param(Fraction(1, 2), id="Fraction(1,2)"),
    pytest.param(Fraction(2, 1), id="Fraction(2,1)"),
    pytest.param([1], id="list"),
]
REFUSED_TYPES = BOOLS + FLOATS + OTHER_TYPES

# (input, str() of the result). Each is also its plain string.
EXACT = [
    pytest.param(Decimal("0.3800"), "0.3800", id="Decimal-0.3800"),
    pytest.param("0.3800", "0.3800", id="str-0.3800"),
    pytest.param("1.50", "1.50", id="str-1.50"),
    pytest.param(5, "5", id="int-5"),
]
BEYOND_PRECISION = [
    pytest.param(
        "123456789012345678901234567890.123456789",
        "123456789012345678901234567890.123456789",
        id="39-digit-str",
    ),
    pytest.param(10**40 + 1, str(10**40 + 1), id="int-10**40+1"),
]
MALFORMED = ["", "abc", "0.3B", "1,000", "$5"]
NON_FINITE = [
    pytest.param("NaN", id="str-NaN"),
    pytest.param("sNaN", id="str-sNaN"),
    pytest.param("Infinity", id="str-Infinity"),
    pytest.param("-inf", id="str--inf"),
    pytest.param(Decimal("NaN"), id="Decimal-NaN"),
    pytest.param(Decimal("sNaN"), id="Decimal-sNaN"),
    pytest.param(Decimal("Infinity"), id="Decimal-Infinity"),
]
TOO_LONG = [
    pytest.param("1E+999999999", id="str-huge-exponent"),
    pytest.param(Decimal("-1E+999999999"), id="Decimal-huge-exponent"),
    pytest.param("1E-999999999", id="str-tiny-exponent"),
    pytest.param("0E-101", id="zero-101-places"),
    pytest.param(10**100, id="int-101-digits"),
    pytest.param("0." + "0" * 100 + "1", id="str-101-places"),
]
# The longest each side may be: 100 digits before the decimal point, 100 after.
LONGEST = ["9" * 100, "0." + "0" * 99 + "1", "0E+999999999"]
# (checked input, plain string).
PLAIN = [
    pytest.param(Decimal("1E+3"), "1000", id="1E+3"),
    pytest.param(Decimal("1E-7"), "0.0000001", id="1E-7"),
    pytest.param(Decimal("1E+30"), "1" + "0" * 30, id="1E+30"),
    pytest.param(Decimal("1E-30"), "0." + "0" * 29 + "1", id="1E-30"),
    pytest.param(Decimal("1.50"), "1.50", id="1.50"),
    pytest.param(Decimal("-0.38"), "-0.38", id="-0.38"),
    pytest.param("1e3", "1000", id="str-1e3"),
]


def assert_not_chained(exc: BaseException) -> None:
    assert exc.__cause__ is None
    assert exc.__context__ is None or exc.__suppress_context__


@contextmanager
def low_precision_context() -> Generator[None, None, None]:
    """A caller's context that would round to 3 digits; checks the rule leaves it as found."""
    with decimal.localcontext() as ctx:
        ctx.prec = 3
        ctx.rounding = decimal.ROUND_DOWN
        ctx.traps[decimal.InvalidOperation] = False
        ctx.traps[decimal.Inexact] = True
        ctx.clear_flags()
        traps = dict(ctx.traps)

        yield

        assert decimal.getcontext() is ctx
        assert ctx.prec == 3
        assert ctx.rounding == decimal.ROUND_DOWN
        assert dict(ctx.traps) == traps
        assert not any(ctx.flags.values()), ctx.flags


# --- Accepted and refused types --------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(Decimal("1.5"), Decimal("1.5"), id="Decimal"),
        pytest.param("1.5", Decimal("1.5"), id="str"),
        pytest.param(5, Decimal(5), id="int"),
    ],
)
def test_accepts_decimal_str_int(value: object, expected: Decimal) -> None:
    result = check_number(value, "price")

    assert type(result) is Decimal
    assert result == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(SampleInt(7), "7", id="registered-Integral"),
        pytest.param(DecimalSub("1.50"), "1.50", id="Decimal-subclass"),
        pytest.param(IntSub(3), "3", id="int-subclass"),
        pytest.param(StrSub("2.5"), "2.5", id="str-subclass"),
    ],
)
def test_accepts_other_integral_and_subclasses(value: object, expected: str) -> None:
    result = check_number(value, "price")

    assert type(result) is Decimal
    assert str(result) == expected


@pytest.mark.parametrize("value", BOOLS)
def test_refuses_bool(value: bool) -> None:
    with pytest.raises(TypeError, match="quantity"):
        check_number(value, "quantity")


@pytest.mark.parametrize("value", FLOATS)
def test_refuses_float(value: float) -> None:
    with pytest.raises(TypeError, match="price"):
        check_number(value, "price")


@pytest.mark.parametrize("value", OTHER_TYPES)
def test_refuses_other_types(value: object) -> None:
    with pytest.raises(TypeError, match="price"):
        check_number(value, "price")


@pytest.mark.parametrize("value", REFUSED_TYPES)
def test_type_error_message(value: object) -> None:
    with pytest.raises(TypeError) as info:
        check_number(value, "limit_price")

    message = str(info.value)
    assert "limit_price" in message
    assert type(value).__name__ in message
    for word in ("Decimal", "str", "int"):
        assert re.search(rf"\b{word}\b", message), word


@pytest.mark.parametrize(
    ("value", "text"),
    [
        pytest.param(0.38, "0.38", id="0.38"),
        pytest.param(2.0, "2.0", id="2.0"),
        pytest.param(FloatSub(0.38), "0.38", id="FloatSub"),
    ],
)
def test_float_hint(value: float, text: str) -> None:
    with pytest.raises(TypeError) as info:
        check_number(value, "limit_price")

    message = str(info.value)
    assert f"'{text}'" in message or f'"{text}"' in message
    assert f"Decimal('{text}')" in message or f'Decimal("{text}")' in message


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_float_hint_non_finite(value: float) -> None:
    with pytest.raises(TypeError) as info:
        check_number(value, "limit_price")

    message = str(info.value)
    assert "as a string" in message
    assert "Decimal built from a string" in message
    assert not re.search(r"""['"]-?(nan|inf)""", message, re.IGNORECASE)


@pytest.mark.parametrize(
    "value",
    [
        *REFUSED_TYPES,
        pytest.param(BrokenInt(1), id="BrokenInt"),
        pytest.param(NoIntIntegral(), id="NoIntIntegral"),
    ],
)
def test_type_error_is_builtin(value: object) -> None:
    with pytest.raises(TypeError) as info:
        check_number(value, "limit_price")

    assert type(info.value) is TypeError
    assert "limit_price" in str(info.value)
    assert_not_chained(info.value)


# --- The exact value and its plain string ----------------------------------------


@pytest.mark.parametrize(("value", "expected"), EXACT)
def test_exact_value_kept(value: object, expected: str) -> None:
    result = check_number(value, "price")

    assert result == Decimal(expected)
    assert str(result) == expected


@pytest.mark.parametrize(("value", "expected"), BEYOND_PRECISION)
def test_no_rounding_beyond_precision(value: object, expected: str) -> None:
    assert str(check_number(value, "price")) == expected


@pytest.mark.parametrize(("value", "expected"), EXACT + BEYOND_PRECISION)
def test_caller_context_ignored(value: object, expected: str) -> None:
    with low_precision_context():
        result = check_number(value, "price")
        text = plain_decimal(result)

    assert str(result) == expected
    assert text == expected


@pytest.mark.parametrize("value", MALFORMED)
def test_caller_context_ignored_when_refused(value: str) -> None:
    with low_precision_context(), pytest.raises(ValueError, match="amount") as info:
        check_number(value, "amount")

    assert type(info.value) is ValueError


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (" 5 ", "5"),
        ("+1.5", "1.5"),
        ("-0.38", "-0.38"),
        ("1e3", "1E+3"),
        ("1_000", "1000"),
        ("0", "0"),
        ("-5", "-5"),
    ],
)
def test_python_number_syntax(value: str, expected: str) -> None:
    with decimal.localcontext(decimal.Context(traps=[decimal.InvalidOperation])):
        read = Decimal(value)

    result = check_number(value, "price")

    assert result == read
    assert str(result) == expected


@pytest.mark.parametrize(("value", "expected"), PLAIN)
def test_plain_decimal_strings(value: object, expected: str) -> None:
    assert plain_decimal(check_number(value, "x")) == expected


@pytest.mark.parametrize(
    "value",
    [param.values[0] for param in EXACT + BEYOND_PRECISION + PLAIN],
)
def test_plain_decimal_round_trip(value: object) -> None:
    checked = check_number(value, "x")

    text = plain_decimal(checked)

    assert "e" not in text.lower()
    assert Decimal(text) == checked
    exponent = checked.as_tuple().exponent
    assert isinstance(exponent, int)
    if exponent < 0:
        assert len(text.split(".")[1]) == -exponent
    else:
        assert "." not in text


@pytest.mark.parametrize("value", MALFORMED)
def test_malformed_string(value: str) -> None:
    with pytest.raises(ValueError, match="amount"):
        check_number(value, "amount")


@pytest.mark.parametrize("value", NON_FINITE)
def test_non_finite(value: object) -> None:
    with pytest.raises(ValueError, match="amount"):
        check_number(value, "amount")


@pytest.mark.parametrize("value", [*MALFORMED, *NON_FINITE])
def test_value_error_is_builtin(value: object) -> None:
    with pytest.raises(ValueError, match="amount") as info:
        check_number(value, "amount")

    assert type(info.value) is ValueError
    assert not isinstance(info.value, decimal.InvalidOperation)
    assert_not_chained(info.value)


@pytest.mark.parametrize("value", TOO_LONG)
def test_more_than_100_digits_on_a_side(value: object) -> None:
    with pytest.raises(
        ValueError,
        match=r"^amount must have at most 100 digits on each side of the decimal point$",
    ) as info:
        check_number(value, "amount")

    assert type(info.value) is ValueError
    assert_not_chained(info.value)


@pytest.mark.parametrize("value", TOO_LONG)
def test_plain_decimal_refuses_more_than_100_digits_on_a_side(value: object) -> None:
    number = value if isinstance(value, Decimal) else Decimal(str(value))

    with pytest.raises(
        ValueError,
        match=r"^a number to write must have at most 100 digits on each side of the decimal point$",
    ):
        plain_decimal(number)


@pytest.mark.parametrize("value", NON_FINITE)
def test_plain_decimal_refuses_a_non_finite_number(value: object) -> None:
    number = value if isinstance(value, Decimal) else Decimal(str(value))

    with pytest.raises(
        ValueError,
        match=rf"^a number to write must be a finite decimal number, not {re.escape(repr(number))}$",
    ) as info:
        plain_decimal(number)

    assert type(info.value) is ValueError
    assert_not_chained(info.value)


@pytest.mark.parametrize("value", LONGEST)
def test_100_digits_on_a_side_accepted(value: str) -> None:
    checked = check_number(value, "amount")

    assert Decimal(plain_decimal(checked)) == checked


# --- The contract, privacy and imports -----------------------------------------------


def test_contract() -> None:
    parameters = inspect.signature(check_number).parameters
    assert list(parameters) == ["value", "name"]
    for parameter in parameters.values():
        assert parameter.kind in {
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        }
        assert parameter.default is inspect.Parameter.empty
    assert list(inspect.signature(plain_decimal).parameters) == ["value"]
    assert typing.get_type_hints(check_number) == {"value": object, "name": str, "return": Decimal}
    assert typing.get_type_hints(plain_decimal) == {"value": Decimal, "return": str}
    # Zero and negative values are the consumer's to judge.
    for text in ("0", "-0.38"):
        assert str(check_number(Decimal(text), "amount")) == text


def test_private() -> None:
    for name in ("check_number", "plain_decimal"):
        assert name not in greenrobin_stocks.__all__
        assert name not in vars(greenrobin_stocks)
        assert name not in vars(models_slot)


def test_imports_stdlib_only() -> None:
    tree = ast.parse(inspect.getsource(numeric_input))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            assert node.module is not None
            imported.append(node.module)

    assert imported
    for module in imported:
        top = module.split(".")[0]
        assert top in sys.stdlib_module_names, module
        assert top != "greenrobin_stocks"
