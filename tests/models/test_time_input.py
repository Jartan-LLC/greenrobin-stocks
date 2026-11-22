"""The caller date and time input rule: accepted and refused forms of a calendar day and of
a point in time, and the text each is sent as.
"""

import ast
import datetime
import inspect
import sys
import typing

import pytest

import greenrobin_stocks
import greenrobin_stocks._models as models_slot
from greenrobin_stocks._models import time_input
from greenrobin_stocks._models.time_input import check_day, check_instant, day_text

pytestmark = pytest.mark.unit

UTC = datetime.UTC
EASTERN = datetime.timezone(datetime.timedelta(hours=-5))
KOLKATA = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
# Naive on purpose: both checks are tested on a datetime without a time zone.
NAIVE = datetime.datetime(2026, 11, 20, 9, 30)  # noqa: DTZ001


class DateSub(datetime.date):
    pass


class DateTimeSub(datetime.datetime):
    pass


class OwnReplace(datetime.datetime):
    """A datetime subclass whose own ``replace`` the checks must not call."""

    def replace(self, *args: typing.Any, **kwargs: typing.Any) -> typing.Self:
        msg = "the subclass's replace was called"
        raise AssertionError(msg)


class StrSub(str):
    __slots__ = ()


class NoOffset(datetime.tzinfo):
    """A tzinfo whose ``utcoffset`` is ``None``, which leaves a datetime naive."""

    def utcoffset(self, dt: datetime.datetime | None) -> datetime.timedelta | None:
        return None

    def dst(self, dt: datetime.datetime | None) -> datetime.timedelta | None:
        return None

    def tzname(self, dt: datetime.datetime | None) -> str | None:
        return None


OTHER_TYPES = [
    pytest.param(True, id="True"),
    pytest.param(False, id="False"),
    pytest.param(20261120, id="int"),
    pytest.param(1_700_000_000.0, id="float"),
    pytest.param(None, id="None"),
    pytest.param(b"2026-11-20", id="bytes"),
    pytest.param(datetime.time(9, 30), id="time"),
    pytest.param(["2026-11-20"], id="list"),
]


def assert_not_chained(exc: BaseException) -> None:
    assert exc.__cause__ is None
    assert exc.__context__ is None or exc.__suppress_context__


# check_day: accepted forms


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(datetime.date(2026, 11, 20), datetime.date(2026, 11, 20), id="date"),
        pytest.param(DateSub(2026, 11, 20), datetime.date(2026, 11, 20), id="date-subclass"),
        pytest.param("2026-11-20", datetime.date(2026, 11, 20), id="str"),
        pytest.param(StrSub("2026-11-20"), datetime.date(2026, 11, 20), id="str-subclass"),
        pytest.param("2028-02-29", datetime.date(2028, 2, 29), id="leap-day"),
        pytest.param("2000-02-29", datetime.date(2000, 2, 29), id="leap-day-400"),
        pytest.param("1969-07-20", datetime.date(1969, 7, 20), id="before-1970"),
        pytest.param("0001-01-01", datetime.date(1, 1, 1), id="first-day"),
        pytest.param("9999-12-31", datetime.date(9999, 12, 31), id="last-day"),
        pytest.param(datetime.date(1969, 7, 20), datetime.date(1969, 7, 20), id="date-before-1970"),
    ],
)
def test_check_day_accepts(value: object, expected: datetime.date) -> None:
    result = check_day(value, "date")

    assert type(result) is datetime.date
    assert result == expected


# check_day: refused forms


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(NAIVE, id="naive-datetime"),
        pytest.param(datetime.datetime(2026, 11, 20, tzinfo=UTC), id="aware-datetime"),
        pytest.param(DateTimeSub(2026, 11, 20, tzinfo=UTC), id="datetime-subclass"),
    ],
)
def test_check_day_refuses_a_datetime(value: datetime.datetime) -> None:
    with pytest.raises(TypeError) as info:
        check_day(value, "expiration_date")

    message = str(info.value)
    assert type(info.value) is TypeError
    assert message.startswith("expiration_date must be a datetime.date or a str written YYYY-MM-DD")
    assert ".date()" in message
    assert "time zone" in message


