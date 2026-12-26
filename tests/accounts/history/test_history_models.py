"""The chart read as models: the series, its span list, its points and their amounts.

The cases through the method run on ``Client`` and ``AsyncClient``, reading the default
account, whose chart the synthetic answer is. The builder's and the epoch reader's own cases
call them directly, since only there can a test hold the received objects whose identity
``.raw`` keeps.
"""

import datetime
import math
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    Money,
    PortfolioHistoricalPoint,
    PortfolioHistoricalSeries,
    PortfolioHistoricalSpan,
    PortfolioHistoricalSpanSet,
    UnreadableFieldError,
)
from greenrobin_stocks._accounts._history.models import read_epoch_seconds, series_from_answer
from greenrobin_stocks._models.base import build
from tests.accounts.history.support import (
    AMOUNTS,
    DEFAULT,
    POINT_FIELDS,
    SERIES_FIELDS,
    chart,
    listing,
    received_points,
    register_history,
    register_listing,
)
from tests.conftest import HttpMock
from tests.declared_keys import assert_kept_in_raw
from tests.support import ANSWER_CLAUSE, REMOVED, edited

pytestmark = pytest.mark.unit

ABSENT_FORMS = [
    pytest.param(REMOVED, id="absent"),
    pytest.param(None, id="null"),
    pytest.param("", id="empty"),
]
# The fourth point, the first of the second segment: its index counts across segments.
POINT = 3


def read(client: Client, http: HttpMock, answer: Any) -> PortfolioHistoricalSeries:
    register_listing(http, listing())
    register_history(http, DEFAULT, json=answer)
    return client.get_historical_portfolio()


def at(answer: dict[str, Any], index: int) -> dict[str, Any]:
    """The answer's point ``index``, counted across segments, to edit in place."""
    return received_points(answer)[index]


def points_of(series: PortfolioHistoricalSeries) -> list[PortfolioHistoricalPoint]:
    assert series.points is not None
    return series.points


def utc(seconds: float) -> datetime.datetime:
    return datetime.datetime.fromtimestamp(seconds, tz=datetime.UTC)


# The series' declared fields and its span list


def test_every_declared_series_field_holds_the_answers_value(client: Client, http: HttpMock):
    answer = chart()

    series = read(client, http, chart())

    assert series.id == answer["id"]
    assert series.account_number == "910000001"
    assert (series.display_span, series.chart_type, series.chart_style) == (
        "week",
        "historical_portfolio",
        "PERFORMANCE",
    )
    assert series.display_currency == "USD"
    assert (series.include_all_hours, series.is_for_widget, series.is_privacy_enabled) == (
        True,
        False,
        False,
    )
    assert series.page_direction == answer["page_direction"]
    assert type(series.spans) is PortfolioHistoricalSpanSet
    assert series.spans.raw == answer["spans"]
    assert series.spans.default_selected_index == 1
    assert series.spans.available_spans is not None
    assert all(type(entry) is PortfolioHistoricalSpan for entry in series.spans.available_spans)
    assert [
        (entry.query_value, entry.display_value, entry.has_blinking_dot)
        for entry in series.spans.available_spans
    ] == [
        (entry["query_value"], entry["display_value"], entry["has_blinking_dot"])
        for entry in answer["spans"]["available_spans"]
    ]


# The read refuses a chart naming no account, so ``account_number`` is read by the builder alone.
@pytest.mark.parametrize("form", ABSENT_FORMS)
@pytest.mark.parametrize(
    "name", [name for name in SERIES_FIELDS if name not in {"points", "account_number"}]
)
def test_an_absent_series_field_reads_none(client: Client, http: HttpMock, name: str, form: object):
    series = read(client, http, edited(chart(), **{name: form}))

    assert getattr(series, name) is None


@pytest.mark.parametrize("form", ABSENT_FORMS)
def test_an_absent_account_number_reads_none_in_the_builder(form: object):
    answer = edited(chart(), account_number=form)

    series = series_from_answer(answer, received_points(answer))

    assert series.account_number is None


