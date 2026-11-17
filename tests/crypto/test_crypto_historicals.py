"""Crypto historicals (ST-002, #74): bars as models, ``minute`` accepted, bad arguments refused.

The interval, span and bounds are checked before any request, the pairs read included.
"""

import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoHistoricalBar,
    UnexpectedResponseError,
    UnknownCryptoPairError,
    UnreadableFieldError,
)
from tests.conftest import HttpMock
from tests.crypto.support import (
    FAILURES,
    PAIRS_URL,
    QUOTE_PAIR_ID,
    Failure,
    assert_not_logged_instead,
    assert_nothing_logged,
    fixture,
    historicals_url,
    pair,
    pairs_page,
    sent_query,
    sent_requests,
    watch_logs,
)

pytestmark = pytest.mark.unit

INTERVALS = ("minute", "15second", "5minute", "10minute", "hour", "day", "week")
SPANS = ("hour", "day", "week", "month", "3month", "year", "5year")
BOUNDS = ("24_7", "extended", "regular", "trading")
DEFAULTS = {"interval": "hour", "span": "week", "bounds": "24_7"}
PRICES = ("open_price", "close_price", "high_price", "low_price")


def register(http: HttpMock, answer: Any, query: dict[str, str] | None = None) -> None:
    http.get(PAIRS_URL, query={}, json=pairs_page(pair("BTC", QUOTE_PAIR_ID)))
    http.get(historicals_url(QUOTE_PAIR_ID), query=query or DEFAULTS, json=answer)


def series(**fields: Any) -> dict[str, Any]:
    return {**fixture("get_crypto_historicals", "002"), **fields}


# AC-002-3: the defaults are sent, and each data point reads as a bar


def test_the_committed_historicals_read_as_bars(client: Client, http: HttpMock):
    point = fixture("get_crypto_historicals", "002")["data_points"][0]
    register(http, series())

    bars = client.get_crypto_historicals("BTC")

    assert sent_requests(http) == [("GET", PAIRS_URL), ("GET", historicals_url(QUOTE_PAIR_ID))]
    assert sent_query(http) == DEFAULTS
    assert len(bars) == 1
    bar = bars[0]
    assert isinstance(bar, CryptoHistoricalBar)
    assert bar.begins_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    for name in PRICES:
        assert getattr(bar, name) == Decimal(point[name])
        assert getattr(bar, name).as_tuple() == Decimal(point[name]).as_tuple()
    assert bar.volume == Decimal(1)
    assert isinstance(bar.volume, Decimal)
    assert bar.session == "xxx"
    assert bar.interpolated is False
    assert bar.symbol == "BTCUSD"
    assert bar.raw == point
    assert "symbol" not in bar.raw


def test_the_bars_keep_robinhoods_order_and_carry_the_series_symbol(client: Client, http: HttpMock):
    point = fixture("get_crypto_historicals", "002")["data_points"][0]
    points = [{**point, "begins_at": f"2026-01-02T0{hour}:00:00Z"} for hour in (5, 3, 4)]
    register(http, series(data_points=points, symbol="SYNTHUSD"))

    bars = client.get_crypto_historicals("btc")

    assert [bar.begins_at.hour for bar in bars if bar.begins_at] == [5, 3, 4]
    assert {bar.symbol for bar in bars} == {"SYNTHUSD"}
    assert [bar.raw for bar in bars] == points


# AC-002-3b: every listed interval, span and bounds is accepted and sent


@pytest.mark.parametrize("interval", INTERVALS)
def test_every_interval_is_accepted(client: Client, http: HttpMock, interval: str):
    query = {**DEFAULTS, "interval": interval}
    register(http, series(), query)

    bars = client.get_crypto_historicals("BTC", interval=interval)

    assert len(bars) == 1
    assert sent_query(http) == query


@pytest.mark.parametrize("span", SPANS)
def test_every_span_is_accepted(client: Client, http: HttpMock, span: str):
    query = {**DEFAULTS, "span": span}
    register(http, series(), query)

    assert len(client.get_crypto_historicals("BTC", span=span)) == 1
    assert sent_query(http) == query


@pytest.mark.parametrize("bounds", BOUNDS)
def test_every_bounds_is_accepted_with_span_day(client: Client, http: HttpMock, bounds: str):
    query = {"interval": "5minute", "span": "day", "bounds": bounds}
    register(http, series(), query)

    bars = client.get_crypto_historicals("BTC", interval="5minute", span="day", bounds=bounds)

    assert len(bars) == 1
    assert sent_query(http) == query


@pytest.mark.parametrize("bounds", ["24_7", "regular"])
def test_bounds_other_than_extended_and_trading_take_any_span(
    client: Client, http: HttpMock, bounds: str
):
    query = {"interval": "day", "span": "year", "bounds": bounds}
    register(http, series(), query)

    assert (
        len(client.get_crypto_historicals("BTC", interval="day", span="year", bounds=bounds)) == 1
    )


# AC-002-3c: a bad argument raises ValueError before any request, nothing logged

