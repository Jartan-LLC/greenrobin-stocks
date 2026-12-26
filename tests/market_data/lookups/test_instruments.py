"""The instrument methods on both clients: batched, unknown symbols marked or raised.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent.
"""

import datetime
import inspect
import logging
import math
import re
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
    StockInstrumentTradability,
    UnexpectedResponseError,
    UnknownSymbol,
    UnknownSymbolError,
)
from greenrobin_stocks._market_data import _lookups
from greenrobin_stocks._market_data._lookups import instruments
from greenrobin_stocks._market_data._lookups.instruments import INSTRUMENT_SYMBOLS_BATCH
from greenrobin_stocks._models.base import UnreadableFieldError, build, declared_fields
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.declared_keys import assert_kept_in_raw, assert_last_declared_fields
from tests.market_data.lookups.fixtures import (
    AAPL_ID,
    AAPL_URL,
    API,
    EMPTY_PAGE,
    INSTRUMENTS,
    MSFT_ID,
    MSFT_URL,
    aapl,
    instrument_page,
    load,
    msft,
    page,
    sent,
)
from tests.support import ANSWER_CLAUSE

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
# Robinhood's report when every symbol sent is inactive, with synthetic ids.
INACTIVE: dict[str, Any] = {"inactive_instruments": [AAPL_ID, MSFT_ID]}


def symbol_request(symbol: str) -> tuple[str, str, dict[str, str]]:
    return ("GET", INSTRUMENTS, {"symbol": symbol})


def answer_symbol(http: HttpMock, symbol: str, **reply: Any) -> None:
    http.get(INSTRUMENTS, query={"symbol": symbol}, **reply)


def symbols_request(symbols: list[str]) -> tuple[str, str, dict[str, str]]:
    return ("GET", INSTRUMENTS, {"symbols": ",".join(symbols)})


def answer_symbols(http: HttpMock, symbols: list[str], **reply: Any) -> None:
    http.get(INSTRUMENTS, query={"symbols": ",".join(symbols)}, **reply)


def record(symbol: str) -> dict[str, Any]:
    """A synthetic instrument record for ``symbol``."""
    item = aapl()
    item["symbol"] = symbol
    return item


def call(client: Client, method: str, *args: object) -> object:
    return getattr(client, method)(*args)


# The committed fixture read as a model


def test_one_symbol_reads_one_instrument_model_with_its_kinds(client: Client, http: HttpMock):
    fixture = instrument_page()
    answer_symbols(http, ["AAPL"], json=fixture)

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
    assert instrument.bloomberg_unique == record["bloomberg_unique"]
    assert instrument.raw["otc_market_tier"] == record["otc_market_tier"]
    assert not hasattr(instrument, "otc_market_tier")
    assert sent(http) == [symbols_request(["AAPL"])]


def test_a_set_min_tick_size_reads_its_written_digits(client: Client, http: HttpMock):
    fixture = instrument_page()
    fixture["results"][0]["min_tick_size"] = "0.0100"
    answer_symbols(http, ["AAPL"], json=fixture)

    [instrument] = client.get_instruments_by_symbols("AAPL")

    assert isinstance(instrument, StockInstrument)
    assert instrument.min_tick_size == Decimal("0.0100")
    assert str(instrument.min_tick_size) == "0.0100"


# Batched by ``?symbols=``, the unknown one marked in place

SYMBOLS = ["AAPL", "MSFT", "GOOG", "NVDA", "AMZN"]