def test_the_keys_left_in_raw_are_not_attributes(client: Client, http: HttpMock):
    series = read(client, http, chart())
    point = points_of(series)[0]

    assert series.raw["default_display"] == chart()["default_display"]
    for name in ("lines", "default_display", "overlays", "benchmark_ids"):
        with pytest.raises(AttributeError):
            getattr(series, name)
    assert point.raw["cursor_data"] == at(chart(), 0)["cursor_data"]
    with pytest.raises(AttributeError):
        getattr(point, "cursor_data")  # noqa: B009 -- the name isn't declared


# The keys the live reads saw only null or empty, named in the class docstring.
SERIES_NULL_OR_EMPTY: dict[str, object] = {
    "benchmark_ids": [],
    "is_smoothing_enabled": None,
    "legend_data": None,
    "line_ordering": [],
    "performance_baseline": None,
    "title": "",
    "weight": None,
}


def test_the_null_or_empty_keys_stay_in_raw_named_in_the_docstring():
    series = build(PortfolioHistoricalSeries, SERIES_NULL_OR_EMPTY)

    assert_kept_in_raw(PortfolioHistoricalSeries, series, SERIES_NULL_OR_EMPTY)


# The points: every point of the returns line, in order, with .raw the point as received


def test_the_points_are_every_returns_point_in_order_across_segments(
    client: Client, http: HttpMock
):
    expected = received_points(chart())

    points = points_of(read(client, http, chart()))

    assert all(type(point) is PortfolioHistoricalPoint for point in points)
    assert [point.raw for point in points] == expected
    assert [point.timestamp for point in points] == [utc(point["timestamp"]) for point in expected]


def test_the_series_raw_is_the_answer_as_received(client: Client, http: HttpMock):
    series = read(client, http, chart())

    assert series.raw == chart()
    assert "points" not in series.raw


def test_x_and_y_read_as_decimals_of_their_written_values(client: Client, http: HttpMock):
    expected = received_points(chart())

    points = points_of(read(client, http, chart()))

    for point, written in zip(points, expected, strict=True):
        assert type(point.x) is Decimal
        assert type(point.y) is Decimal
        assert (point.x, point.y) == (Decimal(str(written["x"])), Decimal(str(written["y"])))


@pytest.mark.parametrize("name", AMOUNTS)
def test_each_amount_is_a_money_model_of_the_received_object(
    client: Client, http: HttpMock, name: str
):
    expected = [
        point["cursor_data"]["price_chart_data"][name] for point in received_points(chart())
    ]

    points = points_of(read(client, http, chart()))

    for point, written in zip(points, expected, strict=True):
        amount = getattr(point, name)
        assert type(amount) is Money
        assert type(amount.amount) is Decimal
        assert amount.amount == Decimal(written["amount"])
        assert (amount.currency_code, amount.currency_id) == (
            written["currency_code"],
            written["currency_id"],
        )
        assert amount.raw == written


def test_an_extra_key_stays_in_raw(client: Client, http: HttpMock):
    answer = chart()
    answer["extra_top"] = "synthetic"
    at(answer, POINT)["extra_point"] = "synthetic"
    at(answer, POINT)["cursor_data"]["price_chart_data"]["dollar_value"]["extra"] = "synthetic"

    series = read(client, http, answer)
    point = points_of(series)[POINT]

    assert series.raw["extra_top"] == "synthetic"
    assert point.raw["extra_point"] == "synthetic"
    assert point.dollar_value is not None
    assert point.dollar_value.raw["extra"] == "synthetic"


# Absent values read None, at each level


@pytest.mark.parametrize("form", ABSENT_FORMS)
@pytest.mark.parametrize("name", ["timestamp", "x", "y"])
def test_an_absent_point_value_reads_none(client: Client, http: HttpMock, name: str, form: object):
    answer = chart()
    edited(at(answer, POINT), **{name: form})

    points = points_of(read(client, http, answer))

    assert getattr(points[POINT], name) is None
    assert getattr(points[0], name) is not None


