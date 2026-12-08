"""The quote operations other areas call and the batched symbol read, on both drivers.

Each operation runs through the harness client's ``_run``, so on the ``AsyncClient`` run
the awaiting driver runs it. ``select_price`` sends nothing and runs with no client.
"""

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    IncompleteResponseError,
    RequestRefusedError,
    StockQuote,
    UnexpectedResponseError,
    UnknownSymbol,
    UnknownSymbolError,
)
from greenrobin_stocks._market_data import (
    InstrumentRef,
    instrument_refs_for_symbols,
    latest_price_for_symbol,
    quote_for_symbol,
    quotes_for_symbols,
    select_price,
)
from greenrobin_stocks._market_data._lookups import read_by_symbols
from greenrobin_stocks._models.base import UnreadableFieldError, build
from tests.conftest import HttpMock
from tests.market_data.lookups.fixtures import (
    AAPL_ID,
    AAPL_URL,
    API,
    MSFT_ID,
    MSFT_URL,
)
from tests.market_data.lookups.test_quotes import (
    INACTIVE,
    QUOTES,
    SESSION_PRICES,
    answer_quotes,
    quote,
    quotes,
    sent,
)

pytestmark = pytest.mark.unit

# A synthetic batched endpoint that answers in the quotes shape but keys its items by
# ``ticker``, as the company reads key theirs by another field.
SAMPLE_URL = f"{API}/sample/"
# A batch size above the symbol count of every case that expects one request.
ONE_REQUEST = 10


def ticker(item: Mapping[str, Any]) -> str | None:
    value = item.get("ticker")
    return value if isinstance(value, str) else None


def amount(_symbol: str, item: Mapping[str, Any]) -> Decimal:
    return Decimal(item["amount"])


def entries_of(found: list[StockQuote | UnknownSymbol]) -> list[object]:
    return [entry.raw if isinstance(entry, StockQuote) else entry for entry in found]


# read_by_symbols


def test_read_by_symbols_sends_one_request_matched_by_its_key(client: Client, http: HttpMock):
    http.get(
        SAMPLE_URL,
        query={"symbols": "AAPL,ZZZZ,MSFT"},
        json={
            "results": [{"ticker": "MSFT", "amount": "2"}, None, {"ticker": "AAPL", "amount": "1"}]
        },
    )

    found = client._run(
        read_by_symbols(
            client._state,
            SAMPLE_URL,
            ["AAPL", "ZZZZ", "MSFT"],
            batch=ONE_REQUEST,
            key=ticker,
            build=amount,
            field="ticker",
        )
    )

    assert found == [Decimal(1), UnknownSymbol("ZZZZ"), Decimal(2)]
    assert sent(http) == [("GET", SAMPLE_URL, {"symbols": "AAPL,ZZZZ,MSFT"})]


def test_read_by_symbols_names_its_field_for_an_item_that_doesnt_match(
    client: Client, http: HttpMock
):
    answer = {"results": [{"symbol": "AAPL", "amount": "1"}]}
    http.get(SAMPLE_URL, json=answer)

    with pytest.raises(
        UnexpectedResponseError,
        match=r"^Unexpected answer: GET https://api\.robinhood\.com/sample/: "
        r"a result's ticker matches no value sent$",
    ) as raised:
        client._run(
            read_by_symbols(
                client._state,
                SAMPLE_URL,
                ["AAPL"],
                batch=ONE_REQUEST,
                key=ticker,
                build=amount,
                field="ticker",
            )
        )

    assert (raised.value.status, raised.value.body) == (None, answer)


def test_read_by_symbols_carries_its_params_beside_the_symbols(client: Client, http: HttpMock):
    http.get(SAMPLE_URL, json={"results": [{"ticker": "AAPL", "amount": "1"}]})

    client._run(
        read_by_symbols(
            client._state,
            SAMPLE_URL,
            ["AAPL"],
            batch=ONE_REQUEST,
            key=ticker,
            build=amount,
            params={"interval": "day", "span": "year"},
        )
    )

    assert sent(http) == [
        ("GET", SAMPLE_URL, {"symbols": "AAPL", "interval": "day", "span": "year"})
    ]