@pytest.fixture
def batch_of_two(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fix the batch at two symbols, for the cases that ask three symbols to span two batches."""
    monkeypatch.setattr(instruments, "INSTRUMENT_SYMBOLS_BATCH", 2)


@pytest.mark.parametrize("count", [1, 2, 3, 5])
def test_symbols_go_out_in_batches_of_the_constant_in_the_order_asked(
    client: Client, http: HttpMock, count: int
):
    # GIVEN each batch answered with its items in reverse order
    asked = SYMBOLS[:count]
    batches = [
        asked[start : start + INSTRUMENT_SYMBOLS_BATCH]
        for start in range(0, count, INSTRUMENT_SYMBOLS_BATCH)
    ]
    for batch in batches:
        answer_symbols(http, batch, json=page(*[record(symbol) for symbol in reversed(batch)]))

    entries = client.get_instruments_by_symbols(asked)

    # THEN ceil(N / B) requests of at most B symbols, and one entry per symbol in order
    assert len(sent(http)) == math.ceil(count / INSTRUMENT_SYMBOLS_BATCH)
    assert sent(http) == [symbols_request(batch) for batch in batches]
    assert [
        entry.symbol if isinstance(entry, StockInstrument) else entry for entry in entries
    ] == asked


@pytest.mark.usefixtures("batch_of_two")
def test_an_unknown_symbol_among_several_is_marked_in_place(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    answer_symbols(http, ["AAPL", "ZZZZ"], json=page(aapl(), None))
    answer_symbols(http, ["MSFT"], json=page(msft()))

    entries = client.get_instruments_by_symbols(["AAPL", "ZZZZ", "MSFT"])

    assert [type(entry) for entry in entries] == [StockInstrument, UnknownSymbol, StockInstrument]
    first, second, third = entries
    assert isinstance(first, StockInstrument)
    assert first.symbol == "AAPL"
    assert second == UnknownSymbol("ZZZZ")
    assert isinstance(third, StockInstrument)
    assert third.url == MSFT_URL
    assert sent(http) == [symbols_request(["AAPL", "ZZZZ"]), symbols_request(["MSFT"])]
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
    assert [r for r in caplog.records if r.name.startswith("greenrobin_stocks._market_data")] == []


@pytest.mark.parametrize(
    "answer",
    [page(aapl(), None), page(None, aapl()), page(aapl())],
    ids=["null", "null-first", "omitted"],
)
def test_an_unknown_symbol_answered_null_or_omitted_is_marked(
    client: Client, http: HttpMock, answer: dict[str, Any]
):
    answer_symbols(http, ["AAPL", "ZZZZ"], json=answer)

    entries = client.get_instruments_by_symbols(["AAPL", "ZZZZ"])

    first, second = entries
    assert isinstance(first, StockInstrument)
    assert first.symbol == "AAPL"
    assert second == UnknownSymbol("ZZZZ")
    assert sent(http) == [symbols_request(["AAPL", "ZZZZ"])]


@pytest.mark.usefixtures("batch_of_two")
def test_an_all_inactive_batch_marks_each_of_its_symbols(client: Client, http: HttpMock):
    answer_symbols(http, ["ZZZZ", "YYYY"], status=400, json=INACTIVE)
    answer_symbols(http, ["AAPL"], json=page(aapl()))

    entries = client.get_instruments_by_symbols(["ZZZZ", "YYYY", "AAPL"])

    assert entries[:2] == [UnknownSymbol("ZZZZ"), UnknownSymbol("YYYY")]
    assert isinstance(entries[2], StockInstrument)
    assert sent(http) == [symbols_request(["ZZZZ", "YYYY"]), symbols_request(["AAPL"])]


# Every symbol unknown


@pytest.mark.parametrize(
    ("given", "expected"),
    [("zzzz", ["ZZZZ"]), (["ZZZZ", "YYYY"], ["ZZZZ", "YYYY"])],
    ids=["one-str", "several"],
)
def test_only_unknown_symbols_give_only_markers(
    client: Client, http: HttpMock, given: object, expected: list[str]
):
    answer_symbols(http, expected, json=EMPTY_PAGE)

    entries = client.get_instruments_by_symbols(given)  # pyright: ignore[reportArgumentType] -- str or list

    assert entries == [UnknownSymbol(symbol) for symbol in expected]
    assert sent(http) == [symbols_request(expected)]


# Normalized and taken once; no symbol, no request


def test_repeated_symbols_are_looked_up_once(client: Client, http: HttpMock):
    answer_symbols(http, ["AAPL"], json=instrument_page())

    entries = client.get_instruments_by_symbols(["aapl", " AAPL "])

    assert len(entries) == 1
    assert sent(http) == [symbols_request(["AAPL"])]


def test_no_symbols_send_nothing(client: Client, http: HttpMock):
    assert client.get_instruments_by_symbols([]) == []
    assert http.calls == []


@pytest.mark.parametrize(
    ("given", "error", "message"),
    [
        (["AAPL", 42], TypeError, r"^input_symbols\[1\] must be a str, not int$"),
        (["AAPL", " "], ValueError, r"^input_symbols\[1\] must not be empty or blank$"),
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
    answer_symbols(http, ["AAPL", "MSFT"], **reply)

    with pytest.raises(error) as raised:
        client.get_instruments_by_symbols(["AAPL", "MSFT"])

    assert type(raised.value) is error
    assert sent(http) == [symbols_request(["AAPL", "MSFT"])]


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (
            page(aapl(), link=f"{INSTRUMENTS}?cursor=c2&symbols=AAPL,MSFT"),
            "the answer has a next link, so it may leave out a symbol sent",
        ),
        (
            page(aapl(), msft(), record("GOOG")),
            "the results don't match the values sent one to one",
        ),
        (page(aapl(), record("NVDA")), "a result's symbol matches no value sent"),
        (page(aapl(), aapl()), "two results have the same symbol"),
    ],
    ids=["next-link", "extra-item", "unsent-symbol", "repeated-symbol"],
)
@pytest.mark.usefixtures("batch_of_two")
def test_a_batch_answer_that_doesnt_match_its_symbols_raises_and_no_later_batch_goes_out(
    client: Client, http: HttpMock, answer: dict[str, Any], reason: str
):
    # GIVEN three symbols, the first batch's answer refused; the second batch is answerable
    answer_symbols(http, ["AAPL", "MSFT"], json=answer)
    answer_symbols(http, ["NVDA"], json=page(record("NVDA")))

    with pytest.raises(
        UnexpectedResponseError,
        match=(
            rf"^unexpected answer: GET https://api\.robinhood\.com/instruments/: {reason}; "
            rf"{re.escape(ANSWER_CLAUSE)}$"
        ),
    ) as raised:
        client.get_instruments_by_symbols(["AAPL", "MSFT", "NVDA"])

    assert (raised.value.status, raised.value.body) == (None, answer)
    assert sent(http) == [symbols_request(["AAPL", "MSFT"])]


@pytest.mark.parametrize("answer", [{"next": None}, {"results": None}, []], ids=repr)
def test_a_batch_answer_without_a_results_list_is_refused(
    client: Client, http: HttpMock, answer: object
):
    answer_symbols(http, ["AAPL"], json=answer)

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the answer has no results list; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        client.get_instruments_by_symbols("AAPL")

    assert (raised.value.status, raised.value.body) == (None, answer)


# The one-symbol lookup's refusals, through ``get_name_by_symbol``


def test_more_than_one_instrument_for_a_symbol_is_refused(client: Client, http: HttpMock):
    answer = page(aapl(), msft())
    answer_symbol(http, "AAPL", json=answer)

    with pytest.raises(
        UnexpectedResponseError,
        match=r"^unexpected answer: GET https://api\.robinhood\.com/instruments/: "
        rf"the answer holds more than one instrument; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        client.get_name_by_symbol("AAPL")

    assert (raised.value.status, raised.value.body) == (None, answer)


@pytest.mark.parametrize("answer", [{"next": None}, {"results": None}, []], ids=repr)
def test_an_answer_without_a_results_list_is_refused(
    client: Client, http: HttpMock, answer: object
):
    answer_symbol(http, "AAPL", json=answer)

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the answer has no results list; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        client.get_name_by_symbol("AAPL")

    assert (raised.value.status, raised.value.body) == (None, answer)


@pytest.mark.parametrize("item", ["AAPL", ["AAPL"], 42], ids=repr)
def test_a_result_that_isnt_an_object_is_refused(client: Client, http: HttpMock, item: object):
    answer = {"next": None, "results": [item]}
    answer_symbol(http, "AAPL", json=answer)

    with pytest.raises(
        UnexpectedResponseError, match=rf": a result isn't an object; {re.escape(ANSWER_CLAUSE)}$"
    ) as raised:
        client.get_name_by_symbol("AAPL")

    assert (raised.value.status, raised.value.body) == (None, answer)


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
        ("", ValueError, r"^query must not be empty or blank$"),
        ("  ", ValueError, r"^query must not be empty or blank$"),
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
    answer_symbols(http, ["AAPL"], json=EMPTY_PAGE)
    answer_symbols(http, ["AAPL"], status=500, json={})
    answer_symbols(http, ["AAPL"], json=instrument_page())

    assert client.get_instruments_by_symbols("AAPL") == [UnknownSymbol("AAPL")]
    with pytest.raises(RequestRefusedError):
        client.get_instruments_by_symbols("AAPL")
    [first] = client.get_instruments_by_symbols("AAPL")
    [again] = client.get_instruments_by_symbols("AAPL")

    assert isinstance(first, StockInstrument)
    assert isinstance(again, StockInstrument)
    assert first is not again
    assert sent(http) == [symbols_request(["AAPL"])] * 4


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


@pytest.mark.parametrize("client_class", [greenrobin_stocks.Client, greenrobin_stocks.AsyncClient])
def test_the_instrument_docstrings_state_the_batching_without_its_size(
    client_class: type[Client] | type[greenrobin_stocks.AsyncClient],
):
    # The size lives in INSTRUMENT_SYMBOLS_BATCH only, so a change to it can't leave the
    # reference stating a stale number.
    doc = " ".join((inspect.getdoc(client_class.get_instruments_by_symbols) or "").split())

    assert "?symbols=" in doc
    assert re.findall(r"\d+ symbols", doc) == []


def test_the_classes_are_exported_and_documented():
    for cls in (StockInstrument, UnknownSymbol, UnknownSymbolError, IncompleteResponseError):
        assert cls.__name__ in greenrobin_stocks.__all__
        assert getattr(greenrobin_stocks, cls.__name__) is cls
        assert inspect.getdoc(cls)


# The keys seen set live, and the keys seen only null or empty

# Each key the instrument declares from the live reads: the value sent, and the value read.
INSTRUMENT_KEYS: dict[str, tuple[object, object]] = {
    "affiliate": ("synthetic-affiliate", "synthetic-affiliate"),
    "affiliate_tradability": ("synthetic-tradability", "synthetic-tradability"),
    "all_day_tradability": ("synthetic-tradability", "synthetic-tradability"),
    "bloomberg_unique": ("EQ0000000000000001", "EQ0000000000000001"),
    "car_required": (False, False),
    "country": ("US", "US"),
    "default_preset_percent_limit": ("0.05", Decimal("0.05")),
    "extended_hours_fractional_tradability": (True, True),
    "fractional_tradability": ("synthetic-tradability", "synthetic-tradability"),
    "high_risk_maintenance_ratio": ("0.5000", Decimal("0.5000")),
    "ipo_access_supports_dsp": (False, False),
    "is_high_investment_risk": (False, False),
    "is_high_risk_for_social": (True, True),
    "is_spac": (False, False),
    "is_test": (False, False),
    "issuer_type": ("synthetic-issuer", "synthetic-issuer"),
    "low_risk_maintenance_ratio": ("0.2500", Decimal("0.2500")),
    "notional_estimated_quantity_decimals": (5, 5),
    "reserved_buying_power_percent_immediate": ("0.0500", Decimal("0.0500")),
    "reserved_buying_power_percent_queued": ("0.1000", Decimal("0.1000")),
    "rhs_tradability": ("synthetic-tradability", "synthetic-tradability"),
    "short_selling_tradability": ("synthetic-tradability", "synthetic-tradability"),
    "tax_security_type": ("synthetic-type", "synthetic-type"),
    "tradeable": (True, True),
}
TRADABILITIES = [
    {"account_type": "synthetic-account-type", "account_type_tradability": "synthetic-a"},
    {"account_type": "other-account-type", "account_type_tradability": "synthetic-b", "x": 1},
]
# The keys the live reads saw only null or empty, named in the class docstring.
INSTRUMENT_NULL_OR_EMPTY = (
    "internal_halt_details",
    "internal_halt_end_time",
    "internal_halt_reason",
    "internal_halt_sessions",
    "internal_halt_source",
    "internal_halt_start_time",
    "ipo_access_cob_deadline",
    "ipo_access_status",
    "ipo_roadshow_url",
    "ipoa_start_date",
    "otc_market_tier",
)
EMPTY_VALUES = [
    pytest.param(None, id="null"),
    pytest.param("", id="empty"),
    pytest.param(..., id="absent"),
]


def test_an_instrument_reads_each_key_seen_set_live_with_its_kind():
    record = aapl()
    record.update({name: value for name, (value, _) in INSTRUMENT_KEYS.items()})

    instrument = build(StockInstrument, record)

    for name, (_, expected) in INSTRUMENT_KEYS.items():
        value = getattr(instrument, name)
        assert (value, type(value)) == (expected, type(expected)), name


def test_the_keys_seen_set_live_are_the_instruments_last_declared_fields():
    assert_last_declared_fields(StockInstrument, ("account_type_tradabilities", *INSTRUMENT_KEYS))


def test_an_instruments_account_type_tradabilities_read_as_a_list_of_models():
    record = aapl()
    record["account_type_tradabilities"] = TRADABILITIES

    instrument = build(StockInstrument, record)

    elements = instrument.account_type_tradabilities
    assert elements is not None
    assert [type(element) for element in elements] == [StockInstrumentTradability] * 2
    assert [(e.account_type, e.account_type_tradability) for e in elements] == [
        ("synthetic-account-type", "synthetic-a"),
        ("other-account-type", "synthetic-b"),
    ]
    assert [element.raw for element in elements] == TRADABILITIES
    assert declared_fields(StockInstrumentTradability) == (
        "account_type",
        "account_type_tradability",
    )


def test_an_empty_account_type_tradabilities_list_reads_empty():
    record = aapl()
    record["account_type_tradabilities"] = []

    assert build(StockInstrument, record).account_type_tradabilities == []


def test_an_account_type_tradability_that_isnt_an_object_raises_naming_it():
    record = aapl()
    record["account_type_tradabilities"] = [TRADABILITIES[0], "synthetic"]

    with pytest.raises(UnreadableFieldError) as raised:
        build(StockInstrument, record)

    assert str(raised.value) == (
        f"StockInstrument.account_type_tradabilities[1]: expected a JSON object; {ANSWER_CLAUSE}"
    )


@pytest.mark.parametrize("empty", EMPTY_VALUES)
def test_an_instruments_key_seen_set_live_reads_none_when_absent_null_or_empty(empty: object):
    record = aapl()
    for name in [*INSTRUMENT_KEYS, "account_type_tradabilities"]:
        record.pop(name, None)
        if empty is not ...:
            record[name] = empty

    instrument = build(StockInstrument, record)

    for name in [*INSTRUMENT_KEYS, "account_type_tradabilities"]:
        assert getattr(instrument, name) is None, name


def test_an_instruments_null_or_empty_keys_stay_in_raw():
    record = aapl()

    instrument = build(StockInstrument, record)

    sent = {name: record[name] for name in INSTRUMENT_NULL_OR_EMPTY}
    assert_kept_in_raw(StockInstrument, instrument, sent)


def test_the_tradability_model_is_exported_with_the_instrument():
    assert greenrobin_stocks.StockInstrumentTradability is StockInstrumentTradability
    assert _lookups.StockInstrumentTradability is StockInstrumentTradability
