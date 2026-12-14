"""``get_stock_historicals`` on both clients.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixture and synthetic variants of it, and asserts the exact requests sent: one historicals
request per batch of 75 symbols, plus one quotes lookup when an entry has no bars.
"""

import datetime
import logging
from decimal import Decimal
from typing import Any

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    Client,
    RequestRefusedError,
    StockHistoricalBar,
    StockHistoricalSeries,
    UnexpectedResponseError,
    UnknownSymbol,
)
from tests.conftest import HttpMock
from tests.market_data.company.fixtures import (
    AAPL_ID,
    AAPL_URL,
    HISTORICALS,
    load,
    no_log_records,
    quote,
    results,
    series,
)
from tests.market_data.lookups.fixtures import Request, answer_quotes, quotes_request, sent

pytestmark = pytest.mark.unit

DEFAULTS = {"interval": "hour", "span": "week", "bounds": "regular"}
INTERVAL_VALUES = "'5minute', '10minute', 'hour', 'day', 'week'"
SPAN_VALUES = "'day', 'week', 'month', '3month', 'year', '5year'"
BOUNDS_VALUES = "'regular', 'extended', 'trading'"


def query(symbols: str, **options: str) -> dict[str, str]:
    return {"symbols": symbols, **DEFAULTS, **options}


def answer_historicals(
    http: HttpMock, symbols: str, options: dict[str, str] | None = None, **reply: Any
) -> None:
    http.get(HISTORICALS, query=query(symbols, **(options or {})), **reply)


def historicals_request(symbols: str, **options: str) -> Request:
    return ("GET", HISTORICALS, query(symbols, **options))


# The committed fixture, with the defaults


def test_one_symbol_reads_one_series_with_its_bars(client: Client, http: HttpMock):
    answer = load("get_stock_historicals")
    answer_historicals(http, "AAPL", json=answer)

    [entry] = client.get_stock_historicals(["aapl"])

    assert isinstance(entry, StockHistoricalSeries)
    assert entry.raw == answer["results"][0]
    assert (entry.symbol, entry.interval, entry.span, entry.bounds) == (
        "AAPL",
        "hour",
        "week",
        "regular",
    )
    assert entry.instrument == AAPL_URL
    assert entry.InstrumentID == AAPL_ID
    assert entry.quote == f"https://api.robinhood.com/quotes/{AAPL_ID}/"
    assert entry.historicals is not None
    [bar] = entry.historicals
    assert isinstance(bar, StockHistoricalBar)
    assert bar.begins_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
    price = Decimal("122.555555")
    assert (bar.open_price, bar.close_price, bar.high_price, bar.low_price) == (price,) * 4
    assert bar.volume == 1
    assert type(bar.volume) is int
    assert bar.session == "xxx"
    assert bar.interpolated is False
    assert sent(http) == [historicals_request("AAPL")]


# One request up to 75 symbols, entries in the order sent, null in place


def test_a_few_symbols_are_one_request_and_entries_follow_the_order_sent(
    client: Client, http: HttpMock
):
    answer_historicals(
        http, "AAPL,MSFT,TSLA", json=results(series("TSLA"), series("AAPL"), series("MSFT"))
    )

    entries = client.get_stock_historicals(["AAPL", "MSFT", "TSLA"])

    assert [entry.symbol for entry in entries] == ["AAPL", "MSFT", "TSLA"]
    assert sent(http) == [historicals_request("AAPL,MSFT,TSLA")]