@pytest.mark.parametrize("value", OTHER_TYPES)
def test_check_day_refuses_other_types(value: object) -> None:
    with pytest.raises(TypeError) as info:
        check_day(value, "expiration_date")

    assert type(info.value) is TypeError
    assert str(info.value) == (
        "expiration_date must be a datetime.date or a str written YYYY-MM-DD, "
        f"not {type(value).__name__}"
    )


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("2026-02-29", id="not-a-leap-year"),
        pytest.param("1900-02-29", id="century-not-leap"),
        pytest.param("2026-04-31", id="day-31-in-30-day-month"),
        pytest.param("2026-13-01", id="month-13"),
        pytest.param("2026-00-10", id="month-0"),
        pytest.param("2026-11-00", id="day-0"),
        pytest.param("0000-01-01", id="year-0"),
    ],
)
def test_check_day_refuses_an_impossible_day(value: str) -> None:
    with pytest.raises(ValueError, match="expiration_date") as info:
        check_day(value, "expiration_date")

    assert type(info.value) is ValueError
    assert str(info.value) == (
        f"expiration_date must be a calendar day written YYYY-MM-DD, not {value!r}"
    )
    assert_not_chained(info.value)


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("", id="empty"),
        pytest.param("20261120", id="basic-form"),
        pytest.param("2026-1-20", id="one-digit-month"),
        pytest.param("26-11-20", id="two-digit-year"),
        pytest.param("2026/11/20", id="slashes"),
        pytest.param(" 2026-11-20", id="leading-space"),
        pytest.param("2026-11-20\n", id="trailing-newline"),
        pytest.param("2026-11-20T00:00:00Z", id="timestamp"),
        pytest.param("2026-W47-5", id="week-date"),
        pytest.param("+2026-11-20", id="sign"),
        pytest.param("２０２６-11-20", id="fullwidth-digits"),  # noqa: RUF001
        pytest.param("२०२६-11-20", id="devanagari-digits"),
    ],
)
def test_check_day_refuses_another_form(value: str) -> None:
    with pytest.raises(ValueError, match="date") as info:
        check_day(value, "date")

    assert type(info.value) is ValueError
    assert str(info.value) == f"date must be a calendar day written YYYY-MM-DD, not {value!r}"
    assert_not_chained(info.value)


# day_text


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        pytest.param(datetime.date(2026, 1, 2), "2026-01-02", id="padded"),
        pytest.param(datetime.date(2028, 2, 29), "2028-02-29", id="leap-day"),
        pytest.param(datetime.date(1969, 7, 20), "1969-07-20", id="before-1970"),
        pytest.param(datetime.date(5, 1, 2), "0005-01-02", id="year-5"),
        pytest.param(DateSub(2026, 11, 20), "2026-11-20", id="date-subclass"),
    ],
)
def test_day_text(day: datetime.date, expected: str) -> None:
    assert day_text(day) == expected


@pytest.mark.parametrize("text", ["2026-11-20", "1969-07-20", "2028-02-29", "0001-01-01"])
def test_day_round_trip(text: str) -> None:
    assert day_text(check_day(text, "date")) == text


# check_instant: datetimes


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(
            datetime.datetime(2026, 11, 20, 14, 30, tzinfo=UTC),
            "2026-11-20T14:30:00Z",
            id="utc",
        ),
        pytest.param(
            datetime.datetime(2026, 11, 20, 9, 30, tzinfo=EASTERN),
            "2026-11-20T14:30:00Z",
            id="minus-5-to-utc",
        ),
        pytest.param(
            datetime.datetime(2026, 11, 20, 20, 0, tzinfo=KOLKATA),
            "2026-11-20T14:30:00Z",
            id="plus-5-30-to-utc",
        ),
        pytest.param(
            datetime.datetime(2026, 11, 20, 21, 0, tzinfo=EASTERN),
            "2026-11-21T02:00:00Z",
            id="next-utc-day",
        ),
        pytest.param(
            datetime.datetime(2028, 2, 29, 12, 0, tzinfo=UTC),
            "2028-02-29T12:00:00Z",
            id="leap-day",
        ),
        pytest.param(
            datetime.datetime(1969, 7, 20, 20, 17, 40, tzinfo=UTC),
            "1969-07-20T20:17:40Z",
            id="before-1970",
        ),
        pytest.param(
            datetime.datetime(2026, 11, 20, 14, 30, 5, 250000, tzinfo=UTC),
            "2026-11-20T14:30:05.250000Z",
            id="microseconds-kept",
        ),
        pytest.param(
            datetime.datetime(2026, 11, 20, 14, 30, 5, 1, tzinfo=UTC),
            "2026-11-20T14:30:05.000001Z",
            id="one-microsecond",
        ),
        pytest.param(
            DateTimeSub(2026, 11, 20, 9, 30, tzinfo=EASTERN),
            "2026-11-20T14:30:00Z",
            id="datetime-subclass",
        ),
        pytest.param(
            OwnReplace(2026, 11, 20, 9, 30, tzinfo=EASTERN),
            "2026-11-20T14:30:00Z",
            id="datetime-subclass-own-replace",
        ),
        pytest.param(
            datetime.datetime(5, 1, 2, 3, 4, 5, tzinfo=UTC),
            "0005-01-02T03:04:05Z",
            id="year-5",
        ),
    ],
)
def test_check_instant_writes_an_aware_datetime_in_utc(
    value: datetime.datetime, expected: str
) -> None:
    result = check_instant(value, "start_date")

    assert type(result) is str
    assert result == expected


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(NAIVE, id="naive"),
        pytest.param(DateTimeSub(2026, 11, 20, 9, 30), id="naive-subclass"),
        pytest.param(
            datetime.datetime(2026, 11, 20, tzinfo=NoOffset()), id="tzinfo-without-offset"
        ),
    ],
)
def test_check_instant_refuses_a_naive_datetime(value: datetime.datetime) -> None:
    with pytest.raises(TypeError) as info:
        check_instant(value, "start_date")

    message = str(info.value)
    assert type(info.value) is TypeError
    assert message.startswith(
        "start_date must be a datetime with a time zone, not a naive datetime"
    )
    assert "tzinfo" in message


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(datetime.datetime(1, 1, 1, tzinfo=KOLKATA), id="before-year-1"),
        pytest.param(datetime.datetime(9999, 12, 31, 23, tzinfo=EASTERN), id="after-year-9999"),
    ],
)
def test_check_instant_refuses_a_datetime_outside_utc_years(value: datetime.datetime) -> None:
    with pytest.raises(ValueError, match="start_date") as info:
        check_instant(value, "start_date")

    assert type(info.value) is ValueError
    assert str(info.value) == "start_date must fall within the years 1 to 9999 in UTC"
    assert_not_chained(info.value)


