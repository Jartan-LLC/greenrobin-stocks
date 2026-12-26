"""The id, state, boolean, date, timestamp and area-conversion kinds, proved on a sample
model: no test here makes a request or needs a client.
"""

import datetime
import enum
import re
import traceback
from collections.abc import Callable
from fractions import Fraction
from typing import Any

import pytest

from greenrobin_stocks._models.base import (
    Model,
    UnreadableFieldError,
    build,
    converted_field,
    state_field,
)
from tests.models.value_fields_support import ID, SampleOrder, SampleOrderState, parse_ratio
from tests.support import ANSWER_CLAUSE, REMOVED

pytestmark = pytest.mark.unit

MARKER = "SAMPLE-MARKER-c41d"
UTC = datetime.UTC


VALUE_FIELDS = ["id", "state", "cancelled", "date", "created_at", "ratio"]


def read(field: str, value: object) -> object:
    return getattr(build(SampleOrder, {field: value}), field)


def refuses(field: str, value: object, expected: str) -> None:
    message = f"SampleOrder.{field}: expected {expected}; {ANSWER_CLAUSE}"
    with pytest.raises(UnreadableFieldError) as info:
        build(SampleOrder, {field: value})
    assert str(info.value) == message


# An id is a hyphenated UUID, read as sent


@pytest.mark.parametrize("value", [ID, ID.upper()], ids=["lower", "upper"])
def test_a_hyphenated_uuid_reads_as_sent(value: str):
    assert read("id", value) == value


@pytest.mark.parametrize(
    "value",
    [
        ID.replace("-", ""),
        "{" + ID + "}",
        "urn:uuid:" + ID,
        ID[:-1],
        ID + "0",
        "g" + ID[1:],
        ID + "\n",
        "\u0660" + ID[1:],
        5,
    ],
    ids=[
        "no-hyphens",
        "braces",
        "urn",
        "35-chars",
        "37-chars",
        "g-digit",
        "newline",
        "non-ascii",
        "number",
    ],
)
def test_an_id_that_is_not_a_hyphenated_uuid_raises(value: object):
    refuses("id", value, "a hyphenated UUID")


# A state reads the declared member for the exact string sent


def test_a_declared_state_reads_its_member():
    assert read("state", "filled") is SampleOrderState.FILLED
    assert read("state", "cancelled") is SampleOrderState.CANCELLED


@pytest.mark.parametrize("value", ["queued", "Filled", "filled ", 1, True])
def test_an_undeclared_state_raises(value: object):
    refuses("state", value, "one of the SampleOrderState values")


class SampleLenientState(enum.Enum):
    FILLED = "filled"

    @classmethod
    def _missing_(cls, value: object) -> "SampleLenientState":
        return cls.FILLED


def test_an_enums_missing_hook_does_not_widen_the_declared_states():
    class Lenient(Model):
        state: SampleLenientState | None = state_field(SampleLenientState)

    assert SampleLenientState("queued") is SampleLenientState.FILLED
    with pytest.raises(
        UnreadableFieldError,
        match=rf"^Lenient\.state: expected one of the SampleLenientState values; {re.escape(ANSWER_CLAUSE)}$",
    ):
        build(Lenient, {"state": "queued"})


class SampleNumberedState(enum.Enum):
    FILLED = 1


class SampleAliasedState(enum.Enum):
    FILLED = "filled"
    DONE = "filled"  # noqa: PIE796 -- the alias under test


@pytest.mark.parametrize(
    ("states", "reason"),
    [
        (int, "is not an enum.Enum subclass"),
        ("filled", "is not an enum.Enum subclass"),
        (SampleNumberedState, "SampleNumberedState.FILLED's value is not a str"),
        (SampleAliasedState, "SampleAliasedState has two names for one value"),
    ],
    ids=["not-an-enum", "not-a-class", "int-value", "alias"],
)
def test_a_bad_state_type_is_refused_when_the_class_is_defined(states: Any, reason: str):
    with pytest.raises(TypeError, match=r"^Bad\.state: ") as info:

        class Bad(Model):  # pyright: ignore[reportUnusedClass]
            state: Any = state_field(states)

    assert reason in str(info.value)


# A boolean reads only a JSON boolean


