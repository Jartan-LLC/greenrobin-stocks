"""``get_fundamentals`` on both clients: results, failures and repeats.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent: the quotes
requests, then the fundamentals requests for the symbols quotes knew.
"""

import datetime
import logging
import re
from decimal import Decimal
from typing import Any

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    Client,
    Fundamentals,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownSymbol,
)
from tests.conftest import HttpMock
from tests.market_data.company.fixtures import (
    AAPL_ID,
    FUNDAMENTALS,
    INSTRUMENTS,
    MSFT_ID,
    fundamentals,
    fundamentals_request,
    load,
    no_log_records,
    quote,
    results,
)
from tests.market_data.lookups.fixtures import QUOTES, answer_quotes, quotes_request, sent
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

INACTIVE: dict[str, Any] = {"inactive_instruments": [AAPL_ID, MSFT_ID]}


def answer_fundamentals(http: HttpMock, symbols: str, **reply: Any) -> None:
    http.get(FUNDAMENTALS, query={"symbols": symbols}, **reply)


# The committed fixture read as a model


def test_one_symbol_reads_one_fundamentals_model_with_its_kinds(client: Client, http: HttpMock):
    answer = load("get_fundamentals")
    answer["results"][0]["undeclared_field"] = "kept"
    answer_quotes(http, "AAPL", json=results(quote()))
    answer_fundamentals(http, "AAPL", json=answer)

    [entry] = client.get_fundamentals(["aapl"])

    assert isinstance(entry, Fundamentals)
    assert entry.symbol == "AAPL"
    assert entry.raw == answer["results"][0]
    assert "symbol" not in entry.raw
    price = Decimal("122.555555")
    assert (entry.open, entry.high, entry.low) == (price, price, price)
    assert (entry.high_52_weeks, entry.low_52_weeks) == (price, price)
    assert (entry.pb_ratio, entry.pe_ratio) == (Decimal("12.555555"), Decimal("12.555555"))
    assert (entry.dividend_yield, entry.dividend_per_share) == (
        Decimal("0.555555"),
        Decimal("0.555555"),
    )
    assert entry.market_cap == Decimal(1222222222222)
    assert entry.float == entry.shares_outstanding == Decimal("12222222222.555555")
    averages = (entry.average_volume, entry.average_volume_2_weeks, entry.average_volume_30_days)
    assert averages == (Decimal("12222222.555555"),) * 3
    assert all(type(value) is Decimal for value in averages)
    counts = (entry.volume, entry.overnight_volume, entry.num_employees, entry.year_founded)
    assert counts == (12222222, 0, 1, 1)
    assert all(type(value) is int for value in counts)
    day = datetime.date(2026, 1, 2)
    dates = (
        entry.market_date,
        entry.high_52_weeks_date,
        entry.low_52_weeks_date,
        entry.payable_date,
        entry.ex_dividend_date,
        entry.record_date,
    )
    assert dates == (day,) * 6
    assert entry.instrument == f"https://api.robinhood.com/instruments/{AAPL_ID}/"
    assert entry.bounds == "regular"
    assert entry.financial_status_indicator == "XX1"
    assert entry.financial_status_description is None
    assert entry.raw["undeclared_field"] == "kept"
    with pytest.raises(AttributeError):
        getattr(entry, "undeclared_field")  # noqa: B009 -- an undeclared name reads as missing
    assert sent(http) == [quotes_request("AAPL"), fundamentals_request("AAPL")]


# Matched by instrument id, unknowns in place, two requests up to 100 symbols


