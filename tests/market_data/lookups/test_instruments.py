"""The instrument methods on both clients: batched, unknown symbols marked or raised.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent.
"""

import datetime
import inspect
import logging
from decimal import Decimal
from typing import Any

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    RequestRefusedError,
    RequestTimeoutError,
    StockInstrument,
    UnexpectedResponseError,
    UnknownSymbol,
    UnknownSymbolError,
)
from greenrobin_stocks._market_data import _lookups
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.market_data.lookups.fixtures import (
    AAPL_ID,
    AAPL_URL,
    API,
    EMPTY_PAGE,
    INSTRUMENTS,
    MSFT_URL,
    aapl,
    instrument_page,
    load,
    msft,
    page,
)

pytestmark = pytest.mark.unit

METHODS = (
    "get_instruments_by_symbols",
    "get_instrument_by_url",
    "get_name_by_symbol",
    "get_name_by_url",
    "get_symbol_by_url",
    "find_instrument_data",
)
URL_METHODS = ("get_instrument_by_url", "get_name_by_url", "get_symbol_by_url")
REFUSED_URLS = [
    pytest.param(f"http://api.robinhood.com/instruments/{AAPL_ID}/", id="http"),
    pytest.param(f"https://example.com/instruments/{AAPL_ID}/", id="other-host"),
    pytest.param(
        f"https://api.robinhood.com@example.com/instruments/{AAPL_ID}/", id="host-confusion"
    ),
    pytest.param(f"{API}/quotes/{AAPL_ID}/", id="not-an-instrument"),
    pytest.param(f"{AAPL_URL}?symbol=AAPL", id="query"),
    pytest.param(42, id="not-a-str"),
]


def sent(http: HttpMock) -> list[tuple[str, str, dict[str, str]]]:
    """Each request as (method, URL without its query, query parameters)."""
    return [
        (
            call.request.method,
            str(call.request.url.copy_with(query=None)),
            dict(call.request.url.params),
        )
        for call in http.calls
    ]


def symbol_request(symbol: str) -> tuple[str, str, dict[str, str]]:
    return ("GET", INSTRUMENTS, {"symbol": symbol})


def answer_symbol(http: HttpMock, symbol: str, **reply: Any) -> None:
    http.get(INSTRUMENTS, query={"symbol": symbol}, **reply)


def call(client: Client, method: str, *args: object) -> object:
    return getattr(client, method)(*args)


# The committed fixture read as a model


def test_one_symbol_reads_one_instrument_model_with_its_kinds(client: Client, http: HttpMock):
    fixture = instrument_page()
    answer_symbol(http, "AAPL", json=fixture)

    [instrument] = client.get_instruments_by_symbols(["aapl"])

    assert isinstance(instrument, StockInstrument)
    record = fixture["results"][0]
    assert instrument.raw == record
    assert (instrument.id, instrument.url, instrument.symbol) == (AAPL_ID, AAPL_URL, "AAPL")
    assert (instrument.name, instrument.simple_name) == (record["name"], record["simple_name"])
    assert (instrument.state, instrument.tradability, instrument.type) == (
        "active",
        "tradable",
        "stock",
    )
    assert instrument.tradable_chain_id == record["tradable_chain_id"]
    assert instrument.margin_initial_ratio == Decimal("0.5555")
    assert instrument.maintenance_ratio == Decimal("0.5555")
    assert instrument.day_trade_ratio == Decimal("0.5555")
    assert instrument.default_collar_fraction == Decimal("0.05")
    assert instrument.min_tick_size is None
    assert instrument.list_date == datetime.date(2026, 1, 2)
    assert instrument.raw["bloomberg_unique"] == record["bloomberg_unique"]
    assert not hasattr(instrument, "bloomberg_unique")
    assert sent(http) == [symbol_request("AAPL")]


def test_a_set_min_tick_size_reads_its_written_digits(client: Client, http: HttpMock):
    fixture = instrument_page()
    fixture["results"][0]["min_tick_size"] = "0.0100"
    answer_symbol(http, "AAPL", json=fixture)

    [instrument] = client.get_instruments_by_symbols("AAPL")

    assert isinstance(instrument, StockInstrument)
    assert instrument.min_tick_size == Decimal("0.0100")
    assert str(instrument.min_tick_size) == "0.0100"