@pytest.mark.parametrize("value", [True, False])
def test_a_json_boolean_reads_as_itself(value: bool):
    assert read("cancelled", value) is value


@pytest.mark.parametrize("value", ["true", "false", 0, 1, "1", 1.0])
def test_a_value_that_is_not_a_json_boolean_raises(value: object):
    refuses("cancelled", value, "true or false")


# A date is YYYY-MM-DD


def test_a_date_reads_as_a_date():
    value = read("date", "2026-11-16")

    assert type(value) is datetime.date
    assert value == datetime.date(2026, 11, 16)


@pytest.mark.parametrize(
    "value",
    [
        "2026-13-01",
        "2026-02-30",
        "11/16/2026",
        "2026-11-16T14:30:00Z",
        "2026-11-16\n",
        "2026-W47-1",
        "\u0662\u0660\u0662\u0666-11-16",
        20261116,
        "20261116",
    ],
)
def test_a_value_that_is_not_a_date_raises(value: object):
    refuses("date", value, "a date (YYYY-MM-DD)")


# A timestamp keeps its offset, and the offset bounds


@pytest.mark.parametrize(
    ("value", "iso", "offset"),
    [
        ("2026-11-16T14:30:00Z", "2026-11-16T14:30:00+00:00", 0),
        ("2026-11-16T14:30:00.123Z", "2026-11-16T14:30:00.123000+00:00", 0),
        ("2026-11-16T14:30:00.123456+00:00", "2026-11-16T14:30:00.123456+00:00", 0),
        ("2026-11-16T09:30:00-05:00", "2026-11-16T09:30:00-05:00", -5),
    ],
)
def test_a_timestamp_reads_an_aware_datetime_keeping_its_offset(value: str, iso: str, offset: int):
    read_value = read("created_at", value)

    assert isinstance(read_value, datetime.datetime)
    assert read_value.isoformat() == iso
    assert read_value.utcoffset() == datetime.timedelta(hours=offset)
    assert read_value.replace(microsecond=0) == datetime.datetime(2026, 11, 16, 14, 30, tzinfo=UTC)


def test_z_reads_as_utc():
    value = read("created_at", "2026-11-16T14:30:00Z")

    assert isinstance(value, datetime.datetime)
    assert value.tzinfo is UTC


@pytest.mark.parametrize("digits", ["1234567", "12345678", "123456789"])
def test_digits_past_the_microsecond_are_dropped_and_raw_keeps_them(digits: str):
    sent = f"2026-11-16T14:30:00.{digits}Z"

    order = build(SampleOrder, {"created_at": sent})

    assert order.created_at == datetime.datetime(2026, 11, 16, 14, 30, 0, 123456, tzinfo=UTC)
    assert order.raw["created_at"] == sent


@pytest.mark.parametrize(
    ("offset", "delta"),
    [
        ("+23:59", datetime.timedelta(hours=23, minutes=59)),
        ("-23:59", -datetime.timedelta(hours=23, minutes=59)),
        ("+05:30", datetime.timedelta(hours=5, minutes=30)),
    ],
)
def test_an_offset_within_bounds_reads_as_that_offset(offset: str, delta: datetime.timedelta):
    value = read("created_at", f"2026-11-16T14:30:00{offset}")

    assert isinstance(value, datetime.datetime)
    assert value.utcoffset() == delta


@pytest.mark.parametrize(
    "value",
    [
        "2026-11-16T14:30:00",
        "2026-11-16",
        "not a time",
        5,
        "2026-11-16 14:30:00Z",
        "2026-11-16T14:30:00+24:00",
        "2026-11-16T14:30:00+05:75",
        "2026-11-16T14:30:00+05:60",
        "2026-11-16T14:30:00-24:00",
        "2026-11-16T14:30:00+0500",
        "2026-11-16T14:30:00z",
        "2026-11-16T14:30:00.Z",
        "2026-11-16T14:30:00.1234567890Z",
        "2026-11-16T24:00:00Z",
        "2026-13-16T14:30:00Z",
        "2026-11-16T14:30:00Z\n",
        "2026-11-16T14:30:00.\u0661Z",
    ],
    ids=[
        "no-zone",
        "date-only",
        "not-a-time",
        "number",
        "space-separator",
        "offset-hours-24",
        "offset-minutes-75",
        "offset-minutes-60",
        "negative-offset-hours-24",
        "offset-without-colon",
        "lower-case-z",
        "dot-without-digits",
        "ten-digits",
        "hour-24",
        "month-13",
        "newline",
        "non-ascii-digit",
    ],
)
def test_a_value_that_is_not_a_timestamp_with_a_zone_raises(value: object):
    refuses("created_at", value, "a timestamp with a time zone")