def test_a_null_entry_marks_that_symbol_unknown(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    answer_historicals(http, "AAPL,ZZZZ", json=results(series("AAPL"), None))

    aapl, zzzz = client.get_stock_historicals(["AAPL", "ZZZZ"])

    assert isinstance(aapl, StockHistoricalSeries)
    assert zzzz == UnknownSymbol("ZZZZ")
    assert len(http.calls) == 1
    assert no_log_records(caplog)


def test_the_inactive_report_marks_every_symbol_unknown(client: Client, http: HttpMock):
    answer_historicals(http, "AAPL", status=400, json={"inactive_instruments": [AAPL_ID]})

    assert client.get_stock_historicals("AAPL") == [UnknownSymbol("AAPL")]
    assert len(http.calls) == 1


# Entries with no bars are looked up together


def test_entries_without_bars_are_looked_up_with_one_request(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    bare_known = series("AAPL", historicals=[])
    bare_unknown = series("MSFT")
    del bare_unknown["historicals"]
    answer_historicals(
        http, "AAPL,MSFT,TSLA", json=results(bare_known, bare_unknown, series("TSLA"))
    )
    answer_quotes(http, "AAPL,MSFT", json=results(quote("AAPL"), None))

    aapl, msft, tsla = client.get_stock_historicals(["AAPL", "MSFT", "TSLA"])

    assert isinstance(aapl, StockHistoricalSeries)
    assert aapl.historicals == []
    assert msft == UnknownSymbol("MSFT")
    assert isinstance(tsla, StockHistoricalSeries)
    assert sent(http) == [historicals_request("AAPL,MSFT,TSLA"), quotes_request("AAPL,MSFT")]
    assert no_log_records(caplog)


def test_an_entry_without_bars_inactive_on_quotes_is_unknown(client: Client, http: HttpMock):
    answer_historicals(http, "AAPL", json=results(series(historicals=[])))
    answer_quotes(http, "AAPL", status=400, json={"inactive_instruments": [AAPL_ID]})

    assert client.get_stock_historicals("AAPL") == [UnknownSymbol("AAPL")]
    assert len(http.calls) == 2


def test_the_lookup_of_an_entry_without_bars_needs_no_instrument(client: Client, http: HttpMock):
    answer_historicals(http, "AAPL", json=results(series(historicals=[])))
    known = quote("AAPL")
    del known["instrument_id"], known["instrument"]
    answer_quotes(http, "AAPL", json=results(known))

    [entry] = client.get_stock_historicals("AAPL")

    assert isinstance(entry, StockHistoricalSeries)
    assert entry.historicals == []


# Many symbols: one historicals request per batch of 75


def tickers(count: int) -> list[str]:
    """``count`` synthetic tickers, ``S0000`` upward."""
    return [f"S{n:04}" for n in range(count)]


def answer_batch(
    http: HttpMock,
    batch: list[str],
    *,
    bare: tuple[str, ...] = (),
    options: dict[str, str] | None = None,
) -> None:
    """Answer the historicals request for ``batch``, entries reversed so only symbols match.

    Each symbol in ``bare`` gets an entry with no bars; ``options`` replace the defaults.
    """
    answer_historicals(
        http,
        ",".join(batch),
        options,
        json=results(
            *(
                {**(series(historicals=[]) if symbol in bare else series()), "symbol": symbol}
                for symbol in reversed(batch)
            )
        ),
    )


def test_75_symbols_are_one_historicals_request(client: Client, http: HttpMock):
    asked = tickers(75)
    answer_batch(http, asked)

    entries = client.get_stock_historicals(asked)

    assert [entry.symbol for entry in entries] == asked
    assert sent(http) == [historicals_request(",".join(asked))]


def test_76_symbols_are_two_historicals_requests_joined_in_the_order_asked(
    client: Client, http: HttpMock
):
    asked = tickers(76)
    answer_batch(http, asked[:75])
    answer_batch(http, asked[75:])

    entries = client.get_stock_historicals(asked)

    assert [entry.symbol for entry in entries] == asked
    assert all(isinstance(entry, StockHistoricalSeries) and entry.historicals for entry in entries)
    assert sent(http) == [
        historicals_request(",".join(asked[:75])),
        historicals_request(asked[75]),
    ]


def test_every_historicals_batch_carries_the_options_asked(client: Client, http: HttpMock):
    asked = tickers(76)
    options = {"interval": "5minute", "span": "day", "bounds": "extended"}
    answer_batch(http, asked[:75], options=options)
    answer_batch(http, asked[75:], options=options)

    entries = client.get_stock_historicals(asked, interval="5minute", span="day", bounds="extended")

    assert [entry.symbol for entry in entries] == asked
    assert sent(http) == [
        historicals_request(",".join(asked[:75]), **options),
        historicals_request(asked[75], **options),
    ]


def test_entries_without_bars_from_every_batch_share_one_lookup_after_the_last(
    client: Client, http: HttpMock
):
    asked = tickers(76)
    answer_batch(http, asked[:75], bare=(asked[0],))
    answer_batch(http, asked[75:], bare=(asked[75],))
    answer_quotes(
        http, f"{asked[0]},{asked[75]}", json=results({**quote(), "symbol": asked[0]}, None)
    )

    entries = client.get_stock_historicals(asked)

    assert [entry.symbol for entry in entries] == asked
    assert isinstance(entries[0], StockHistoricalSeries)
    assert entries[0].historicals == []
    assert entries[75] == UnknownSymbol(asked[75])
    assert sent(http) == [
        historicals_request(",".join(asked[:75])),
        historicals_request(asked[75]),
        quotes_request(f"{asked[0]},{asked[75]}"),
    ]


def test_a_failed_second_historicals_batch_fails_the_whole_call(client: Client, http: HttpMock):
    asked = tickers(76)
    answer_batch(http, asked[:75], bare=(asked[0],))
    answer_historicals(http, asked[75], status=500, json={"detail": "x"})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_stock_historicals(asked)

    assert raised.value.status == 500
    assert sent(http) == [
        historicals_request(",".join(asked[:75])),
        historicals_request(asked[75]),
    ]


# The input and answer-length rules of get_stock_historicals


def test_symbols_are_trimmed_upper_cased_and_asked_once(client: Client, http: HttpMock):
    answer_historicals(http, "AAPL,MSFT", json=results(series("AAPL"), series("MSFT")))

    entries = client.get_stock_historicals([" aapl", "AAPL", "msft "])

    assert [entry.symbol for entry in entries] == ["AAPL", "MSFT"]
    assert sent(http) == [historicals_request("AAPL,MSFT")]


def test_no_symbols_send_nothing(client: Client, http: HttpMock):
    assert client.get_stock_historicals([]) == []
    assert http.calls == []


@pytest.mark.parametrize(
    ("symbols", "error", "message"),
    [
        (["AAPL", 5], TypeError, "input_symbols[1] must be a str, not int"),
        (["AAPL", " "], ValueError, "input_symbols[1] is empty after trimming"),
    ],
)
def test_a_bad_symbol_raises_before_any_request(
    client: Client, http: HttpMock, symbols: Any, error: type[Exception], message: str
):
    with pytest.raises(error) as raised:
        client.get_stock_historicals(symbols)

    assert str(raised.value) == message
    assert http.calls == []


@pytest.mark.parametrize(
    "records",
    [[None], [None, None, None], [None, {"symbol": "TSLA"}], [None, {"interval": "hour"}]],
    ids=["short", "long", "not-sent", "no-symbol"],
)
def test_entries_that_dont_match_the_symbols_raise(
    client: Client, http: HttpMock, records: list[Any]
):
    answer_historicals(http, "AAPL,MSFT", json={"results": records})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_stock_historicals(["AAPL", "MSFT"])

    assert (raised.value.status, raised.value.body) == (None, {"results": records})


# Every accepted value sent as given


@pytest.mark.parametrize(
    "options",
    [{"interval": value} for value in ("5minute", "10minute", "hour", "day", "week")]
    + [{"span": value} for value in ("day", "week", "month", "3month", "year", "5year")]
    + [{"bounds": value, "span": "day"} for value in ("regular", "extended", "trading")],
    ids=lambda options: "-".join(options.values()),
)
def test_each_accepted_value_is_sent_as_given(
    client: Client, http: HttpMock, options: dict[str, str]
):
    answer_historicals(http, "AAPL", options, json=results(series()))

    client.get_stock_historicals("AAPL", **options)  # pyright: ignore[reportArgumentType] -- each accepted literal

    assert sent(http) == [historicals_request("AAPL", **options)]


# Refusals before any request, nothing logged


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"interval": "decade"}, f"interval must be one of {INTERVAL_VALUES}, not 'decade'"),
        ({"interval": "HOUR"}, f"interval must be one of {INTERVAL_VALUES}, not 'HOUR'"),
        ({"interval": " hour"}, f"interval must be one of {INTERVAL_VALUES}, not ' hour'"),
        ({"interval": 5}, f"interval must be one of {INTERVAL_VALUES}, not 5"),
        ({"interval": None}, f"interval must be one of {INTERVAL_VALUES}, not None"),
        ({"span": "2year"}, f"span must be one of {SPAN_VALUES}, not '2year'"),
        ({"bounds": "overnight"}, f"bounds must be one of {BOUNDS_VALUES}, not 'overnight'"),
        ({"bounds": "extended"}, "bounds='extended' needs span='day', not span='week'"),
        (
            {"bounds": "trading", "span": "month"},
            "bounds='trading' needs span='day', not span='month'",
        ),
    ],
)
def test_a_refused_option_raises_before_any_request(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    options: dict[str, Any],
    message: str,
):
    caplog.set_level(logging.DEBUG)

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked exactly
        client.get_stock_historicals("AAPL", **options)

    assert str(raised.value) == message
    assert len(http.calls) == 0
    assert no_log_records(caplog)