# One request per symbol, the unknown one marked in place


def test_an_unknown_symbol_among_several_is_marked_in_place_with_one_request_each(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    answer_symbol(http, "AAPL", json=instrument_page())
    answer_symbol(http, "ZZZZ", json=EMPTY_PAGE)
    answer_symbol(http, "MSFT", json=page(msft()))

    entries = client.get_instruments_by_symbols(["AAPL", "ZZZZ", "MSFT"])

    assert [type(entry) for entry in entries] == [StockInstrument, UnknownSymbol, StockInstrument]
    first, second, third = entries
    assert isinstance(first, StockInstrument)
    assert first.symbol == "AAPL"
    assert second == UnknownSymbol("ZZZZ")
    assert isinstance(third, StockInstrument)
    assert third.url == MSFT_URL
    assert sent(http) == [symbol_request("AAPL"), symbol_request("ZZZZ"), symbol_request("MSFT")]
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
    assert [r for r in caplog.records if r.name.startswith("greenrobin_stocks._market_data")] == []


# Every symbol unknown


@pytest.mark.parametrize(
    ("given", "expected"),
    [("zzzz", ["ZZZZ"]), (["ZZZZ", "YYYY"], ["ZZZZ", "YYYY"])],
    ids=["one-str", "several"],
)
def test_only_unknown_symbols_give_only_markers(
    client: Client, http: HttpMock, given: object, expected: list[str]
):
    for symbol in expected:
        answer_symbol(http, symbol, json=EMPTY_PAGE)

    entries = client.get_instruments_by_symbols(given)  # pyright: ignore[reportArgumentType] -- str or list

    assert entries == [UnknownSymbol(symbol) for symbol in expected]
    assert sent(http) == [symbol_request(symbol) for symbol in expected]


# Normalized and taken once; no symbol, no request


def test_repeated_symbols_are_looked_up_once(client: Client, http: HttpMock):
    answer_symbol(http, "AAPL", json=instrument_page())

    entries = client.get_instruments_by_symbols(["aapl", " AAPL "])

    assert len(entries) == 1
    assert sent(http) == [symbol_request("AAPL")]


def test_no_symbols_send_nothing(client: Client, http: HttpMock):
    assert client.get_instruments_by_symbols([]) == []
    assert http.calls == []


# Refused before any request


@pytest.mark.parametrize(
    ("given", "error", "message"),
    [
        (["AAPL", 42], TypeError, r"^input_symbols\[1\] must be a str, not int$"),
        (["AAPL", " "], ValueError, r"^input_symbols\[1\] is empty after trimming$"),
        (42, TypeError, r"^input_symbols must be a str or an iterable of str, not int$"),
    ],
)
def test_a_bad_symbol_is_refused_before_any_request(
    client: Client, http: HttpMock, given: object, error: type[Exception], message: str
):
    with pytest.raises(error, match=message):
        client.get_instruments_by_symbols(given)  # pyright: ignore[reportArgumentType] -- refused input
    assert http.calls == []


# A failure raises for the whole call


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
        ({"body": "<html>not json</html>"}, UnexpectedResponseError),
    ],
    ids=["500", "timeout", "not-json"],
)
def test_a_failed_request_raises_for_the_whole_call(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    answer_symbol(http, "AAPL", json=instrument_page())
    answer_symbol(http, "MSFT", **reply)

    with pytest.raises(Exception) as raised:  # noqa: PT011 -- the class is checked exactly below
        client.get_instruments_by_symbols(["AAPL", "MSFT"])

    assert type(raised.value) is error
    assert sent(http) == [symbol_request("AAPL"), symbol_request("MSFT")]


def test_more_than_one_instrument_for_a_symbol_is_refused(client: Client, http: HttpMock):
    answer = page(aapl(), msft())
    answer_symbol(http, "AAPL", json=answer)

    with pytest.raises(
        UnexpectedResponseError,
        match=r"^Unexpected answer: GET https://api\.robinhood\.com/instruments/: "
        r"more than one instrument$",
    ) as raised:
        client.get_instruments_by_symbols("AAPL")

    assert (raised.value.status, raised.value.body) == (None, answer)


@pytest.mark.parametrize("answer", [{"next": None}, {"results": None}, []], ids=repr)
def test_an_answer_without_a_results_list_is_refused(
    client: Client, http: HttpMock, answer: object
):
    answer_symbol(http, "AAPL", json=answer)

    with pytest.raises(UnexpectedResponseError, match=r": no results list$") as raised:
        client.get_instruments_by_symbols("AAPL")

    assert (raised.value.status, raised.value.body) == (None, answer)


@pytest.mark.parametrize("item", ["AAPL", ["AAPL"], 42], ids=repr)
def test_a_result_that_isnt_an_object_is_refused(client: Client, http: HttpMock, item: object):
    answer = {"next": None, "results": [item]}
    answer_symbol(http, "AAPL", json=answer)

    with pytest.raises(UnexpectedResponseError, match=r": a result isn't an object$") as raised:
        client.get_instruments_by_symbols("AAPL")

    assert (raised.value.status, raised.value.body) == (None, answer)


# The name by symbol


def test_the_name_by_symbol_is_the_simple_name(client: Client, http: HttpMock):
    fixture = load("get_name_by_symbol")
    answer_symbol(http, "AAPL", json=fixture)

    assert client.get_name_by_symbol("aapl") == fixture["results"][0]["simple_name"]
    assert sent(http) == [symbol_request("AAPL")]


@pytest.mark.parametrize("simple_name", [None, ""], ids=["null", "empty"])
def test_the_name_by_symbol_falls_back_to_the_name(
    client: Client, http: HttpMock, simple_name: str | None
):
    record = aapl()
    record["simple_name"] = simple_name
    answer_symbol(http, "AAPL", json=page(record))

    assert client.get_name_by_symbol("AAPL") == record["name"]


def test_an_instrument_without_either_name_is_refused_naming_the_symbol(
    client: Client, http: HttpMock
):
    record = aapl()
    record["simple_name"] = None
    del record["name"]
    answer_symbol(http, "AAPL", json=page(record))

    with pytest.raises(IncompleteResponseError) as raised:
        client.get_name_by_symbol("AAPL")

    assert (raised.value.field, raised.value.subject) == ("name", "AAPL")


def test_the_name_of_an_unknown_symbol_raises_naming_it(client: Client, http: HttpMock):
    answer_symbol(http, "ZZZZ", json=EMPTY_PAGE)

    with pytest.raises(UnknownSymbolError) as raised:
        client.get_name_by_symbol(" zzzz")

    assert raised.value.symbol == "ZZZZ"
    assert "'ZZZZ'" in str(raised.value)


@pytest.mark.parametrize(
    ("given", "error"), [(42, TypeError), ("  ", ValueError)], ids=["int", "blank"]
)
def test_a_bad_symbol_for_the_name_is_refused_before_any_request(
    client: Client, http: HttpMock, given: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^symbol "):
        client.get_name_by_symbol(given)  # pyright: ignore[reportArgumentType] -- refused input
    assert http.calls == []


# By URL, on the committed fixtures


def test_the_instrument_by_url(client: Client, http: HttpMock):
    http.get(AAPL_URL, json=load("get_instrument_by_url"))

    instrument = client.get_instrument_by_url(AAPL_URL)

    assert isinstance(instrument, StockInstrument)
    assert (instrument.id, instrument.symbol) == (AAPL_ID, "AAPL")
    assert sent(http) == [("GET", AAPL_URL, {})]


def test_the_name_by_url(client: Client, http: HttpMock):
    fixture = load("get_name_by_url")
    http.get(AAPL_URL, json=fixture)

    assert client.get_name_by_url(AAPL_URL) == fixture["simple_name"]
    assert sent(http) == [("GET", AAPL_URL, {})]


def test_the_name_by_url_falls_back_to_the_name(client: Client, http: HttpMock):
    record = aapl()
    record["simple_name"] = None
    http.get(AAPL_URL, json=record)

    assert client.get_name_by_url(AAPL_URL) == record["name"]


def test_the_symbol_by_url(client: Client, http: HttpMock):
    http.get(AAPL_URL, json=load("get_symbol_by_url"))

    assert client.get_symbol_by_url(AAPL_URL) == "AAPL"
    assert sent(http) == [("GET", AAPL_URL, {})]


@pytest.mark.parametrize(
    ("method", "field", "missing"),
    [
        ("get_name_by_url", "name", ("simple_name", "name")),
        ("get_symbol_by_url", "symbol", ("symbol",)),
    ],
)
def test_a_missing_name_or_symbol_by_url_is_refused_naming_the_url(
    client: Client, http: HttpMock, method: str, field: str, missing: tuple[str, ...]
):
    record = aapl()
    for key in missing:
        record[key] = None
    http.get(AAPL_URL, json=record)

    with pytest.raises(IncompleteResponseError) as raised:
        call(client, method, AAPL_URL)

    assert (raised.value.field, raised.value.subject) == (field, AAPL_URL)


# A failure status reaches the caller


@pytest.mark.parametrize("method", URL_METHODS)
@pytest.mark.parametrize("status", [404, 500])
def test_a_failure_status_by_url_raises_with_its_status(
    client: Client, http: HttpMock, method: str, status: int
):
    http.get(AAPL_URL, status=status, json={"detail": "Not found."})

    with pytest.raises(RequestRefusedError) as raised:
        call(client, method, AAPL_URL)

    assert type(raised.value) is RequestRefusedError
    assert raised.value.status == status
    assert len(http.calls) == 1


# Refused before any request


@pytest.mark.parametrize("method", URL_METHODS)
@pytest.mark.parametrize("url", REFUSED_URLS)
def test_a_bad_url_is_refused_before_any_request(
    client: Client, http: HttpMock, method: str, url: object
):
    with pytest.raises((TypeError, ValueError), match=r"^url "):
        call(client, method, url)
    assert http.calls == []


# The search


def test_the_search_reads_the_committed_fixture(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"query": "apple"}, json=load("find_instrument_data"))

    found = client.find_instrument_data("apple")

    assert [instrument.symbol for instrument in found] == ["AAPL"]
    assert all(isinstance(instrument, StockInstrument) for instrument in found)
    assert sent(http) == [("GET", INSTRUMENTS, {"query": "apple"})]


def test_the_search_reads_index_instruments_without_a_chain(client: Client, http: HttpMock):
    fixture = load("index-find_instrument_data-SPX")
    http.get(INSTRUMENTS, query={"query": "SPX"}, json=fixture)

    found = client.find_instrument_data("SPX")

    assert [i.symbol for i in found] == [r["symbol"] for r in fixture["results"]]
    chainless = [i for i in found if i.raw["tradable_chain_id"] is None]
    assert chainless
    assert all(i.tradable_chain_id is None for i in chainless)


def test_the_search_reads_every_page_in_order(client: Client, http: HttpMock):
    second = f"{INSTRUMENTS}?cursor=c2&query=apple"
    http.get(INSTRUMENTS, query={"query": "apple"}, json=page(aapl(), link=second))
    http.get(second, json=page(msft()))

    found = client.find_instrument_data("apple")

    assert [instrument.symbol for instrument in found] == ["AAPL", "MSFT"]
    assert sent(http) == [
        ("GET", INSTRUMENTS, {"query": "apple"}),
        ("GET", INSTRUMENTS, {"cursor": "c2", "query": "apple"}),
    ]


def test_a_search_matching_nothing_gives_an_empty_list(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"query": "nothing"}, json=EMPTY_PAGE)

    assert client.find_instrument_data("nothing") == []


