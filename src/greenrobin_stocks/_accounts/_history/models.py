"""The portfolio history's response models, read from Robinhood's portfolio performance chart.

``series_from_answer`` builds the series from the chart's answer, lifting each point's
amounts from below its ``cursor_data``; ``.raw`` stays each object as received.
"""

import datetime
from collections.abc import Mapping, Sequence
from decimal import Decimal

from greenrobin_stocks._models.base import (
    Model,
    UnreadableFieldError,
    boolean_field,
    build,
    converted_field,
    count_field,
    model_field,
    model_list_field,
    number_field,
    set_at_construction,
    text_field,
)
from greenrobin_stocks._request import JSONValue

_EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.UTC)
# The amounts a point holds under its cursor_data.price_chart_data, each a money object.
_AMOUNTS = ("dollar_value", "dollar_value_for_return", "dollar_value_for_rate_of_return")


# Beside its model, as the stream's read_epoch_milliseconds is beside its own: _streaming is
# outside this package's imports. A third epoch field is the trigger to move both into
# _models as one kind.
def read_epoch_seconds(value: object) -> datetime.datetime:
    """Read a number of seconds since the epoch as an aware UTC ``datetime``.

    A fraction is kept to the microsecond. A ``float`` is read, since the request path reads
    a JSON number with a point as one.

    Args:
        value: The time, an ``int``, ``float`` or ``Decimal``.

    Returns:
        The time, in UTC.

    Raises:
        TypeError: ``value`` isn't a number.
        ValueError: ``value`` is NaN.
        OverflowError: ``value`` is infinite or beyond a ``float``'s range, or, read as a
            ``float``, gives a time outside the years 1 to 9999.
    """
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        raise TypeError
    return _EPOCH + datetime.timedelta(seconds=float(value))


class PortfolioHistoricalAmount(Model):
    """An amount on a point of the portfolio history.

    Every field may be ``None`` when Robinhood leaves it out, sends it null or sends it
    empty, and every other key Robinhood sends is in ``.raw``, the money object as received.

    Attributes:
        amount: The amount.
        currency_code: The currency, such as ``"USD"``.
        currency_id: The id Robinhood gives the currency, as sent.
    """

    amount: Decimal | None = number_field()
    currency_code: str | None = text_field()
    currency_id: str | None = text_field()


class PortfolioHistoricalPoint(Model):
    """One point of the portfolio history: the account's equity at one time.

    Robinhood's portfolio performance chart gives the point, and its amounts are read from
    the point's ``cursor_data.price_chart_data``. ``.raw`` is the point as received. Every
    field may be ``None`` when Robinhood leaves it out, sends it null or sends it empty. The
    Limitations page says how the amounts compared with the account's profile in the reads
    so far.

    Attributes:
        timestamp: The point's time, in UTC.
        x: The point's horizontal position on the chart.
        y: The point's vertical position on the chart.
        dollar_value: The account's equity at that time.
        dollar_value_for_return: Robinhood's return for the point.
        dollar_value_for_rate_of_return: An amount Robinhood sends with the point; what
            Robinhood uses it for is unknown.
    """

    timestamp: datetime.datetime | None = converted_field(read_epoch_seconds)
    x: Decimal | None = number_field()
    y: Decimal | None = number_field()
    dollar_value: PortfolioHistoricalAmount | None = model_field(PortfolioHistoricalAmount)
    dollar_value_for_return: PortfolioHistoricalAmount | None = model_field(
        PortfolioHistoricalAmount
    )
    dollar_value_for_rate_of_return: PortfolioHistoricalAmount | None = model_field(
        PortfolioHistoricalAmount
    )


class PortfolioHistoricalSpan(Model):
    """One span the chart lists.

    Every field may be ``None`` when Robinhood leaves it out, sends it null or sends it
    empty, and every other key Robinhood sends is in ``.raw``.

    Attributes:
        query_value: The span, such as ``"week"``.
        display_value: The span's display text.
        has_blinking_dot: The ``has_blinking_dot`` flag, as sent.
    """

    query_value: str | None = text_field()
    display_value: str | None = text_field()
    has_blinking_dot: bool | None = boolean_field()


class PortfolioHistoricalSpanSet(Model):
    """The spans the chart lists.

    Every field may be ``None`` when Robinhood leaves it out, sends it null or sends it
    empty, and every other key Robinhood sends is in ``.raw``.

    Attributes:
        available_spans: The spans, in Robinhood's order.
        default_selected_index: The default selected index, as sent.
    """

    available_spans: list[PortfolioHistoricalSpan] | None = model_list_field(
        PortfolioHistoricalSpan
    )
    default_selected_index: int | None = count_field()