def test_the_symbols_are_checked_before_the_options(client: Client, http: HttpMock):
    with pytest.raises(TypeError):
        client.get_stock_historicals([5], interval="decade")  # pyright: ignore[reportArgumentType] -- refused
    assert http.calls == []


# Options are keyword-only


def test_an_option_passed_by_position_is_refused(client: Client, http: HttpMock):
    with pytest.raises(TypeError):
        client.get_stock_historicals(["AAPL"], "day")  # pyright: ignore[reportCallIssue] -- refused call
    assert http.calls == []


# A failure on the read or the lookup raises the request path's exception


FAILURES: list[tuple[dict[str, Any], type[Exception]]] = [
    ({"status": 500, "json": {"detail": "x"}}, greenrobin_stocks.RequestRefusedError),
    ({"status": 404, "json": {"detail": "x"}}, greenrobin_stocks.RequestRefusedError),
    ({"status": 400, "json": {"detail": "x"}}, greenrobin_stocks.RequestRefusedError),
    ({"body": httpx2.ReadTimeout("synthetic")}, greenrobin_stocks.RequestTimeoutError),
    ({"body": "not json"}, greenrobin_stocks.UnexpectedResponseError),
]
FAILURE_IDS = ["500", "404", "400", "timeout", "not-json"]