def test_several_symbols_match_by_instrument_and_mark_an_unknown_in_place(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    answer_quotes(http, "AAPL,ZZZZ,MSFT", json=results(quote("AAPL"), None, quote("MSFT")))
    # Answered in the other order than sent, so pairing by position would swap them.
    answer_fundamentals(
        http,
        "AAPL,MSFT",
        json=results(fundamentals("MSFT", pe_ratio="9.5"), fundamentals("AAPL", pe_ratio="30.25")),
    )

    entries = client.get_fundamentals(["AAPL", "ZZZZ", "MSFT"])

    aapl, zzzz, msft = entries
    assert isinstance(aapl, Fundamentals)
    assert isinstance(msft, Fundamentals)
    assert (aapl.symbol, aapl.pe_ratio) == ("AAPL", Decimal("30.25"))
    assert zzzz == UnknownSymbol("ZZZZ")
    assert (msft.symbol, msft.pe_ratio) == ("MSFT", Decimal("9.5"))
    assert sent(http) == [quotes_request("AAPL,ZZZZ,MSFT"), fundamentals_request("AAPL,MSFT")]
    assert no_log_records(caplog)


def test_two_symbols_quoted_under_one_instrument_each_get_its_record(
    client: Client, http: HttpMock
):
    answer_quotes(
        http, "AAPL,AAPL2", json=results(quote("AAPL"), {**quote("AAPL"), "symbol": "AAPL2"})
    )
    answer_fundamentals(http, "AAPL", json=results(fundamentals("AAPL", pe_ratio="30.25")))

    entries = client.get_fundamentals(["AAPL", "AAPL2"])

    records = [entry for entry in entries if isinstance(entry, Fundamentals)]
    assert [(record.symbol, record.pe_ratio) for record in records] == [
        ("AAPL", Decimal("30.25")),
        ("AAPL2", Decimal("30.25")),
    ]
    assert sent(http) == [quotes_request("AAPL,AAPL2"), fundamentals_request("AAPL")]


def test_a_few_known_symbols_cost_two_requests_each_carrying_all_of_them(
    client: Client, http: HttpMock
):
    answer_quotes(http, "AAPL,MSFT,TSLA", json=results(quote("AAPL"), quote("MSFT"), quote("TSLA")))
    answer_fundamentals(
        http,
        "AAPL,MSFT,TSLA",
        json=results(fundamentals("TSLA"), fundamentals("AAPL"), fundamentals("MSFT")),
    )

    entries = client.get_fundamentals(["AAPL", "MSFT", "TSLA"])

    assert [entry.symbol for entry in entries] == ["AAPL", "MSFT", "TSLA"]
    assert all(isinstance(entry, Fundamentals) for entry in entries)
    assert sent(http) == [quotes_request("AAPL,MSFT,TSLA"), fundamentals_request("AAPL,MSFT,TSLA")]


def test_a_null_fundamentals_item_marks_that_symbol_unknown(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    answer_quotes(http, "AAPL,MSFT", json=results(quote("AAPL"), quote("MSFT")))
    answer_fundamentals(http, "AAPL,MSFT", json=results(fundamentals("AAPL"), None))

    aapl, msft = client.get_fundamentals(["AAPL", "MSFT"])

    assert isinstance(aapl, Fundamentals)
    assert msft == UnknownSymbol("MSFT")
    assert len(http.calls) == 2
    assert no_log_records(caplog)


def test_the_inactive_report_on_fundamentals_marks_every_symbol_unknown(
    client: Client, http: HttpMock
):
    answer_quotes(http, "AAPL,MSFT", json=results(quote("AAPL"), quote("MSFT")))
    answer_fundamentals(http, "AAPL,MSFT", status=400, json=INACTIVE)

    assert client.get_fundamentals(["AAPL", "MSFT"]) == [
        UnknownSymbol("AAPL"),
        UnknownSymbol("MSFT"),
    ]
    assert len(http.calls) == 2


def test_the_inactive_report_on_quotes_marks_every_symbol_unknown_after_one_request(
    client: Client, http: HttpMock
):
    answer_quotes(http, "AAPL,MSFT", status=400, json=INACTIVE)

    assert client.get_fundamentals(["AAPL", "MSFT"]) == [
        UnknownSymbol("AAPL"),
        UnknownSymbol("MSFT"),
    ]
    assert sent(http) == [quotes_request("AAPL,MSFT")]


@pytest.mark.parametrize("on_quotes", [True, False], ids=["quotes", "fundamentals"])
def test_another_400_raises_for_the_whole_call(client: Client, http: HttpMock, on_quotes: bool):
    refused: dict[str, Any] = {"status": 400, "json": {"inactive_instruments": [], "detail": "x"}}
    if on_quotes:
        answer_quotes(http, "AAPL", **refused)
    else:
        answer_quotes(http, "AAPL", json=results(quote()))
        answer_fundamentals(http, "AAPL", **refused)

    with pytest.raises(RequestRefusedError) as raised:
        client.get_fundamentals("AAPL")

    assert raised.value.status == 400


# Many known symbols: one fundamentals request per batch of 100


def tickers(count: int) -> list[str]:
    """``count`` synthetic tickers, ``S0000`` upward."""
    return [f"S{n:04}" for n in range(count)]


def instrument_id(symbol: str) -> str:
    """A synthetic instrument id of its own for each ``tickers`` symbol."""
    return f"facade08-0000-4000-8000-{int(symbol[1:]):012}"


def instrument_url(symbol: str) -> str:
    return f"{INSTRUMENTS}{instrument_id(symbol)}/"


def answer_many(http: HttpMock, asked: list[str], fundamentals_batches: list[list[str]]) -> None:
    """Answer one quotes request for ``asked``, then one fundamentals request per batch.

    Each answer lists its records in reverse order, so only the instrument matches them.
    """
    answer_quotes(
        http,
        ",".join(asked),
        json=results(
            *(
                {
                    **quote(),
                    "symbol": symbol,
                    "instrument": instrument_url(symbol),
                    "instrument_id": instrument_id(symbol),
                }
                for symbol in reversed(asked)
            )
        ),
    )
    for batch in fundamentals_batches:
        answer_fundamentals(
            http,
            ",".join(batch),
            json=results(*(fundamentals(instrument=instrument_url(s)) for s in reversed(batch))),
        )


@pytest.mark.parametrize(("count", "sizes"), [(100, [100]), (101, [100, 1])], ids=["100", "101"])
def test_fundamentals_go_in_requests_of_at_most_100_symbols(
    client: Client, http: HttpMock, count: int, sizes: list[int]
):
    asked = tickers(count)
    answer_many(http, asked, [asked[:100], asked[100:]])

    entries = client.get_fundamentals(asked)

    assert [entry.symbol for entry in entries if isinstance(entry, Fundamentals)] == asked
    assert [(url, len(params["symbols"].split(","))) for _, url, params in sent(http)] == [
        (QUOTES, count),
        *((FUNDAMENTALS, size) for size in sizes),
    ]


def test_fundamentals_batches_are_joined_in_the_order_asked_with_an_unknown_in_place(
    client: Client, http: HttpMock
):
    asked = tickers(102)
    answer_many(http, asked, [asked[:100]])
    answer_fundamentals(
        http,
        ",".join(asked[100:]),
        json=results(fundamentals(instrument=instrument_url(asked[101])), None),
    )

    entries = client.get_fundamentals(asked)

    assert [entry.symbol for entry in entries] == asked
    assert entries[100] == UnknownSymbol(asked[100])
    assert isinstance(entries[101], Fundamentals)
    assert len(http.calls) == 3


def test_a_failed_second_fundamentals_batch_fails_the_whole_call(client: Client, http: HttpMock):
    asked = tickers(101)
    answer_many(http, asked, [asked[:100]])
    answer_fundamentals(http, asked[100], status=500, json={})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_fundamentals(asked)

    assert raised.value.status == 500
    assert len(http.calls) == 3


# Every symbol unknown


def test_every_symbol_unknown_gives_only_markers(client: Client, http: HttpMock):
    answer_quotes(http, "ZZZZ", json=results(None))

    assert client.get_fundamentals("zzzz") == [UnknownSymbol("ZZZZ")]
    assert sent(http) == [quotes_request("ZZZZ")]


def test_several_symbols_all_unknown_send_no_fundamentals_request(client: Client, http: HttpMock):
    answer_quotes(http, "ZZZZ,YYYY", json=results(None, None))

    assert client.get_fundamentals(["ZZZZ", "YYYY"]) == [
        UnknownSymbol("ZZZZ"),
        UnknownSymbol("YYYY"),
    ]
    assert len(http.calls) == 1


# Input rules


def test_symbols_are_trimmed_upper_cased_and_asked_once(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL,MSFT", json=results(quote("AAPL"), quote("MSFT")))
    answer_fundamentals(http, "AAPL,MSFT", json=results(fundamentals("AAPL"), fundamentals("MSFT")))

    entries = client.get_fundamentals([" aapl", "AAPL", "msft "])

    assert [entry.symbol for entry in entries] == ["AAPL", "MSFT"]
    assert sent(http) == [quotes_request("AAPL,MSFT"), fundamentals_request("AAPL,MSFT")]


def test_no_symbols_send_nothing(client: Client, http: HttpMock):
    assert client.get_fundamentals([]) == []
    assert http.calls == []


@pytest.mark.parametrize(
    ("symbols", "error", "message"),
    [
        (["AAPL", 5], TypeError, "input_symbols[1] must be a str, not int"),
        (["AAPL", "  "], ValueError, "input_symbols[1] must not be empty or blank"),
        (5, TypeError, "input_symbols must be a str or an iterable of str, not int"),
    ],
)
def test_a_bad_symbol_raises_before_any_request(
    client: Client, http: HttpMock, symbols: Any, error: type[Exception], message: str
):
    with pytest.raises(error) as raised:
        client.get_fundamentals(symbols)

    assert str(raised.value) == message
    assert http.calls == []


# An answer that doesn't hold one record per symbol sent

NO_MATCH = "a result's instrument matches no value sent"


@pytest.mark.parametrize(
    ("records", "reason"),
    [
        ([None], "the results don't match the values sent one to one"),
        ([None, None, None], "the results don't match the values sent one to one"),
        ([None, {"pe_ratio": "1"}], NO_MATCH),
        ([None, {"instrument": "https://api.robinhood.com/quotes/AAPL/"}], NO_MATCH),
        (
            [
                None,
                {
                    "instrument": f"https://api.robinhood.com/instruments/{'0' * 8}-0000-0000-0000-{'0' * 12}/"
                },
            ],
            NO_MATCH,
        ),
        ([None, {"instrument": "http://[::1"}], NO_MATCH),
        ([None, "not an object"], "a result isn't an object"),
    ],
    ids=["short", "long", "no-instrument", "not-instruments", "no-ref", "unparsable", "scalar"],
)
def test_records_that_dont_match_the_symbols_raise(
    client: Client, http: HttpMock, records: list[Any], reason: str
):
    answer_quotes(http, "AAPL,MSFT", json=results(quote("AAPL"), quote("MSFT")))
    answer_fundamentals(http, "AAPL,MSFT", json={"results": records})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_fundamentals(["AAPL", "MSFT"])

    assert str(raised.value).endswith(f"/fundamentals/: {reason}; {ANSWER_CLAUSE}")
    assert (raised.value.status, raised.value.body) == (None, {"results": records})


def test_two_records_for_one_instrument_raise(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL,MSFT", json=results(quote("AAPL"), quote("MSFT")))
    answer_fundamentals(http, "AAPL,MSFT", json=results(fundamentals("AAPL"), fundamentals("AAPL")))

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": two results have the same instrument; {re.escape(ANSWER_CLAUSE)}$",
    ):
        client.get_fundamentals(["AAPL", "MSFT"])


# A failure at either request raises the request path's exception


FAILURES: list[tuple[dict[str, Any], type[Exception]]] = [
    ({"status": 500, "json": {"detail": "x"}}, greenrobin_stocks.RequestRefusedError),
    ({"status": 404, "json": {"detail": "x"}}, greenrobin_stocks.RequestRefusedError),
    ({"body": httpx2.ReadTimeout("synthetic")}, greenrobin_stocks.RequestTimeoutError),
    ({"body": "not json"}, greenrobin_stocks.UnexpectedResponseError),
]
FAILURE_IDS = ["500", "404", "timeout", "not-json"]


@pytest.mark.parametrize(("reply", "error"), FAILURES, ids=FAILURE_IDS)
@pytest.mark.parametrize("on_quotes", [True, False], ids=["quotes", "fundamentals"])
def test_a_failing_request_raises_for_the_whole_call(
    client: Client,
    http: HttpMock,
    reply: dict[str, Any],
    error: type[Exception],
    on_quotes: bool,
):
    if on_quotes:
        answer_quotes(http, "AAPL", **reply)
    else:
        answer_quotes(http, "AAPL", json=results(quote()))
        answer_fundamentals(http, "AAPL", **reply)

    with pytest.raises(error) as raised:
        client.get_fundamentals("AAPL")

    assert type(raised.value) is error


# Nothing remembered


def test_a_repeated_call_sends_its_requests_again(client: Client, http: HttpMock):
    for _ in range(2):
        answer_quotes(http, "AAPL", json=results(quote()))
    answer_fundamentals(http, "AAPL", json=results(fundamentals()))
    answer_fundamentals(http, "AAPL", status=500, json={"detail": "x"})
    answer_fundamentals(http, "AAPL", json=results(fundamentals()))

    first = client.get_fundamentals("AAPL")
    with pytest.raises(RequestRefusedError):
        client.get_fundamentals("AAPL")
    again = client.get_fundamentals("AAPL")

    assert len(http.calls) == 6
    assert first[0] is not again[0]