class PortfolioHistoricalSeries(Model):
    """The portfolio history of one account, read from Robinhood's portfolio performance chart.

    It declares the fields below; every other key of the chart's answer is in ``.raw``, the
    answer as received. Every field may be ``None`` when Robinhood leaves it out, sends it
    null or sends it empty. These fields came back ``null`` or empty in every live read, so
    they stay in ``.raw``: ``benchmark_ids``, ``is_smoothing_enabled``, ``legend_data``,
    ``line_ordering``, ``performance_baseline``, ``title`` and ``weight``. The Limitations
    page's "Response fields" section says which accounts were read.

    Attributes:
        id: The chart's id, as sent.
        account_number: The account's number, as Robinhood echoes it.
        display_span: The span, as Robinhood echoes it.
        chart_type: The chart's type, as Robinhood echoes it.
        chart_style: The chart's style, as Robinhood echoes it.
        display_currency: The chart's currency, as Robinhood echoes it.
        include_all_hours: Whether the chart includes hours outside the regular session, as
            Robinhood echoes it.
        is_for_widget: The ``is_for_widget`` flag, as sent.
        is_privacy_enabled: The ``is_privacy_enabled`` flag, as sent.
        page_direction: The page direction, as sent.
        spans: The spans the chart lists.
        points: The history's points, in Robinhood's order.
    """

    id: str | None = text_field()
    account_number: str | None = text_field()
    display_span: str | None = text_field()
    chart_type: str | None = text_field()
    chart_style: str | None = text_field()
    display_currency: str | None = text_field()
    include_all_hours: bool | None = boolean_field()
    is_for_widget: bool | None = boolean_field()
    is_privacy_enabled: bool | None = boolean_field()
    page_direction: str | None = text_field()
    spans: PortfolioHistoricalSpanSet | None = model_field(PortfolioHistoricalSpanSet)
    points: list[PortfolioHistoricalPoint] | None = model_list_field(PortfolioHistoricalPoint)


def series_from_answer(
    answer: Mapping[str, JSONValue], points: Sequence[JSONValue]
) -> PortfolioHistoricalSeries:
    """Build the series from the chart's answer and its ``returns`` line's points.

    Each point that is an object is read under the point's field names: its ``timestamp``,
    ``x`` and ``y``, and each amount from the money object of its name in the point's
    ``cursor_data.price_chart_data``, which is the amount's ``.raw``. A missing, null or ``""``
    ``cursor_data`` or ``price_chart_data`` reads every amount ``None``. The series is read
    from the answer's keys with ``points`` added, so conversion and its errors are the model
    base's. Each point's ``.raw`` is then the point as received, and the series' the answer.

    Args:
        answer: The chart's answer, as received.
        points: The ``returns`` line's points, across its segments, in order.

    Returns:
        The series.

    Raises:
        UnreadableFieldError: A point's ``cursor_data`` or ``price_chart_data`` isn't an
            object, or a value can't be read as its field's kind.
    """
    lifted = [_lifted(point, index) for index, point in enumerate(points)]
    series = build(PortfolioHistoricalSeries, {**answer, "points": lifted})
    for model, point in zip(series.points or (), points, strict=True):
        set_at_construction(model, raw=point)
    set_at_construction(series, raw=answer)
    return series


def _lifted(point: JSONValue, index: int) -> JSONValue:
    """The point under the point's field names; a point that isn't an object, unchanged."""
    if not isinstance(point, dict):
        return point
    cursor_data = _object_or_none(point.get("cursor_data"), index, "cursor_data")
    chart_data = (
        None
        if cursor_data is None
        else _object_or_none(
            cursor_data.get("price_chart_data"), index, "cursor_data.price_chart_data"
        )
    )
    fields: dict[str, JSONValue] = {name: point.get(name) for name in ("timestamp", "x", "y")}
    for name in _AMOUNTS:
        fields[name] = None if chart_data is None else chart_data.get(name)
    return fields


def _object_or_none(value: JSONValue, index: int, path: str) -> dict[str, JSONValue] | None:
    """``value`` when it is an object; ``None`` when it is missing, null or ``""``.

    Raises:
        UnreadableFieldError: ``value`` is anything else, named by its path in point ``index``.
    """
    if value is None or value == "":
        return None
    if not isinstance(value, dict):
        msg = f"PortfolioHistoricalSeries.points[{index}].{path}: expected a JSON object"
        raise UnreadableFieldError(msg)
    return value