def test_read_by_symbols_without_params_sends_only_the_symbols(client: Client, http: HttpMock):
    http.get(SAMPLE_URL, json={"results": [{"ticker": "AAPL", "amount": "1"}]})

    client._run(
        read_by_symbols(
            client._state, SAMPLE_URL, ["AAPL"], batch=ONE_REQUEST, key=ticker, build=amount
        )
    )

    assert sent(http) == [("GET", SAMPLE_URL, {"symbols": "AAPL"})]


def test_read_by_symbols_reads_the_inactive_400_as_every_symbol_unknown(
    client: Client, http: HttpMock
):
    http.get(SAMPLE_URL, status=400, json=INACTIVE)

    found = client._run(
        read_by_symbols(
            client._state, SAMPLE_URL, ["AAPL", "MSFT"], batch=ONE_REQUEST, key=ticker, build=amount
        )
    )

    assert found == [UnknownSymbol("AAPL"), UnknownSymbol("MSFT")]
    assert len(http.calls) == 1


@pytest.mark.parametrize(
    ("status", "body"),
    [(400, {"detail": "synthetic"}), (500, INACTIVE), (404, INACTIVE)],
    ids=["other-400", "500-inactive-body", "404-inactive-body"],
)
def test_read_by_symbols_lets_any_other_failure_through_unchanged(
    client: Client, http: HttpMock, status: int, body: object
):
    http.get(SAMPLE_URL, status=status, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        client._run(
            read_by_symbols(
                client._state, SAMPLE_URL, ["AAPL"], batch=ONE_REQUEST, key=ticker, build=amount
            )
        )

    assert type(raised.value) is RequestRefusedError
    assert (raised.value.status, raised.value.body) == (status, body)
    assert len(http.calls) == 1


@pytest.mark.parametrize("answer", [[], "results", 1], ids=["a-list", "a-str", "a-number"])
def test_read_by_symbols_refuses_an_answer_that_isnt_an_object(
    client: Client, http: HttpMock, answer: object
):
    http.get(SAMPLE_URL, json=answer)

    with pytest.raises(UnexpectedResponseError, match=r": no results list$") as raised:
        client._run(
            read_by_symbols(
                client._state, SAMPLE_URL, ["AAPL"], batch=ONE_REQUEST, key=ticker, build=amount
            )
        )

    assert (raised.value.status, raised.value.body) == (None, answer)


def test_read_by_symbols_sends_nothing_for_no_symbols(client: Client, http: HttpMock):
    assert (
        client._run(
            read_by_symbols(
                client._state, SAMPLE_URL, [], batch=ONE_REQUEST, key=ticker, build=amount
            )
        )
        == []
    )
    assert http.calls == []


# read_by_symbols in batches


def item(symbol: str, value: int) -> dict[str, str]:
    return {"ticker": symbol, "amount": str(value)}


def test_read_by_symbols_sends_its_batches_in_order_and_joins_them_in_the_order_asked(
    client: Client, http: HttpMock
):
    http.get(
        SAMPLE_URL,
        query={"symbols": "AAPL,ZZZZ", "span": "day"},
        json={"results": [item("ZZZZ", 2), item("AAPL", 1)]},
    )
    http.get(
        SAMPLE_URL,
        query={"symbols": "MSFT,TSLA", "span": "day"},
        json={"results": [None, item("MSFT", 3)]},
    )
    http.get(
        SAMPLE_URL, query={"symbols": "QQQQ", "span": "day"}, json={"results": [item("QQQQ", 5)]}
    )

    found = client._run(
        read_by_symbols(
            client._state,
            SAMPLE_URL,
            ["AAPL", "ZZZZ", "MSFT", "TSLA", "QQQQ"],
            batch=2,
            key=ticker,
            build=amount,
            params={"span": "day"},
        )
    )

    assert found == [Decimal(1), Decimal(2), Decimal(3), UnknownSymbol("TSLA"), Decimal(5)]
    assert sent(http) == [
        ("GET", SAMPLE_URL, {"symbols": "AAPL,ZZZZ", "span": "day"}),
        ("GET", SAMPLE_URL, {"symbols": "MSFT,TSLA", "span": "day"}),
        ("GET", SAMPLE_URL, {"symbols": "QQQQ", "span": "day"}),
    ]


def test_read_by_symbols_sends_no_batch_after_a_failed_one(client: Client, http: HttpMock):
    http.get(
        SAMPLE_URL,
        query={"symbols": "AAPL,MSFT"},
        json={"results": [item("AAPL", 1), item("MSFT", 2)]},
    )
    http.get(SAMPLE_URL, query={"symbols": "TSLA,QQQQ"}, status=500, json={})
    http.get(SAMPLE_URL, query={"symbols": "ZZZZ"}, json={"results": [item("ZZZZ", 3)]})

    with pytest.raises(RequestRefusedError) as raised:
        client._run(
            read_by_symbols(
                client._state,
                SAMPLE_URL,
                ["AAPL", "MSFT", "TSLA", "QQQQ", "ZZZZ"],
                batch=2,
                key=ticker,
                build=amount,
            )
        )

    assert raised.value.status == 500
    assert [params["symbols"] for _, _, params in sent(http)] == ["AAPL,MSFT", "TSLA,QQQQ"]


def test_read_by_symbols_refuses_an_item_naming_a_symbol_of_another_batch(
    client: Client, http: HttpMock
):
    second = {"results": [item("AAPL", 1)]}
    http.get(SAMPLE_URL, query={"symbols": "AAPL"}, json={"results": [item("AAPL", 1)]})
    http.get(SAMPLE_URL, query={"symbols": "MSFT"}, json=second)

    with pytest.raises(
        UnexpectedResponseError, match=r": a result's ticker matches no value sent$"
    ) as raised:
        client._run(
            read_by_symbols(
                client._state,
                SAMPLE_URL,
                ["AAPL", "MSFT"],
                batch=1,
                key=ticker,
                build=amount,
                field="ticker",
            )
        )

    assert raised.value.body == second


def test_read_by_symbols_reads_the_inactive_400_as_its_own_batch_unknown(
    client: Client, http: HttpMock
):
    first = {"results": [item("MSFT", 2), item("AAPL", 1)]}
    http.get(SAMPLE_URL, query={"symbols": "AAPL,MSFT"}, json=first)
    http.get(SAMPLE_URL, query={"symbols": "TSLA,QQQQ"}, status=400, json=INACTIVE)

    found = client._run(
        read_by_symbols(
            client._state,
            SAMPLE_URL,
            ["AAPL", "MSFT", "TSLA", "QQQQ"],
            batch=2,
            key=ticker,
            build=amount,
        )
    )

    assert found == [Decimal(1), Decimal(2), UnknownSymbol("TSLA"), UnknownSymbol("QQQQ")]
    assert len(http.calls) == 2


# instrument_refs_for_symbols


def test_instrument_refs_come_from_one_quotes_request(client: Client, http: HttpMock):
    msft = quote("MSFT", instrument_id=MSFT_ID.upper())
    answer_quotes(http, "AAPL,ZZZZ,MSFT", json=quotes(msft, None, quote()))

    refs = client._run(instrument_refs_for_symbols(client._state, [" aapl", "ZZZZ", "MSFT"]))

    assert refs == [
        InstrumentRef(symbol="AAPL", id=AAPL_ID, url=AAPL_URL),
        UnknownSymbol("ZZZZ"),
        InstrumentRef(symbol="MSFT", id=MSFT_ID, url=MSFT_URL),
    ]
    assert sent(http) == [("GET", QUOTES, {"symbols": "AAPL,ZZZZ,MSFT"})]


@pytest.mark.parametrize("field", ["instrument_id", "instrument"])
def test_a_quote_without_its_instrument_raises_naming_the_symbol(
    client: Client, http: HttpMock, field: str
):
    answer_quotes(http, "MSFT,AAPL", json=quotes(quote(), quote("MSFT", **{field: None})))

    with pytest.raises(IncompleteResponseError) as raised:
        client._run(instrument_refs_for_symbols(client._state, ["MSFT", "AAPL"]))

    assert (raised.value.field, raised.value.subject) == (field, "MSFT")


def test_a_quote_instrument_id_that_isnt_a_uuid_is_unreadable(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL", json=quotes(quote(instrument_id="../accounts")))

    with pytest.raises(UnreadableFieldError, match=r"^StockQuote\.instrument_id: "):
        client._run(instrument_refs_for_symbols(client._state, ["AAPL"]))


def test_instrument_refs_read_the_inactive_400_as_unknown_symbols(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL,MSFT", status=400, json=INACTIVE)

    refs = client._run(instrument_refs_for_symbols(client._state, ["AAPL", "MSFT"]))

    assert refs == [UnknownSymbol("AAPL"), UnknownSymbol("MSFT")]


def test_instrument_refs_refuse_a_bad_symbol_before_any_request(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match=r"^input_symbols\[1\] "):
        client._run(instrument_refs_for_symbols(client._state, ["AAPL", None]))
    assert http.calls == []


# quotes_for_symbols and quote_for_symbol


def test_quotes_for_symbols_gives_what_get_quotes_gives(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL,ZZZZ", json=quotes(None, quote()))

    operation = client._run(quotes_for_symbols(client._state, ["AAPL", "ZZZZ"]))
    method = client.get_quotes(["AAPL", "ZZZZ"])

    assert entries_of(operation) == entries_of(method) == [quote(), UnknownSymbol("ZZZZ")]
    assert len(http.calls) == 2


def test_quote_for_symbol_returns_one_quote_from_one_request(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL", json=quotes(quote()))

    found = client._run(quote_for_symbol(client._state, "aapl"))

    assert isinstance(found, StockQuote)
    assert found.raw == quote()
    assert sent(http) == [("GET", QUOTES, {"symbols": "AAPL"})]


@pytest.mark.parametrize(
    "reply",
    [{"json": quotes(None)}, {"status": 400, "json": INACTIVE}],
    ids=["null-item", "inactive-400"],
)
def test_quote_for_an_unknown_symbol_raises_naming_it(
    client: Client, http: HttpMock, reply: dict[str, Any]
):
    answer_quotes(http, "ZZZZ", **reply)

    with pytest.raises(UnknownSymbolError) as raised:
        client._run(quote_for_symbol(client._state, "zzzz"))

    assert raised.value.symbol == "ZZZZ"
    assert len(http.calls) == 1


def test_quote_for_a_bad_symbol_is_refused_before_any_request(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^symbol is empty after trimming$"):
        client._run(quote_for_symbol(client._state, " "))
    assert http.calls == []


# latest_price_for_symbol


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({}, "123.450000"),
        ({"include_extended_hours": False}, "121.000000"),
        ({"price_type": "ask_price"}, "122.600000"),
        ({"price_type": "bid_price"}, "122.500000"),
    ],
    ids=["defaults", "regular-hours", "ask", "bid"],
)
def test_the_latest_price_for_a_symbol(
    client: Client, http: HttpMock, options: dict[str, Any], expected: str
):
    answer_quotes(http, "AAPL", json=quotes(quote(**SESSION_PRICES)))

    price = client._run(latest_price_for_symbol(client._state, "aapl", **options))

    assert price == Decimal(expected)
    assert sent(http) == [("GET", QUOTES, {"symbols": "AAPL"})]


def test_the_latest_price_for_an_unknown_symbol_raises(client: Client, http: HttpMock):
    answer_quotes(http, "ZZZZ", json=quotes(None))

    with pytest.raises(UnknownSymbolError) as raised:
        client._run(latest_price_for_symbol(client._state, "ZZZZ"))

    assert raised.value.symbol == "ZZZZ"


def test_a_missing_latest_price_for_a_symbol_raises_naming_it(client: Client, http: HttpMock):
    answer_quotes(http, "AAPL", json=quotes(quote(bid_price=None)))

    with pytest.raises(IncompleteResponseError) as raised:
        client._run(latest_price_for_symbol(client._state, "AAPL", price_type="bid_price"))

    assert (raised.value.field, raised.value.subject) == ("bid_price", "AAPL")


def test_a_bad_price_type_for_a_symbol_is_refused_before_any_request(
    client: Client, http: HttpMock
):
    with pytest.raises(ValueError, match=r"^price_type "):
        client._run(
            latest_price_for_symbol(client._state, "AAPL", price_type="last_price")  # pyright: ignore[reportArgumentType] -- refused input
        )
    assert http.calls == []


# select_price, with no client

NONE_OF_THE_TRADES = {
    "last_non_reg_trade_price": None,
    "last_extended_hours_trade_price": None,
    "last_trade_price": None,
}


@pytest.mark.parametrize(
    ("fields", "options", "expected"),
    [
        ({}, {}, "123.450000"),
        ({"venue_last_non_reg_trade_time": "2026-01-02T16:00:00-05:00"}, {}, "123.450000"),
        (
            {"last_trade_price": None, "venue_last_non_reg_trade_time": None},
            {},
            "123.450000",
        ),
        ({"venue_last_non_reg_trade_time": "2026-01-02T15:59:58-05:00"}, {}, "122.100000"),
        ({"venue_last_non_reg_trade_time": "2026-01-02T20:59:59Z"}, {}, "122.100000"),
        ({"venue_last_non_reg_trade_time": None}, {}, "122.100000"),
        ({"venue_last_trade_time": None}, {}, "122.100000"),
        (
            {
                "venue_last_non_reg_trade_time": "2026-01-02T09:00:00Z",
                "last_extended_hours_trade_price": None,
            },
            {},
            "121.000000",
        ),
        ({"last_non_reg_trade_price": None}, {}, "122.100000"),
        (
            {"last_non_reg_trade_price": "", "last_extended_hours_trade_price": None},
            {},
            "121.000000",
        ),
        ({}, {"include_extended_hours": False}, "121.000000"),
        (NONE_OF_THE_TRADES, {"price_type": "ask_price"}, "122.600000"),
        (
            NONE_OF_THE_TRADES,
            {"price_type": "bid_price", "include_extended_hours": False},
            "122.500000",
        ),
    ],
    ids=[
        "non-regular-later",
        "non-regular-later-other-offset",
        "non-regular-no-last-trade",
        "non-regular-earlier-other-offset",
        "non-regular-same-time",
        "non-regular-no-time",
        "regular-no-time",
        "non-regular-earlier-no-extended",
        "extended",
        "last",
        "regular-hours",
        "ask",
        "bid",
    ],
)
def test_select_price_picks_by_the_rule(
    fields: dict[str, Any], options: dict[str, Any], expected: str
):
    record = build(StockQuote, quote(**{**SESSION_PRICES, **fields}))

    assert select_price(record, **options) == Decimal(expected)


@pytest.mark.parametrize(
    ("fields", "options", "field"),
    [
        (NONE_OF_THE_TRADES, {}, "last_trade_price"),
        ({"last_trade_price": None}, {"include_extended_hours": False}, "last_trade_price"),
        ({"ask_price": None}, {"price_type": "ask_price"}, "ask_price"),
        ({"bid_price": ""}, {"price_type": "bid_price"}, "bid_price"),
    ],
    ids=["no-trade", "no-last-trade", "no-ask", "no-bid"],
)
def test_select_price_raises_naming_the_missing_field(
    fields: dict[str, Any], options: dict[str, Any], field: str
):
    record = build(StockQuote, quote(**{**SESSION_PRICES, **fields}))

    with pytest.raises(IncompleteResponseError) as raised:
        select_price(record, **options)

    assert (raised.value.field, raised.value.subject) == (field, "AAPL")


@pytest.mark.parametrize("price_type", ["last_price", "", 5])
def test_select_price_refuses_a_bad_price_type(price_type: object):
    record = build(StockQuote, quote())

    with pytest.raises(ValueError, match=r"^price_type must be 'ask_price', 'bid_price' or None$"):
        select_price(record, price_type=price_type)  # pyright: ignore[reportArgumentType] -- refused input