@pytest.mark.parametrize("form", ABSENT_FORMS)
@pytest.mark.parametrize("level", ["cursor_data", "price_chart_data"])
def test_an_absent_level_above_the_amounts_reads_every_amount_none(
    client: Client, http: HttpMock, level: str, form: object
):
    answer = chart()
    point = at(answer, POINT)
    edited(point if level == "cursor_data" else point["cursor_data"], **{level: form})

    points = points_of(read(client, http, answer))

    assert [getattr(points[POINT], name) for name in AMOUNTS] == [None, None, None]
    assert all(getattr(points[0], name) is not None for name in AMOUNTS)


@pytest.mark.parametrize("form", ABSENT_FORMS)
@pytest.mark.parametrize("name", AMOUNTS)
def test_an_absent_money_object_reads_none(client: Client, http: HttpMock, name: str, form: object):
    answer = chart()
    edited(at(answer, POINT)["cursor_data"]["price_chart_data"], **{name: form})

    points = points_of(read(client, http, answer))

    assert getattr(points[POINT], name) is None
    assert [getattr(points[POINT], other) is not None for other in AMOUNTS if other != name] == [
        True,
        True,
    ]


@pytest.mark.parametrize("form", ABSENT_FORMS)
@pytest.mark.parametrize("key", ["amount", "currency_code", "currency_id"])
def test_an_absent_money_value_reads_none(client: Client, http: HttpMock, key: str, form: object):
    answer = chart()
    edited(at(answer, POINT)["cursor_data"]["price_chart_data"]["dollar_value"], **{key: form})

    amount = points_of(read(client, http, answer))[POINT].dollar_value

    assert amount is not None
    assert getattr(amount, key) is None


# A value that can't be read raises for the whole call, naming its path only


WRONG_TYPES = [
    pytest.param(5, id="number"),
    pytest.param([], id="list"),
    pytest.param("text", id="text"),
    pytest.param(True, id="bool"),
]


@pytest.mark.parametrize("value", WRONG_TYPES)
@pytest.mark.parametrize(
    ("level", "path"),
    [("cursor_data", "cursor_data"), ("price_chart_data", "cursor_data.price_chart_data")],
)
def test_a_level_above_the_amounts_of_another_type_raises_naming_its_path(
    client: Client, http: HttpMock, level: str, path: str, value: object
):
    answer = chart()
    point = at(answer, POINT)
    edited(point if level == "cursor_data" else point["cursor_data"], **{level: value})

    with pytest.raises(UnreadableFieldError) as raised:
        read(client, http, answer)

    assert str(raised.value) == (
        f"PortfolioHistoricalSeries.points[{POINT}].{path}: expected a JSON object; {ANSWER_CLAUSE}"
    )


@pytest.mark.parametrize("value", WRONG_TYPES)
@pytest.mark.parametrize("name", AMOUNTS)
def test_a_money_object_of_another_type_raises_naming_its_field(
    client: Client, http: HttpMock, name: str, value: object
):
    answer = chart()
    edited(at(answer, POINT)["cursor_data"]["price_chart_data"], **{name: value})

    with pytest.raises(UnreadableFieldError) as raised:
        read(client, http, answer)

    assert str(raised.value) == (
        f"PortfolioHistoricalSeries.points[{POINT}].{name}: expected a JSON object; {ANSWER_CLAUSE}"
    )