@pytest.mark.parametrize(("reply", "error"), FAILURES, ids=FAILURE_IDS)
@pytest.mark.parametrize("on_lookup", [False, True], ids=["read", "lookup"])
def test_a_failing_request_raises_for_the_whole_call(
    client: Client,
    http: HttpMock,
    reply: dict[str, Any],
    error: type[Exception],
    on_lookup: bool,
):
    if on_lookup:
        answer_historicals(http, "AAPL", json=results(series(historicals=[])))
        answer_quotes(http, "AAPL", **reply)
    else:
        answer_historicals(http, "AAPL", **reply)

    with pytest.raises(Exception) as raised:  # noqa: PT011 -- the class is checked exactly
        client.get_stock_historicals("AAPL")

    assert type(raised.value) is error


def test_a_repeated_call_sends_its_request_again(client: Client, http: HttpMock):
    answer_historicals(http, "AAPL", json=results(series()))
    answer_historicals(http, "AAPL", status=500, json={"detail": "x"})
    answer_historicals(http, "AAPL", json=results(series()))

    first = client.get_stock_historicals("AAPL")
    with pytest.raises(RequestRefusedError):
        client.get_stock_historicals("AAPL")
    again = client.get_stock_historicals("AAPL")

    assert len(http.calls) == 3
    assert first[0] is not again[0]
