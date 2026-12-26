"""The quote, pricebook and latest-price methods on both clients.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent.
"""

import datetime
import inspect
import re
from decimal import Decimal
from typing import Any, TypeAlias

import httpx2
import pytest

import greenrobin_stocks
from greenrobin_stocks import (
    AsyncClient,
    Client,
    NoPrice,
    Pricebook,
    PricebookLevel,
    PricebookPrice,
    RequestRefusedError,
    StockQuote,
    UnexpectedResponseError,
    UnknownSymbol,
    UnknownSymbolError,
)
from greenrobin_stocks._market_data import _lookups
from greenrobin_stocks._market_data._lookups.quotes import QUOTES_BATCH
from greenrobin_stocks._market_data._shared import PriceField
from tests.conftest import HttpMock
from tests.convention import assert_follows_convention
from tests.docstring_raises import entries as raises_entries
from tests.market_data.lookups.fixtures import (
    AAPL_ID,
    AAPL_URL,
    API,
    EMPTY_PAGE,
    INSTRUMENTS,
    MSFT_ID,
    QUOTES,
    answer_quotes,
    load,
    quotes_request,
    sent,
)
from tests.market_data.lookups.quotes_support import (
    INACTIVE,
    LATEST_PRICE_RULE,
    SESSION_PRICES,
    quote,
    quotes,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

METHODS = (
    "get_quotes",
    "get_stock_quote_by_id",
    "get_stock_quote_by_symbol",
    "get_pricebook_by_id",
    "get_pricebook_by_symbol",
    "get_latest_price",
)
BY_ID = ("get_stock_quote_by_id", "get_pricebook_by_id")
BY_SYMBOL = ("get_stock_quote_by_symbol", "get_pricebook_by_symbol")
UTC = datetime.UTC
EST = datetime.timezone(datetime.timedelta(hours=-5))
EXPORTS = (
    "StockInstrument",
    "StockInstrumentTradability",
    "StockQuote",
    "Pricebook",
    "PricebookLevel",
    "PricebookPrice",
    "UnknownSymbol",
    "NoPrice",
    "UnknownSymbolError",
)


def quote_url(stock_id: str) -> str:
    return f"{API}/marketdata/quotes/{stock_id}/"


def pricebook_url(stock_id: str) -> str:
    return f"{API}/marketdata/pricebook/snapshots/{stock_id}/"


def answer_instrument(http: HttpMock, symbol: str, **reply: Any) -> None:
    http.get(INSTRUMENTS, query={"symbol": symbol}, **reply)


def call(client: Client, method: str, *args: object, **kwargs: object) -> object:
    return getattr(client, method)(*args, **kwargs)


# The committed fixture read as a model


def test_one_symbol_reads_one_quote_model_with_its_kinds(client: Client, http: HttpMock):
    fixture = load("get_quotes")
    answer_quotes(http, "AAPL", json=fixture)

    [entry] = client.get_quotes(["AAPL"])

    assert isinstance(entry, StockQuote)
    assert entry.raw == fixture["results"][0]
    price = Decimal("122.555555")
    assert (entry.ask_price, entry.bid_price, entry.last_trade_price) == (price, price, price)
    assert (entry.previous_close, entry.adjusted_previous_close) == (price, price)
    assert entry.last_extended_hours_trade_price is None
    assert entry.last_non_reg_trade_price is None
    assert (entry.ask_size, entry.bid_size) == (1, 1)
    assert type(entry.ask_size) is int
    assert entry.previous_close_date == datetime.date(2026, 1, 2)
    assert entry.trading_halted is False
    assert entry.has_traded is True
    moment = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert (entry.venue_ask_time, entry.venue_bid_time, entry.venue_last_trade_time) == (
        moment,
        moment,
        moment,
    )
    assert entry.venue_last_non_reg_trade_time is None
    assert entry.updated_at == moment
    assert (entry.symbol, entry.instrument, entry.instrument_id, entry.state) == (
        "AAPL",
        AAPL_URL,
        AAPL_ID,
        "active",
    )
    assert entry.raw["last_trade_price_source"] == "xxx"
    assert sent(http) == [quotes_request("AAPL")]


def test_nine_fractional_digits_are_read_to_the_microsecond(client: Client, http: HttpMock):
    record = quote(venue_last_non_reg_trade_time="2026-01-02T03:04:05.123456789Z")
    answer_quotes(http, "AAPL", json=quotes(record))

    [entry] = client.get_quotes("AAPL")

    assert isinstance(entry, StockQuote)
    assert entry.venue_last_non_reg_trade_time == datetime.datetime(
        2026, 1, 2, 3, 4, 5, 123456, tzinfo=UTC
    )


# One request, matched by symbol, unknown symbols marked in place


def test_several_symbols_send_one_request_and_are_matched_by_symbol(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL,ZZZZ,MSFT", json=quotes(quote("MSFT"), None, quote()))

    entries = client.get_quotes(["aapl", "ZZZZ", "MSFT"])

    assert [type(entry) for entry in entries] == [StockQuote, UnknownSymbol, StockQuote]
    first, second, third = entries
    assert isinstance(first, StockQuote)
    assert first.symbol == "AAPL"
    assert second == UnknownSymbol("ZZZZ")
    assert isinstance(third, StockQuote)
    assert third.instrument_id == MSFT_ID
    assert sent(http) == [quotes_request("AAPL,ZZZZ,MSFT")]


def test_the_inactive_instruments_400_marks_every_symbol(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL,MSFT", status=400, json=INACTIVE)

    entries = client.get_quotes(["AAPL", "MSFT"])

    assert entries == [UnknownSymbol("AAPL"), UnknownSymbol("MSFT")]
    assert sent(http) == [quotes_request("AAPL,MSFT")]


@pytest.mark.parametrize(
    "body",
    [
        {"inactive_instruments": [AAPL_ID], "detail": "synthetic"},
        {"inactive_instruments": AAPL_ID},
        {"inactive_instruments": None},
        {"detail": "synthetic"},
        [AAPL_ID],
    ],
    ids=["one-more-key", "not-a-list", "null", "other-key", "not-an-object"],
)
def test_any_other_400_raises_unchanged(client: Client, http: HttpMock, body: Any):
    answer_quotes(http, "AAPL", status=400, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        client.get_quotes(["AAPL"])

    assert type(raised.value) is RequestRefusedError
    assert (raised.value.status, raised.value.body) == (400, body)
    assert len(http.calls) == 1


def test_a_bare_string_is_one_symbol(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL", json=quotes(quote()))

    [entry] = client.get_quotes(" aapl ")

    assert isinstance(entry, StockQuote)
    assert sent(http) == [quotes_request("AAPL")]


def test_repeated_symbols_are_sent_once(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL", json=quotes(quote()))

    entries = client.get_quotes(["aapl", " AAPL "])

    assert len(entries) == 1
    assert sent(http) == [quotes_request("AAPL")]


@pytest.mark.parametrize("method", ["get_quotes", "get_latest_price"])
def test_no_symbols_send_nothing(client: Client, http: HttpMock, method: str):
    assert call(client, method, []) == []
    assert http.calls == []


@pytest.mark.parametrize("method", ["get_quotes", "get_latest_price"])
@pytest.mark.parametrize(
    "refusal",
    [
        (["AAPL", 42], TypeError, r"^input_symbols\[1\] must be a str, not int$"),
        (["AAPL", " "], ValueError, r"^input_symbols\[1\] must not be empty or blank$"),
        (42, TypeError, r"^input_symbols must be a str or an iterable of str, not int$"),
    ],
    ids=["not-a-str", "blank", "not-iterable"],
)
def test_a_bad_symbol_is_refused_before_any_request(
    client: Client, http: HttpMock, method: str, refusal: tuple[object, type[Exception], str]
):
    given, error, message = refusal
    with pytest.raises(error, match=message):
        call(client, method, given)
    assert http.calls == []


# Many symbols: one request per batch of 500


def tickers(count: int) -> list[str]:
    """``count`` synthetic tickers, ``S0000`` upward."""
    return [f"S{n:04}" for n in range(count)]


def quoted(symbols: list[str]) -> dict[str, Any]:
    """A quotes answer for ``symbols``, in reverse order, so only the symbols match them."""
    return quotes(*(quote(symbol=symbol) for symbol in reversed(symbols)))


@pytest.mark.parametrize(("count", "sizes"), [(500, [500]), (501, [500, 1])], ids=["500", "501"])
def test_quotes_go_in_requests_of_at_most_500_symbols(
    client: Client, http: HttpMock, count: int, sizes: list[int]
):
    asked = tickers(count)
    answer_quotes(http, ",".join(asked[:500]), json=quoted(asked[:500]))
    if count > 500:
        answer_quotes(http, ",".join(asked[500:]), json=quoted(asked[500:]))

    entries = client.get_quotes(asked)

    assert [entry.symbol for entry in entries if isinstance(entry, StockQuote)] == asked
    assert [len(params["symbols"].split(",")) for _, _, params in sent(http)] == sizes


def test_batches_are_joined_in_the_order_asked_with_an_unknown_of_the_second_in_place(
    client: Client, http: HttpMock
):
    asked = tickers(502)
    answer_quotes(http, ",".join(asked[:500]), json=quoted(asked[:500]))
    answer_quotes(http, ",".join(asked[500:]), json=quotes(quote(symbol=asked[501]), None))

    entries = client.get_quotes(asked)

    assert [entry.symbol for entry in entries] == asked
    assert entries[500] == UnknownSymbol(asked[500])
    assert isinstance(entries[501], StockQuote)
    assert sent(http) == [
        quotes_request(",".join(asked[:500])),
        quotes_request(",".join(asked[500:])),
    ]


@pytest.mark.parametrize("method", ["get_quotes", "get_latest_price"])
def test_a_failed_second_batch_fails_the_whole_call(client: Client, http: HttpMock, method: str):
    asked = tickers(501)
    answer_quotes(http, ",".join(asked[:500]), json=quoted(asked[:500]))
    answer_quotes(http, asked[500], status=500, json={})

    with pytest.raises(RequestRefusedError) as raised:
        call(client, method, asked)

    assert raised.value.status == 500
    assert len(http.calls) == 2


@pytest.mark.parametrize(
    ("name", "phrase"),
    [
        ("get_quotes", f"with one request per {QUOTES_BATCH} symbols"),
        ("get_latest_price", f"with one quotes request per {QUOTES_BATCH} symbols"),
    ],
)
def test_the_docstring_states_the_batch_size(name: str, phrase: str):
    assert phrase in " ".join((inspect.getdoc(getattr(Client, name)) or "").split())


# Results that don't match the symbols one to one


@pytest.mark.parametrize(
    ("results", "reason"),
    [
        ([quote()], "the results don't match the values sent one to one"),
        ([quote(), quote("MSFT", symbol="GOOG")], "a result's symbol matches no value sent"),
        ([quote(), quote()], "two results have the same symbol"),
        ([quote(), quote(symbol=None)], "a result's symbol matches no value sent"),
        ([quote(), "MSFT"], "a result isn't an object"),
        ("results", "the answer has no results list"),
        (None, "the answer has no results list"),
    ],
    ids=["one-fewer", "not-sent", "repeated", "no-symbol", "not-an-object", "a-str", "null"],
)
def test_results_not_one_to_one_with_the_symbols_raise(
    client: Client, http: HttpMock, results: object, reason: str
):
    answer_quotes(http, "AAPL,MSFT", json={"results": results})

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_quotes(["AAPL", "MSFT"])

    assert str(raised.value).endswith(f"/quotes/: {reason}; {ANSWER_CLAUSE}")
    assert (raised.value.status, raised.value.body) == (None, {"results": results})


def test_a_symbol_holding_a_comma_is_refused_before_any_request(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^input_symbols holds a comma"):
        client.get_quotes("AAPL,MSFT")

    assert http.calls == []


@pytest.mark.parametrize("answer", [[], "results"], ids=["a-list", "a-str"])
def test_an_answer_that_isnt_an_object_raises(client: Client, http: HttpMock, answer: object):
    answer_quotes(http, "AAPL", json=answer)

    with pytest.raises(
        UnexpectedResponseError,
        match=rf": the answer has no results list; {re.escape(ANSWER_CLAUSE)}$",
    ) as raised:
        client.get_quotes("AAPL")

    assert (raised.value.status, raised.value.body) == (None, answer)


# One quote by id, or by symbol in two requests


def test_the_quote_by_id(client: Client, http: HttpMock):
    fixture = load("get_stock_quote_by_id")
    http.get(quote_url(AAPL_ID), json=fixture)

    entry = client.get_stock_quote_by_id(AAPL_ID)

    assert isinstance(entry, StockQuote)
    assert entry.raw == fixture
    assert (entry.symbol, entry.last_trade_price) == ("AAPL", Decimal("122.555555"))
    assert sent(http) == [("GET", quote_url(AAPL_ID), {})]


@pytest.mark.parametrize("method", BY_ID)
def test_an_upper_case_id_is_sent_lower_cased(client: Client, http: HttpMock, method: str):
    http.get(quote_url(AAPL_ID), json=quote())
    http.get(pricebook_url(AAPL_ID), json=load("get_pricebook_by_id"))

    call(client, method, AAPL_ID.upper())

    assert [str(c.request.url) for c in http.calls] == [
        quote_url(AAPL_ID) if method == "get_stock_quote_by_id" else pricebook_url(AAPL_ID)
    ]


def test_the_quote_by_symbol_reads_the_instrument_then_the_quote(client: Client, http: HttpMock):
    answer_instrument(http, "AAPL", json=load("get_stock_quote_by_symbol", 1))
    second = load("get_stock_quote_by_symbol", 2)
    http.get(quote_url(AAPL_ID), json=second)

    entry = client.get_stock_quote_by_symbol("aapl")

    assert isinstance(entry, StockQuote)
    assert entry.raw == second
    assert sent(http) == [
        ("GET", INSTRUMENTS, {"symbol": "AAPL"}),
        ("GET", quote_url(AAPL_ID), {}),
    ]


@pytest.mark.parametrize("method", BY_SYMBOL)
def test_an_unknown_symbol_raises_after_one_request(client: Client, http: HttpMock, method: str):
    answer_instrument(http, "ZZZZ", json=EMPTY_PAGE)

    with pytest.raises(UnknownSymbolError) as raised:
        call(client, method, "zzzz")

    assert raised.value.symbol == "ZZZZ"
    assert sent(http) == [("GET", INSTRUMENTS, {"symbol": "ZZZZ"})]


@pytest.mark.parametrize("method", BY_SYMBOL)
@pytest.mark.parametrize(
    ("given", "error"), [(42, TypeError), ("  ", ValueError)], ids=["int", "blank"]
)
def test_a_bad_symbol_by_symbol_is_refused_before_any_request(
    client: Client, http: HttpMock, method: str, given: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^symbol "):
        call(client, method, given)
    assert http.calls == []


# A bad id refused before sending; a failure status reaches the caller


@pytest.mark.parametrize("method", BY_ID)
@pytest.mark.parametrize(
    ("given", "error"),
    [
        ("not-an-id", ValueError),
        (AAPL_ID[:-1], ValueError),
        (AAPL_ID.replace("e", "g", 1), ValueError),
        (f"{AAPL_ID}\n", ValueError),
        ("", ValueError),
        (f"{AAPL_ID}/../../accounts", ValueError),
        (42, TypeError),
    ],
    ids=["words", "short", "not-hex", "newline", "empty", "path", "int"],
)
def test_a_bad_id_is_refused_before_any_request(
    client: Client, http: HttpMock, method: str, given: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^stock_id "):
        call(client, method, given)
    assert http.calls == []


@pytest.mark.parametrize("method", BY_ID)
@pytest.mark.parametrize("status", [404, 500])
def test_a_failure_status_by_id_raises_with_its_status(
    client: Client, http: HttpMock, method: str, status: int
):
    http.get(quote_url(AAPL_ID), status=status, json={"detail": "synthetic"})
    http.get(pricebook_url(AAPL_ID), status=status, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        call(client, method, AAPL_ID)

    assert type(raised.value) is RequestRefusedError
    assert raised.value.status == status
    assert len(http.calls) == 1


def assert_committed_pricebook(book: Pricebook) -> None:
    assert isinstance(book, Pricebook)
    assert [type(level) for level in book.asks or []] == [PricebookLevel]
    assert [type(level) for level in book.bids or []] == [PricebookLevel]
    [ask] = book.asks or []
    [bid] = book.bids or []
    assert (ask.side, bid.side) == ("ask", "bid")
    for level in (ask, bid):
        assert isinstance(level.price, PricebookPrice)
        assert level.price.amount == Decimal("122.555555")
        assert level.price.currency_code == "USD"
        assert level.quantity == 1
        assert type(level.quantity) is int
    assert book.instrument_id == AAPL_ID
    assert book.updated_at == datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=EST)
    assert book.updated_at is not None
    assert book.updated_at.utcoffset() == datetime.timedelta(hours=-5)


def test_the_pricebook_by_id(client: Client, http: HttpMock):
    fixture = load("get_pricebook_by_id")
    http.get(pricebook_url(AAPL_ID), json=fixture)

    book = client.get_pricebook_by_id(AAPL_ID)

    assert_committed_pricebook(book)
    assert book.raw == fixture
    assert sent(http) == [("GET", pricebook_url(AAPL_ID), {})]


def test_the_pricebook_by_symbol_reads_the_instrument_then_the_pricebook(
    client: Client, http: HttpMock
):
    answer_instrument(http, "AAPL", json=load("get_pricebook_by_symbol", 1))
    http.get(pricebook_url(AAPL_ID), json=load("get_pricebook_by_symbol", 2))

    book = client.get_pricebook_by_symbol(" AAPL")

    assert_committed_pricebook(book)
    assert sent(http) == [
        ("GET", INSTRUMENTS, {"symbol": "AAPL"}),
        ("GET", pricebook_url(AAPL_ID), {}),
    ]


def test_a_refused_pricebook_carries_the_status_and_body(client: Client, http: HttpMock):
    body = {"detail": "synthetic: Level II market data is not enabled"}
    http.get(pricebook_url(AAPL_ID), status=403, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        client.get_pricebook_by_id(AAPL_ID)

    assert (raised.value.status, raised.value.body) == (403, body)


# The latest price


def latest_quotes(**fields: Any) -> dict[str, Any]:
    """The committed ``get_latest_price`` answer with ``fields`` set on its AAPL quote."""
    fixture: dict[str, Any] = load("get_latest_price")
    fixture["results"][0].update(fields)
    return fixture


def test_the_latest_price_prefers_a_later_non_regular_trade(client: Client, http: HttpMock):
    fixture = latest_quotes(**SESSION_PRICES)
    fixture["results"].append(None)
    answer_quotes(http, "AAPL,ZZZZ", json=fixture)

    prices = client.get_latest_price(["AAPL", "ZZZZ"])

    assert prices == [Decimal("123.450000"), UnknownSymbol("ZZZZ")]
    assert sent(http) == [quotes_request("AAPL,ZZZZ")]


@pytest.mark.parametrize(
    ("absent", "expected"),
    [
        ({"last_non_reg_trade_price": None}, "121.000000"),
        ({"last_non_reg_trade_price": ""}, "121.000000"),
        (
            {"last_non_reg_trade_price": None, "last_extended_hours_trade_price": None},
            "121.000000",
        ),
        ({"last_non_reg_trade_price": "", "last_extended_hours_trade_price": ""}, "121.000000"),
    ],
    ids=["null-non-regular", "empty-non-regular", "null-both", "empty-both"],
)
def test_the_latest_price_falls_back_through_each_absent_trade_price(
    client: Client, http: HttpMock, absent: dict[str, Any], expected: str
):
    answer_quotes(http, "AAPL", json=latest_quotes(**{**SESSION_PRICES, **absent}))

    assert client.get_latest_price("AAPL") == [Decimal(expected)]


@pytest.mark.parametrize(("trades", "expected"), LATEST_PRICE_RULE)
def test_the_latest_price_follows_the_rule(
    client: Client, http: HttpMock, trades: dict[str, Any], expected: str
):
    answer_quotes(http, "AAPL", json=latest_quotes(**trades))

    assert client.get_latest_price("AAPL") == [Decimal(expected)]
    assert sent(http) == [quotes_request("AAPL")]


def test_the_latest_price_skips_a_non_regular_trade_older_than_the_regular_one(
    client: Client, http: HttpMock
):
    older = {
        "venue_last_non_reg_trade_time": "2026-01-02T09:00:00Z",
        "last_extended_hours_trade_price": None,
    }
    answer_quotes(http, "AAPL", json=latest_quotes(**{**SESSION_PRICES, **older}))

    assert client.get_latest_price("AAPL") == [Decimal("121.000000")]


def test_without_extended_hours_the_latest_price_is_the_last_trade(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL", json=latest_quotes(**SESSION_PRICES))

    assert client.get_latest_price("AAPL", include_extended_hours=False) == [Decimal("121.000000")]


@pytest.mark.parametrize("include_extended_hours", [True, False])
@pytest.mark.parametrize(
    ("price_type", "expected"), [("ask_price", "122.600000"), ("bid_price", "122.500000")]
)
def test_an_asked_price_type_gives_that_price(
    client: Client,
    http: HttpMock,
    price_type: str,
    expected: str,
    include_extended_hours: bool,
):
    answer_quotes(http, "AAPL", json=latest_quotes(**SESSION_PRICES))

    prices = call(
        client,
        "get_latest_price",
        ["AAPL"],
        price_type=price_type,
        include_extended_hours=include_extended_hours,
    )

    assert prices == [Decimal(expected)]


@pytest.mark.parametrize(
    ("price_type", "shown"),
    [("last_price", "'last_price'"), ("", "''"), ("ASK_PRICE", "'ASK_PRICE'")],
)
def test_a_bad_price_type_is_refused_before_any_request(
    client: Client, http: HttpMock, price_type: object, shown: str
):
    with pytest.raises(
        ValueError, match=rf"^price_type must be 'ask_price', 'bid_price' or None, not {shown}$"
    ):
        call(client, "get_latest_price", ["AAPL"], price_type=price_type)
    assert http.calls == []


def test_the_price_type_is_checked_before_the_symbols(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^price_type "):
        call(client, "get_latest_price", 42, price_type="last_price")
    assert http.calls == []


@pytest.mark.parametrize("price_type", [None, "ask_price"], ids=["default", "ask"])
@pytest.mark.parametrize(
    ("value", "type_name"),
    [
        pytest.param("false", "str", id="str"),
        pytest.param(0, "int", id="zero"),
        pytest.param(1, "int", id="one"),
        pytest.param(None, "NoneType", id="none"),
    ],
)
def test_an_include_extended_hours_that_isnt_a_bool_is_refused_before_any_request(
    client: Client, http: HttpMock, price_type: str | None, value: object, type_name: str
):
    with pytest.raises(
        TypeError, match=rf"^include_extended_hours must be a bool, not {type_name}$"
    ):
        call(
            client,
            "get_latest_price",
            ["AAPL"],
            price_type=price_type,
            include_extended_hours=value,
        )
    assert http.calls == []


def test_the_flag_is_checked_after_the_price_type(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^price_type "):
        call(
            client,
            "get_latest_price",
            ["AAPL"],
            price_type="last_price",
            include_extended_hours="false",
        )
    assert http.calls == []


def test_the_flag_is_checked_before_the_symbols(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match=r"^include_extended_hours "):
        call(client, "get_latest_price", 42, include_extended_hours="false")
    assert http.calls == []


@pytest.mark.parametrize("cls", [Client, AsyncClient])
def test_the_latest_price_type_error_entry_names_an_include_extended_hours_that_isnt_a_bool(
    cls: type[Client] | type[AsyncClient],
):
    refusal = "``include_extended_hours`` isn't a ``bool`` (``0`` and ``1`` included)"

    assert refusal in raises_entries(cls.get_latest_price)["TypeError"]


NO_TRADE_PRICE: dict[str, Any] = {
    "last_non_reg_trade_price": None,
    "last_extended_hours_trade_price": None,
    "last_trade_price": None,
}
# A missing price, the options that read it, the field named, and MSFT's price by them.
MissingPrice: TypeAlias = tuple[dict[str, Any], dict[str, Any], PriceField, str]
MISSING_PRICES: list[MissingPrice] = [
    (NO_TRADE_PRICE, {}, "last_trade_price", "123.450000"),
    ({"last_trade_price": ""}, {"include_extended_hours": False}, "last_trade_price", "121.000000"),
    ({"ask_price": None}, {"price_type": "ask_price"}, "ask_price", "122.600000"),
    ({"bid_price": ""}, {"price_type": "bid_price"}, "bid_price", "122.500000"),
]
MISSING_PRICE_IDS = ["no-trade-price", "no-last-trade", "no-ask", "no-bid"]


@pytest.mark.parametrize("case", MISSING_PRICES, ids=MISSING_PRICE_IDS)
def test_a_missing_price_is_marked_in_its_place_and_the_others_kept(
    client: Client, http: HttpMock, case: MissingPrice
):
    absent, options, field, other_price = case
    fixture = latest_quotes(**{**SESSION_PRICES, **absent})
    fixture["results"].extend([quote("MSFT", **SESSION_PRICES), None])
    answer_quotes(http, "AAPL,MSFT,ZZZZ", json=fixture)

    prices = call(client, "get_latest_price", ["AAPL", "MSFT", "ZZZZ"], **options)

    assert prices == [NoPrice("AAPL", field), Decimal(other_price), UnknownSymbol("ZZZZ")]
    assert sent(http) == [quotes_request("AAPL,MSFT,ZZZZ")]


@pytest.mark.parametrize("case", MISSING_PRICES, ids=MISSING_PRICE_IDS)
def test_every_symbol_missing_its_price_gives_every_marker(
    client: Client, http: HttpMock, case: MissingPrice
):
    absent, options, field, _ = case
    fixture = latest_quotes(**{**SESSION_PRICES, **absent})
    fixture["results"].append(quote("MSFT", **{**SESSION_PRICES, **absent}))
    answer_quotes(http, "AAPL,MSFT", json=fixture)

    prices = call(client, "get_latest_price", ["AAPL", "MSFT"], **options)

    assert prices == [NoPrice("AAPL", field), NoPrice("MSFT", field)]


@pytest.mark.parametrize("price_type", [None, "ask_price"], ids=["default", "ask"])
def test_the_latest_price_reads_the_inactive_400_as_unknown_symbols(
    client: Client, http: HttpMock, price_type: str | None
):
    answer_quotes(http, "AAPL,MSFT", status=400, json=INACTIVE)

    prices = call(client, "get_latest_price", ["AAPL", "MSFT"], price_type=price_type)

    assert prices == [UnknownSymbol("AAPL"), UnknownSymbol("MSFT")]


def test_the_latest_price_raises_on_another_400(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL", status=400, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_latest_price(["AAPL"])

    assert raised.value.status == 400


# Nothing remembered


def register_twice(http: HttpMock, url: str, success: dict[str, Any], **query: str) -> None:
    """A success, then a 500, then a success again, all for one URL."""
    failure: dict[str, Any] = {"status": 500, "json": {}}
    for reply in ({"json": success}, failure, {"json": success}):
        http.get(url, query=query or None, **reply)


@pytest.mark.parametrize(
    ("method", "argument", "requests_per_call"),
    [
        ("get_quotes", ["AAPL"], 1),
        ("get_latest_price", ["AAPL"], 1),
        ("get_stock_quote_by_id", AAPL_ID, 1),
        ("get_pricebook_by_id", AAPL_ID, 1),
        ("get_stock_quote_by_symbol", "AAPL", 2),
        ("get_pricebook_by_symbol", "AAPL", 2),
    ],
)
def test_each_call_sends_its_own_request_with_a_failure_between(
    client: Client, http: HttpMock, method: str, argument: object, requests_per_call: int
):
    register_twice(http, QUOTES, quotes(quote()), symbols="AAPL")
    register_twice(http, quote_url(AAPL_ID), quote())
    register_twice(http, pricebook_url(AAPL_ID), load("get_pricebook_by_id"))
    answer_instrument(http, "AAPL", json=load("get_stock_quote_by_symbol", 1))

    first = call(client, method, argument)
    with pytest.raises(RequestRefusedError):
        call(client, method, argument)
    again = call(client, method, argument)

    assert len(http.calls) == 3 * requests_per_call
    if method == "get_latest_price":
        assert first == again == [Decimal("122.555555")]
    else:
        assert first is not again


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


def test_the_latest_price_takes_its_options_by_keyword():
    for client_class in (greenrobin_stocks.Client, greenrobin_stocks.AsyncClient):
        parameters = inspect.signature(client_class.get_latest_price).parameters
        assert list(parameters) == ["self", "input_symbols", "price_type", "include_extended_hours"]
        assert parameters["input_symbols"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
        assert parameters["price_type"].kind is inspect.Parameter.KEYWORD_ONLY
        assert parameters["price_type"].default is None
        assert parameters["include_extended_hours"].kind is inspect.Parameter.KEYWORD_ONLY
        assert parameters["include_extended_hours"].default is True


def test_a_price_option_passed_by_position_is_refused(client: Client, http: HttpMock):
    with pytest.raises(TypeError):
        client.get_latest_price(["AAPL"], "ask_price")  # pyright: ignore[reportCallIssue] -- refused call
    assert http.calls == []


@pytest.mark.parametrize(
    ("name", "annotation"),
    [
        ("get_quotes", list[StockQuote | UnknownSymbol]),
        ("get_latest_price", list[Decimal | UnknownSymbol | NoPrice]),
        ("get_stock_quote_by_id", StockQuote),
        ("get_stock_quote_by_symbol", StockQuote),
        ("get_pricebook_by_id", Pricebook),
        ("get_pricebook_by_symbol", Pricebook),
    ],
)
def test_each_method_is_annotated_with_its_result(name: str, annotation: object):
    for client_class in (greenrobin_stocks.Client, greenrobin_stocks.AsyncClient):
        assert inspect.signature(getattr(client_class, name)).return_annotation == annotation


def test_the_quote_classes_are_exported_and_documented():
    for cls in (StockQuote, Pricebook, PricebookLevel, PricebookPrice):
        assert cls.__name__ in greenrobin_stocks.__all__
        assert getattr(greenrobin_stocks, cls.__name__) is cls
        assert inspect.getdoc(cls)


def test_the_lookups_exports_are_in_the_listed_order():
    assert _lookups.__all__ == list(EXPORTS)


def test_a_transport_failure_on_quotes_raises(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL", body=httpx2.ReadTimeout("synthetic"))

    with pytest.raises(greenrobin_stocks.RequestTimeoutError):
        client.get_quotes("AAPL")