def test_the_search_query_is_sent_trimmed(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"query": "apple"}, json=EMPTY_PAGE)

    client.find_instrument_data("  apple ")

    assert sent(http) == [("GET", INSTRUMENTS, {"query": "apple"})]


@pytest.mark.parametrize(
    ("given", "error", "message"),
    [
        (None, TypeError, r"^query must be a str, not NoneType$"),
        (123, TypeError, r"^query must be a str, not int$"),
        ("", ValueError, r"^query is empty after trimming$"),
        ("  ", ValueError, r"^query is empty after trimming$"),
    ],
    ids=["none", "int", "empty", "blank"],
)
def test_a_bad_search_query_is_refused_before_any_request(
    client: Client, http: HttpMock, given: object, error: type[Exception], message: str
):
    with pytest.raises(error, match=message):
        client.find_instrument_data(given)  # pyright: ignore[reportArgumentType] -- refused input
    assert http.calls == []


def test_a_failing_later_page_raises(client: Client, http: HttpMock):
    second = f"{INSTRUMENTS}?cursor=c2&query=apple"
    http.get(INSTRUMENTS, query={"query": "apple"}, json=page(aapl(), link=second))
    http.get(second, status=500, json={})

    with pytest.raises(RequestRefusedError):
        client.find_instrument_data("apple")
    assert len(http.calls) == 2


