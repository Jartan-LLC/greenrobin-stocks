"""The number and count kinds' rules, proved on a sample model: no test here makes a request
or needs a client.
"""

import decimal
import re
import time
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, contextmanager
from decimal import Decimal

import pytest

from greenrobin_stocks._models.base import UnreadableFieldError, build, count_field, number_field
from tests.models.samples import SampleOrder
from tests.support import ANSWER_CLAUSE, REMOVED

pytestmark = pytest.mark.unit

Context = Callable[[], AbstractContextManager[None]]


class SampleNumbers(SampleOrder):
    price: Decimal | None = number_field()
    average_price: Decimal | None = number_field()
    volume: int | None = count_field()


@contextmanager
def small_trapping_context() -> Generator[None, None, None]:
    """A caller's context that would round to 3 digits, and raises if anything is rounded."""
    with decimal.localcontext(prec=3) as context:
        context.traps[decimal.Inexact] = True
        context.traps[decimal.Rounded] = True
        yield


@contextmanager
def invalid_operation_untrapped() -> Generator[None, None, None]:
    """A caller's context in which ``Decimal("abc")`` returns ``NaN`` instead of raising."""
    with decimal.localcontext() as context:
        context.traps[decimal.InvalidOperation] = False
        yield


@contextmanager
def default_context() -> Generator[None, None, None]:
    yield


# Numbers read as exact Decimals from their written form


@pytest.mark.parametrize(
    ("sent", "written"), [("123.4500", "123.4500"), ("-0.38", "-0.38"), ("0", "0"), (5, "5")]
)
def test_a_number_reads_a_decimal_with_its_written_digits(sent: object, written: str):
    price = build(SampleNumbers, {"price": sent}).price

    assert type(price) is Decimal
    assert str(price) == written


@pytest.mark.parametrize(
    ("sent", "expected"),
    [(0.1, Decimal("0.1")), (1e-07, Decimal("1E-7")), (1234.0, Decimal(1234))],
)
def test_a_float_reads_its_decimal_written_form_not_its_binary_value(
    sent: float, expected: Decimal
):
    price = build(SampleNumbers, {"price": sent}).price

    assert type(price) is Decimal
    assert price == expected


def test_a_float_never_reads_its_binary_value():
    sent = 0.1

    assert build(SampleNumbers, {"price": sent}).price != Decimal(sent)


def test_a_decimal_is_kept_with_its_digits():
    price = build(SampleNumbers, {"price": Decimal("0.3800")}).price

    assert type(price) is Decimal
    assert str(price) == "0.3800"


def test_a_number_keeps_every_digit_under_a_small_trapping_context():
    written = "123456789012345678901234567890.123456789"

    with small_trapping_context():
        price = build(SampleNumbers, {"price": written}).price

    assert str(price) == written


def test_the_sum_of_two_number_fields_is_a_decimal():
    prices = build(SampleNumbers, {"price": "1.10", "average_price": "2.20"})
    assert prices.price is not None
    assert prices.average_price is not None

    total = prices.price + prices.average_price

    assert type(total) is Decimal
    assert total == Decimal("3.30")


# Counts read as int from any integral value


@pytest.mark.parametrize(
    ("sent", "expected"),
    [
        ("1234.000000", 1234),
        ("1234", 1234),
        ("0.000000", 0),
        (1234, 1234),
        (1234.0, 1234),
        (Decimal("1234.00"), 1234),
    ],
)
def test_a_count_reads_an_int_from_an_integral_value(sent: object, expected: int):
    volume = build(SampleNumbers, {"volume": sent}).volume

    assert type(volume) is int
    assert volume == expected


@pytest.mark.parametrize("context", [default_context, small_trapping_context])
def test_a_large_count_reads_its_exact_int(context: Context):
    with context():
        volume = build(SampleNumbers, {"volume": "12345678901234567890.000000"}).volume

    assert type(volume) is int
    assert volume == 12345678901234567890


# Values the kinds can't read raise naming the field

FIELDS = [("price", "a decimal number"), ("volume", "a whole number")]


def expected_message(field: str, description: str) -> str:
    return rf"^SampleNumbers\.{field}: expected {description}; {re.escape(ANSWER_CLAUSE)}$"


@pytest.mark.parametrize(("field", "description"), FIELDS)
@pytest.mark.parametrize("sent", ["abc", "1,000", "$5", " ", "1_000", "١٢", " 5 ", "5\n"])
def test_a_malformed_string_raises_naming_the_field(field: str, description: str, sent: str):
    with pytest.raises(UnreadableFieldError, match=expected_message(field, description)):
        build(SampleNumbers, {field: sent})