@pytest.mark.parametrize("name", AMOUNTS)
def test_an_unreadable_amount_raises_naming_the_field_not_the_value(
    client: Client, http: HttpMock, name: str
):
    answer = chart()
    at(answer, POINT)["cursor_data"]["price_chart_data"][name]["amount"] = "abc12"

    with pytest.raises(UnreadableFieldError) as raised:
        read(client, http, answer)

    assert str(raised.value) == (
        f"PortfolioHistoricalSeries.points[{POINT}].{name}.amount: expected a decimal number; "
        f"{ANSWER_CLAUSE}"
    )
    assert "abc12" not in str(raised.value)


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(True, id="bool"),
        pytest.param("1764000000", id="text"),
        pytest.param(1764000000000, id="milliseconds"),
    ],
)
def test_an_unreadable_timestamp_raises_naming_the_field_not_the_value(
    client: Client, http: HttpMock, value: object
):
    answer = chart()
    at(answer, POINT)["timestamp"] = value

    with pytest.raises(UnreadableFieldError) as raised:
        read(client, http, answer)

    assert str(raised.value) == (
        f"PortfolioHistoricalSeries.points[{POINT}].timestamp: "
        f"expected a number of seconds since the epoch; {ANSWER_CLAUSE}"
    )
    assert "1764000000" not in str(raised.value)


@pytest.mark.parametrize("value", [5, None, "point"], ids=["number", "null", "text"])
def test_a_point_that_isnt_an_object_raises_naming_its_index(
    client: Client, http: HttpMock, value: object
):
    answer = chart()
    segment = next(line for line in answer["lines"] if line["identifier"] == "returns")["segments"][
        1
    ]
    segment["points"][0] = value

    with pytest.raises(UnreadableFieldError) as raised:
        read(client, http, answer)

    assert str(raised.value) == (
        f"PortfolioHistoricalSeries.points[{POINT}]: expected a JSON object; {ANSWER_CLAUSE}"
    )


# The builder keeps each received object itself as .raw


def test_the_builder_keeps_each_received_object_as_raw():
    answer = chart()
    points = received_points(answer)

    series = series_from_answer(answer, points)

    assert series.raw is answer
    assert series.spans is not None
    assert series.spans.raw is answer["spans"]
    built = points_of(series)
    for point, received in zip(built, points, strict=True):
        assert point.raw is received
        for name in AMOUNTS:
            amount = getattr(point, name)
            assert amount.raw is received["cursor_data"]["price_chart_data"][name]
    assert answer == chart()


def test_the_builder_declares_the_six_point_fields():
    answer = chart()

    point = points_of(series_from_answer(answer, received_points(answer)))[0]

    assert all(getattr(point, name) is not None for name in POINT_FIELDS)


# read_epoch_seconds


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(
            1764000000, datetime.datetime(2025, 11, 24, 16, 0, tzinfo=datetime.UTC), id="int"
        ),
        pytest.param(
            1764000000.0, datetime.datetime(2025, 11, 24, 16, 0, tzinfo=datetime.UTC), id="float"
        ),
        pytest.param(
            Decimal(1764000000),
            datetime.datetime(2025, 11, 24, 16, 0, tzinfo=datetime.UTC),
            id="decimal",
        ),
        pytest.param(
            1764000000.25,
            datetime.datetime(2025, 11, 24, 16, 0, 0, 250000, tzinfo=datetime.UTC),
            id="fraction",
        ),
        pytest.param(0, datetime.datetime(1970, 1, 1, tzinfo=datetime.UTC), id="epoch"),
    ],
)
def test_seconds_since_the_epoch_read_as_an_aware_utc_datetime(
    value: object, expected: datetime.datetime
):
    read_value = read_epoch_seconds(value)

    assert read_value == expected
    assert read_value.utcoffset() == datetime.timedelta(0)


@pytest.mark.parametrize("value", [True, False, "1764000000", None, [1]], ids=str)
def test_a_value_that_isnt_a_number_is_refused(value: object):
    with pytest.raises(TypeError):
        read_epoch_seconds(value)


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(math.nan, id="nan"),
        pytest.param(math.inf, id="inf"),
        pytest.param(-math.inf, id="-inf"),
        pytest.param(Decimal("NaN"), id="decimal-nan"),
        pytest.param(1764000000000, id="milliseconds"),
        pytest.param(-62135596801, id="before-year-1"),
        pytest.param(Decimal("1E+999999"), id="huge"),
    ],
)
def test_a_number_that_isnt_a_time_in_years_1_to_9999_is_refused(value: object):
    with pytest.raises((ValueError, OverflowError)):
        read_epoch_seconds(value)