# Nothing remembered


def test_each_call_asks_again_after_an_unknown_a_failure_and_a_success(
    client: Client, http: HttpMock
):
    answer_symbol(http, "AAPL", json=EMPTY_PAGE)
    answer_symbol(http, "AAPL", status=500, json={})
    answer_symbol(http, "AAPL", json=instrument_page())

    assert client.get_instruments_by_symbols("AAPL") == [UnknownSymbol("AAPL")]
    with pytest.raises(RequestRefusedError):
        client.get_instruments_by_symbols("AAPL")
    [first] = client.get_instruments_by_symbols("AAPL")
    [again] = client.get_instruments_by_symbols("AAPL")

    assert isinstance(first, StockInstrument)
    assert isinstance(again, StockInstrument)
    assert first is not again
    assert sent(http) == [symbol_request("AAPL")] * 4


def test_the_name_by_symbol_asks_again_after_an_unknown_symbol(client: Client, http: HttpMock):
    answer_symbol(http, "AAPL", json=EMPTY_PAGE)
    answer_symbol(http, "AAPL", json=instrument_page())

    with pytest.raises(UnknownSymbolError):
        client.get_name_by_symbol("AAPL")
    assert client.get_name_by_symbol("AAPL") == "xxxxx"
    assert client.get_name_by_symbol("AAPL") == "xxxxx"
    assert len(http.calls) == 3