# A conversion an area declares itself


def test_an_area_conversion_reads_what_it_returns():
    value = read("ratio", "3/4")

    assert type(value) is Fraction
    assert value == Fraction(3, 4)


@pytest.mark.parametrize("absent", [REMOVED, None, ""], ids=["missing", "null", "empty"])
def test_an_absent_value_reads_none_without_calling_the_conversion(absent: object):
    calls: list[object] = []

    def record(value: object) -> object:
        calls.append(value)
        return value

    class Recorded(Model):
        ratio: object = converted_field(record, "a recorded ratio")

    assert build(Recorded, {"ratio": "3/4"}).ratio == "3/4"
    assert calls == ["3/4"]
    calls.clear()

    order = build(Recorded, {} if absent is REMOVED else {"ratio": absent})

    assert order.ratio is None
    assert calls == []


def test_a_failing_conversion_raises_without_the_value():
    with pytest.raises(ValueError, match=MARKER):
        parse_ratio(MARKER)

    with pytest.raises(UnreadableFieldError) as info:
        build(SampleOrder, {"ratio": MARKER})
    exc = info.value

    assert str(exc) == f"SampleOrder.ratio: expected a ratio such as 3/4; {ANSWER_CLAUSE}"
    assert exc.args == (str(exc),)
    assert MARKER not in repr(exc.args)
    assert MARKER not in "".join(traceback.format_exception(exc))
    assert exc.__cause__ is None
    assert exc.__context__ is None


def sample_reader_name(value: str) -> Fraction:
    return Fraction(value)


class SampleReaderName:
    def __call__(self, value: str) -> Fraction:
        return Fraction(value)


def sample_reader_lambda() -> Callable[[str], Fraction]:
    return lambda value: Fraction(value.strip())


CONVERSIONS = [
    pytest.param(sample_reader_name, id="function"),
    pytest.param(SampleReaderName(), id="callable-object"),
    pytest.param(sample_reader_lambda(), id="lambda"),
]


@pytest.mark.parametrize("convert", CONVERSIONS)
def test_a_refused_value_names_the_description_not_the_conversion(convert: Any):
    class Described(Model):
        ratio: Fraction | None = converted_field(convert, "a sample ratio")

    assert build(Described, {"ratio": "3/4"}).ratio == Fraction(3, 4)
    with pytest.raises(UnreadableFieldError) as info:
        build(Described, {"ratio": "x"})

    assert str(info.value) == f"Described.ratio: expected a sample ratio; {ANSWER_CLAUSE}"
    name = getattr(convert, "__qualname__", None) or type(convert).__qualname__
    assert name not in str(info.value)


def test_a_conversion_without_a_description_is_refused():
    with pytest.raises(TypeError, match="description"):
        converted_field(sample_reader_name)  # pyright: ignore[reportCallIssue]


# Each kind, missing, null or "", reads None


@pytest.mark.parametrize("field", VALUE_FIELDS)
@pytest.mark.parametrize("absent", [REMOVED, None, ""], ids=["missing", "null", "empty"])
def test_missing_null_and_empty_read_none(field: str, absent: object):
    order = build(SampleOrder, {} if absent is REMOVED else {field: absent})

    assert getattr(order, field) is None


def test_the_value_fields_follow_the_inherited_ones():
    order = build(
        SampleOrder,
        {"symbol": "ABCD", "id": ID, "state": "filled", "cancelled": False, "date": "2026-11-16"},
    )

    assert (order.symbol, order.id, order.state, order.cancelled, order.date) == (
        "ABCD",
        ID,
        SampleOrderState.FILLED,
        False,
        datetime.date(2026, 11, 16),
    )
