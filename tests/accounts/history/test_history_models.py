"""ST-001: the history and its bars read as models, with exact amounts and ``.raw``.

Each case reads the model through the method, with ``account_number`` given, on
``Client`` and ``AsyncClient``.
"""

import datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    PortfolioHistoricalBar,
    PortfolioHistoricalSeries,
    UnreadableFieldError,
)
from tests.accounts.history.support import (
    BAR_FIELDS,
    BAR_NUMBER_FIELDS,
    OTHER,
    SERIES_FIELDS,
    SERIES_NUMBER_FIELDS,
    history_payload,
    register_history,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

ABSENT = object()


def read(client: Client, http: HttpMock, payload: Any) -> PortfolioHistoricalSeries:
    register_history(http, OTHER, json=payload)
    return client.get_historical_portfolio(account_number=OTHER)


def edited(record: dict[str, Any], name: str, value: object) -> dict[str, Any]:
    if value is ABSENT:
        del record[name]
    else:
        record[name] = value
    return record


# AC-001-2: kinds and .raw at both levels


def test_the_amounts_are_decimals_equal_to_their_written_values(client: Client, http: HttpMock):
    payload = history_payload()

    series = read(client, http, history_payload())

    for name in SERIES_NUMBER_FIELDS:
        value = getattr(series, name)
        assert type(value) is Decimal, name
        assert value == Decimal(payload[name]), name
    assert series.total_return == Decimal("-0.38")
    assert series.equity_historicals is not None
    for bar, written in zip(series.equity_historicals, payload["equity_historicals"], strict=True):
        for name in BAR_NUMBER_FIELDS:
            value = getattr(bar, name)
            assert type(value) is Decimal, name
            assert value == Decimal(written[name]), name


def test_the_timestamps_text_and_bars_read_with_their_kinds(client: Client, http: HttpMock):
    series = read(client, http, history_payload())

    assert series.open_time == datetime.datetime(2026, 11, 9, 14, 30, tzinfo=datetime.UTC)
    assert series.open_time is not None
    assert series.open_time.utcoffset() == datetime.timedelta(0)
    assert (series.interval, series.span, series.bounds) == ("hour", "week", "regular")
    assert series.equity_historicals is not None
    first, second = series.equity_historicals
    assert type(first) is PortfolioHistoricalBar
    assert type(second) is PortfolioHistoricalBar
    assert first.begins_at == datetime.datetime(2026, 11, 9, 14, 30, tzinfo=datetime.UTC)
    assert second.begins_at == datetime.datetime(2026, 11, 9, 15, 30, tzinfo=datetime.UTC)
    assert (first.session, second.session) == ("reg", "reg")


def test_raw_holds_each_levels_payload(client: Client, http: HttpMock):
    payload = history_payload()

    series = read(client, http, history_payload())

    assert series.raw == payload
    assert series.equity_historicals is not None
    assert [bar.raw for bar in series.equity_historicals] == payload["equity_historicals"]


# AC-001-2b: extra keys, an empty list, absent values


def test_extra_keys_stay_in_raw_and_are_not_attributes(client: Client, http: HttpMock):
    payload = history_payload()
    payload["extra_top"] = "synthetic"
    payload["equity_historicals"][0]["extra_bar"] = "synthetic"

    series = read(client, http, payload)

    assert series.raw["extra_top"] == "synthetic"
    assert series.equity_historicals is not None
    bar = series.equity_historicals[0]
    assert bar.raw["extra_bar"] == "synthetic"
    with pytest.raises(AttributeError):
        getattr(series, "extra_top")  # noqa: B009 -- the name isn't declared
    with pytest.raises(AttributeError):
        getattr(bar, "extra_bar")  # noqa: B009 -- the name isn't declared


def test_an_empty_bar_list_reads_empty(client: Client, http: HttpMock):
    series = read(client, http, {**history_payload(), "equity_historicals": []})

    assert series.equity_historicals == []


ABSENT_FORMS = [
    pytest.param(ABSENT, id="absent"),
    pytest.param(None, id="null"),
    pytest.param("", id="empty"),
]


@pytest.mark.parametrize("form", ABSENT_FORMS)
@pytest.mark.parametrize("name", SERIES_FIELDS)
def test_an_absent_series_field_reads_none(client: Client, http: HttpMock, name: str, form: object):
    series = read(client, http, edited(history_payload(), name, form))

    assert getattr(series, name) is None


@pytest.mark.parametrize("form", ABSENT_FORMS)
@pytest.mark.parametrize("name", BAR_FIELDS)
def test_an_absent_bar_field_reads_none(client: Client, http: HttpMock, name: str, form: object):
    payload = history_payload()
    edited(payload["equity_historicals"][0], name, form)

    series = read(client, http, payload)

    assert series.equity_historicals is not None
    assert getattr(series.equity_historicals[0], name) is None
    assert getattr(series.equity_historicals[1], name) is not None


# AC-001-2c: an unreadable value raises for the whole call, naming the field only


@pytest.mark.parametrize("name", BAR_NUMBER_FIELDS)
def test_an_unconvertible_bar_amount_raises_naming_the_field_not_the_value(
    client: Client, http: HttpMock, name: str
):
    payload = history_payload()
    payload["equity_historicals"][0][name] = "abc"

    with pytest.raises(UnreadableFieldError) as raised:
        read(client, http, payload)

    assert str(raised.value) == (
        f"PortfolioHistoricalSeries.equity_historicals[0].{name}: expected a decimal number"
    )
    assert "abc" not in str(raised.value)


def test_a_body_that_is_not_an_object_raises(client: Client, http: HttpMock):
    with pytest.raises(UnreadableFieldError) as raised:
        read(client, http, [])

    assert str(raised.value) == "PortfolioHistoricalSeries: expected a JSON object"