def test_the_instrument_by_url_asks_again_after_a_failure(client: Client, http: HttpMock):
    http.get(AAPL_URL, status=404, json={})
    http.get(AAPL_URL, json=aapl())

    with pytest.raises(RequestRefusedError):
        client.get_instrument_by_url(AAPL_URL)
    first = client.get_instrument_by_url(AAPL_URL)
    again = client.get_instrument_by_url(AAPL_URL)

    assert first is not again
    assert len(http.calls) == 3


# The surface


@pytest.mark.parametrize("name", METHODS)
@pytest.mark.parametrize("mixin", [_lookups.SyncMethods, _lookups.AsyncMethods])
def test_each_method_follows_the_convention(mixin: type, name: str):
    assert_follows_convention(getattr(mixin, name))


@pytest.mark.parametrize("name", METHODS)
def test_each_method_has_one_signature_on_both_clients(name: str):
    sync_method = getattr(greenrobin_stocks.Client, name)
    async_method = getattr(greenrobin_stocks.AsyncClient, name)

    assert inspect.signature(sync_method) == inspect.signature(async_method)
    assert inspect.iscoroutinefunction(async_method)
    assert not inspect.iscoroutinefunction(sync_method)
    assert "info" not in inspect.signature(sync_method).parameters
    assert inspect.getdoc(sync_method)
    assert inspect.getdoc(async_method)


def test_the_batched_lookup_is_annotated_with_its_marker():
    for client_class in (greenrobin_stocks.Client, greenrobin_stocks.AsyncClient):
        signature = inspect.signature(client_class.get_instruments_by_symbols)
        assert signature.return_annotation == list[StockInstrument | UnknownSymbol]
        assert list(signature.parameters) == ["self", "input_symbols"]


def test_the_classes_are_exported_and_documented():
    for cls in (StockInstrument, UnknownSymbol, UnknownSymbolError, IncompleteResponseError):
        assert cls.__name__ in greenrobin_stocks.__all__
        assert getattr(greenrobin_stocks, cls.__name__) is cls
        assert inspect.getdoc(cls)