@pytest.mark.parametrize("context", [default_context, invalid_operation_untrapped])
@pytest.mark.parametrize(("field", "description"), FIELDS)
@pytest.mark.parametrize(
    "sent",
    ["NaN", "sNaN", "Infinity", "-inf", float("nan"), float("inf"), Decimal("NaN")],
    ids=[
        "str-nan",
        "str-snan",
        "str-infinity",
        "str-minus-inf",
        "float-nan",
        "float-inf",
        "dec-nan",
    ],
)
def test_a_non_finite_value_raises_naming_the_field(
    context: Context, field: str, description: str, sent: object
):
    with (
        context(),
        pytest.raises(UnreadableFieldError, match=expected_message(field, description)),
    ):
        build(SampleNumbers, {field: sent})


@pytest.mark.parametrize("context", [default_context, invalid_operation_untrapped])
@pytest.mark.parametrize(("field", "description"), FIELDS)
def test_an_exponent_past_decimals_range_raises_and_leaves_the_callers_flags_clear(
    context: Context, field: str, description: str
):
    with context(), decimal.localcontext() as caller:
        caller.clear_flags()
        with pytest.raises(UnreadableFieldError, match=expected_message(field, description)):
            build(SampleNumbers, {field: "1E+99999999999999999999"})

    assert not any(caller.flags.values()), caller.flags


# Unbounded, int() of "1E+999999" takes seconds, so the time limit fails a number refused
# only after its digits are built.
@pytest.mark.parametrize(
    "sent",
    [
        "1E+999999",
        "-1E+999999",
        "1E-999999",
        "0E-999999",
        Decimal("1E+999999999"),
        Decimal("1E-999999999"),
        "1E+1001",
        "-9.9E+1001",
        "1E-1001",
    ],
    ids=[
        "str-huge",
        "str-minus-huge",
        "str-tiny",
        "str-zero-tiny",
        "dec-huge",
        "dec-tiny",
        "str-past-edge-up",
        "str-minus-past-edge-up",
        "str-past-edge-down",
    ],
)
def test_a_number_whose_exponent_is_past_1000_raises_at_once(sent: object):
    start = time.perf_counter()
    with pytest.raises(UnreadableFieldError, match=expected_message("price", "a decimal number")):
        build(SampleNumbers, {"price": sent})

    assert time.perf_counter() - start < 1


@pytest.mark.parametrize(
    "written",
    [
        "1E+1000",
        "-9.9E+1000",
        "1E-1000",
        "9" * 101,
        "0." + "0" * 100 + "1",
        "0.01" + "0" * 120,
        "9" * 1000 + "." + "9" * 1000,
    ],
    ids=[
        "edge-up",
        "minus-edge-up",
        "edge-down",
        "101-digits",
        "101-places",
        "trailing-zeros",
        "1000-digits-each-side",
    ],
)
def test_a_long_number_whose_exponent_is_within_1000_reads(written: str):
    price = build(SampleNumbers, {"price": written}).price

    assert price == Decimal(written)
    assert str(price) == str(Decimal(written))


@pytest.mark.parametrize(("field", "description"), FIELDS)
@pytest.mark.parametrize("sent", [True, False, {}, []], ids=["true", "false", "object", "list"])
def test_a_boolean_object_or_list_raises_naming_the_field(
    field: str, description: str, sent: object
):
    with pytest.raises(UnreadableFieldError, match=expected_message(field, description)):
        build(SampleNumbers, {field: sent})


@pytest.mark.parametrize("sent", ["1234.5", 1234.5, "0.000001", Decimal("0.1")])
def test_a_count_with_a_fractional_part_raises_naming_the_field(sent: object):
    with pytest.raises(UnreadableFieldError, match=expected_message("volume", "a whole number")):
        build(SampleNumbers, {"volume": sent})


# Unbounded, int() of "1E+999999" takes seconds, so the time limit fails a count refused
# only after it is built; a larger exponent would hang the test instead.
@pytest.mark.parametrize(
    "sent",
    ["1E+999999", Decimal("1E+999999"), "-1E+1001", 10**1001],
    ids=["str-huge-exponent", "decimal-huge-exponent", "str-past-edge", "int-past-edge"],
)
def test_a_count_whose_exponent_is_past_1000_raises_without_building_it(sent: object):
    start = time.perf_counter()
    with pytest.raises(UnreadableFieldError, match=expected_message("volume", "a whole number")):
        build(SampleNumbers, {"volume": sent})

    assert time.perf_counter() - start < 1


@pytest.mark.parametrize(
    ("sent", "expected"),
    [("1E+1000", 10**1000), ("-1E+1000", -(10**1000)), ("9" * 101, 10**101 - 1)],
    ids=["edge", "minus-edge", "101-digits"],
)
def test_a_long_count_whose_exponent_is_within_1000_reads(sent: str, expected: int):
    assert build(SampleNumbers, {"volume": sent}).volume == expected


# Missing, null and "" read None


@pytest.mark.parametrize("field", ["price", "volume"])
@pytest.mark.parametrize("absent", [REMOVED, None, ""], ids=["missing", "null", "empty"])
def test_missing_null_and_empty_read_none(field: str, absent: object):
    payload: dict[str, object] = {} if absent is REMOVED else {field: absent}

    assert getattr(build(SampleNumbers, payload), field) is None