# check_instant: dates and strings


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(datetime.date(2026, 11, 20), "2026-11-20T00:00:00Z", id="date"),
        pytest.param(DateSub(2026, 11, 20), "2026-11-20T00:00:00Z", id="date-subclass"),
        pytest.param(datetime.date(2028, 2, 29), "2028-02-29T00:00:00Z", id="leap-day"),
        pytest.param(datetime.date(1969, 7, 20), "1969-07-20T00:00:00Z", id="before-1970"),
    ],
)
def test_check_instant_reads_a_date_as_midnight_utc(value: datetime.date, expected: str) -> None:
    assert check_instant(value, "start_date") == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param("2026-11-20T14:30:00Z", "2026-11-20T14:30:00Z", id="utc-form"),
        pytest.param("2026-11-20T09:30:00-05:00", "2026-11-20T09:30:00-05:00", id="offset-form"),
        pytest.param("2026-11-20", "2026-11-20", id="date-form"),
        pytest.param(" 2026-11-20T14:30:00Z\n", "2026-11-20T14:30:00Z", id="stripped"),
        pytest.param(StrSub("2026-11-20"), "2026-11-20", id="str-subclass"),
    ],
)
def test_check_instant_sends_a_string_as_given(value: str, expected: str) -> None:
    result = check_instant(value, "start_date")

    assert type(result) is str
    assert result == expected


@pytest.mark.parametrize("value", ["", " ", "\t\n"])
def test_check_instant_refuses_an_empty_or_blank_string(value: str) -> None:
    with pytest.raises(ValueError, match="start_date") as info:
        check_instant(value, "start_date")

    assert type(info.value) is ValueError
    assert str(info.value) == "start_date must not be empty or blank"


@pytest.mark.parametrize("value", OTHER_TYPES)
def test_check_instant_refuses_other_types(value: object) -> None:
    with pytest.raises(TypeError) as info:
        check_instant(value, "start_date")

    assert type(info.value) is TypeError
    assert str(info.value) == (
        "start_date must be a datetime with a time zone, a datetime.date or a str, "
        f"not {type(value).__name__}"
    )


# The contract, privacy and imports


def test_contract() -> None:
    for check, returns in ((check_day, datetime.date), (check_instant, str)):
        parameters = inspect.signature(check).parameters
        assert list(parameters) == ["value", "name"]
        for parameter in parameters.values():
            assert parameter.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
            assert parameter.default is inspect.Parameter.empty
        assert typing.get_type_hints(check) == {"value": object, "name": str, "return": returns}
    assert typing.get_type_hints(day_text) == {"day": datetime.date, "return": str}


def test_private() -> None:
    for name in ("check_day", "check_instant", "day_text", "parse_day"):
        assert name not in greenrobin_stocks.__all__
        assert name not in vars(greenrobin_stocks)
        assert name not in vars(models_slot)


def test_imports_stdlib_only() -> None:
    tree = ast.parse(inspect.getsource(time_input))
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