INTERVAL_LIST = ", ".join(INTERVALS)
SPAN_LIST = ", ".join(SPANS)
BOUNDS_LIST = ", ".join(BOUNDS)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        pytest.param(
            {"interval": "second"},
            f"interval must be one of {INTERVAL_LIST}; got 'second'",
            id="interval",
        ),
        pytest.param(
            {"interval": "HOUR"},
            f"interval must be one of {INTERVAL_LIST}; got 'HOUR'",
            id="interval-case",
        ),
        pytest.param(
            {"interval": 5}, f"interval must be one of {INTERVAL_LIST}; got 5", id="interval-int"
        ),
        pytest.param(
            {"interval": None},
            f"interval must be one of {INTERVAL_LIST}; got None",
            id="interval-None",
        ),
        pytest.param(
            {"span": "decade"}, f"span must be one of {SPAN_LIST}; got 'decade'", id="span"
        ),
        pytest.param({"span": ""}, f"span must be one of {SPAN_LIST}; got ''", id="span-empty"),
        pytest.param(
            {"bounds": "all"}, f"bounds must be one of {BOUNDS_LIST}; got 'all'", id="bounds"
        ),
        pytest.param(
            {"bounds": "extended"},
            "bounds 'extended' needs span 'day'; got span 'week'",
            id="extended-week",
        ),
        pytest.param(
            {"bounds": "trading", "span": "hour"},
            "bounds 'trading' needs span 'day'; got span 'hour'",
            id="trading-hour",
        ),
        pytest.param(
            {"interval": "x", "span": "y"},
            f"interval must be one of {INTERVAL_LIST}; got 'x'",
            id="interval-first",
        ),
        pytest.param(
            {"span": "y", "bounds": "z"},
            f"span must be one of {SPAN_LIST}; got 'y'",
            id="span-before-bounds",
        ),
    ],
)
def test_a_bad_argument_raises_before_any_request(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    arguments: dict[str, Any],
    message: str,
):
    watch_logs(caplog)

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        client.get_crypto_historicals("BTC", **arguments)

    assert http.calls == []
    assert_nothing_logged(caplog)


def test_the_arguments_are_checked_before_the_symbol(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^interval must be one of"):
        client.get_crypto_historicals(5, interval="second")  # pyright: ignore[reportArgumentType]

    assert http.calls == []


def test_a_bad_symbol_raises_before_any_request(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match=r"^symbol must be a str, not int$"):
        client.get_crypto_historicals(5)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


# AC-002-3d: an unknown symbol sends no historicals request


def test_an_unknown_symbol_sends_no_historicals_request(client: Client, http: HttpMock):
    http.get(PAIRS_URL, query={}, json=pairs_page(pair("BTC", QUOTE_PAIR_ID)))

    with pytest.raises(UnknownCryptoPairError) as raised:
        client.get_crypto_historicals("DOGE", interval="minute")

    assert raised.value.symbol == "DOGE"
    assert sent_requests(http) == [("GET", PAIRS_URL)]


# AC-002-3e: an empty series is []; an answer without a data_points list raises


def test_an_empty_series_reads_an_empty_list(client: Client, http: HttpMock):
    register(http, series(data_points=[]))

    assert client.get_crypto_historicals("BTC") == []


@pytest.mark.parametrize("data_points", [None, ""], ids=["null", "empty-string"])
def test_an_answer_without_data_points_raises(client: Client, http: HttpMock, data_points: Any):
    answer = series(data_points=data_points)
    register(http, answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_crypto_historicals("BTC")

    error = raised.value
    assert str(error) == (
        "Unexpected answer: GET https://api.robinhood.com/marketdata/forex/historicals/{id}/"
        ": no data_points list"
    )
    assert error.body == answer
    assert error.status is None


def test_an_answer_missing_data_points_raises(client: Client, http: HttpMock):
    answer = series()
    del answer["data_points"]
    register(http, answer)

    with pytest.raises(UnexpectedResponseError, match=r"no data_points list$"):
        client.get_crypto_historicals("BTC")


@pytest.mark.parametrize("data_points", ["points", {"a": 1}, 5], ids=["str", "object", "int"])
def test_data_points_that_are_not_a_list_raise_naming_the_field(
    client: Client, http: HttpMock, data_points: Any
):
    register(http, series(data_points=data_points))

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_crypto_historicals("BTC")

    assert (
        str(raised.value) == "CryptoHistoricalSeries.data_points: expected a list of JSON objects"
    )


def test_an_unreadable_bar_field_raises_naming_its_path(client: Client, http: HttpMock):
    point = fixture("get_crypto_historicals", "002")["data_points"][0]
    register(http, series(data_points=[point, {**point, "close_price": "lots"}]))

    with pytest.raises(UnreadableFieldError) as raised:
        client.get_crypto_historicals("BTC")

    assert str(raised.value) == (
        "CryptoHistoricalSeries.data_points[1].close_price: expected a decimal number"
    )


@pytest.mark.parametrize("failure", FAILURES)
def test_a_failed_historicals_request_raises(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    failure: Failure,
):
    reply, expected = failure
    watch_logs(caplog)
    http.get(PAIRS_URL, query={}, json=pairs_page(pair("BTC", QUOTE_PAIR_ID)))
    http.get(historicals_url(QUOTE_PAIR_ID), query=DEFAULTS, **reply)

    with pytest.raises(expected):
        client.get_crypto_historicals("BTC")

    assert_not_logged_instead(caplog)
