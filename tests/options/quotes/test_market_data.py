"""``get_option_market_data_by_id`` and ``get_option_market_data`` on both clients.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent.
"""

import datetime
from decimal import Decimal
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    Client,
    LoginRequiredError,
    NoTradableChainError,
    OptionNotFoundError,
    OptionQuote,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnknownSymbol,
    UnknownSymbolError,
)
from tests.conftest import HttpMock
from tests.options.quotes.fixtures import (
    CONTRACT,
    OPTION_ID,
    OPTION_URL,
    answer_instrument,
    answer_market_data,
    answer_search,
    assert_no_option_record_read,
    batch,
    entry,
    instrument_page,
    instrument_request,
    instrument_url,
    load,
    market_data_request,
    market_data_requests,
    option,
    page,
    search_request,
    sent,
    synthetic_id,
)

pytestmark = pytest.mark.unit

FILTERS = {"expiration_dates": "2026-01-02", "strike_price": "122.5555", "type": "call"}
MSFT_OPTION_ID = synthetic_id(1)


def answer_by_id(http: HttpMock, **reply: Any) -> None:
    answer_market_data(
        http, [OPTION_ID], **(reply or {"json": load("get_option_market_data_by_id", 2)})
    )


def answer_aapl(http: HttpMock) -> None:
    answer_instrument(http)
    answer_search(http, load("get_option_market_data", 2), **FILTERS)


def answer_msft(http: HttpMock) -> None:
    answer_instrument(http, "MSFT")
    answer_search(http, page(option(1, "MSFT")), "MSFT", **FILTERS)


def test_market_data_by_id_is_one_request_naming_the_instrument_url(client: Client, http: HttpMock):
    answer_by_id(http)

    quote = client.get_option_market_data_by_id(OPTION_ID)

    assert isinstance(quote, OptionQuote)
    assert quote.raw == load("get_option_market_data_by_id", 2)["results"][0]
    assert quote.instrument_id == OPTION_ID
    assert quote.ask_price == Decimal(quote.raw["ask_price"])
    assert sent(http) == [market_data_request([OPTION_ID])]
    assert market_data_requests(http) == [[OPTION_URL]]
    assert_no_option_record_read(http)


def test_an_upper_case_id_is_sent_lower_cased(client: Client, http: HttpMock):
    answer_by_id(http)

    quote = client.get_option_market_data_by_id(OPTION_ID.upper())

    assert quote.instrument_id == OPTION_ID
    assert sent(http) == [market_data_request([OPTION_ID])]


@pytest.mark.parametrize("answer", [{"results": []}, {"results": [None]}], ids=["empty", "null"])
def test_no_entry_for_the_id_raises_not_found(client: Client, http: HttpMock, answer: Any):
    answer_by_id(http, json=answer)

    with pytest.raises(OptionNotFoundError) as raised:
        client.get_option_market_data_by_id(OPTION_ID)

    assert raised.value.option_id == OPTION_ID
    assert raised.value.symbol is None


@pytest.mark.parametrize(
    ("value", "error"),
    [
        (None, TypeError),
        (5, TypeError),
        ("", ValueError),
        ("not-an-id", ValueError),
        (f"{OPTION_ID}/x", ValueError),
        (f"{OPTION_ID}?x=1", ValueError),
    ],
    ids=["none", "int", "empty", "not-uuid", "slash", "query"],
)
def test_a_refused_id_raises_naming_it_before_any_request(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match="option_id"):
        client.get_option_market_data_by_id(value)

    assert http.calls == []


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
        ({"status": 404, "json": {"detail": "Not found."}}, RequestRefusedError),
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
        ({"body": "<html>not json</html>"}, UnexpectedResponseError),
    ],
    ids=["500", "404", "timeout", "not-json"],
)
def test_a_failed_request_raises_the_request_paths_error(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    answer_by_id(http, **reply)

    with pytest.raises(error):
        client.get_option_market_data_by_id(OPTION_ID)


def test_nothing_is_remembered(client: Client, http: HttpMock):
    answer_by_id(http)

    client.get_option_market_data_by_id(OPTION_ID)
    client.get_option_market_data_by_id(OPTION_ID)

    assert len(http.calls) == 2


@pytest.mark.parametrize(
    "expiration", ["2026-01-02", datetime.date(2026, 1, 2)], ids=["str", "date"]
)
def test_market_data_by_contract_looks_the_option_up_then_reads_its_market_data(
    client: Client, http: HttpMock, expiration: str | datetime.date
):
    answer_aapl(http)
    answer_market_data(http, [OPTION_ID], json=load("get_option_market_data", 4))

    result = client.get_option_market_data("aapl", expiration, "122.5555", "call")

    assert len(result) == 1
    assert isinstance(result[0], OptionQuote)
    assert result[0].raw == load("get_option_market_data", 4)["results"][0]
    assert sent(http) == [
        instrument_request(),
        search_request(**FILTERS),
        market_data_request([OPTION_ID]),
    ]
    assert_no_option_record_read(http)


def test_several_tickers_share_one_market_data_request_in_the_order_asked(
    client: Client, http: HttpMock
):
    answer_aapl(http)
    answer_msft(http)
    answer_market_data(http, [OPTION_ID, MSFT_OPTION_ID])

    result = client.get_option_market_data(["AAPL", "MSFT"], *CONTRACT)

    assert [q.instrument_id for q in result if isinstance(q, OptionQuote)] == [
        OPTION_ID,
        MSFT_OPTION_ID,
    ]
    assert [q.ask_price for q in result if isinstance(q, OptionQuote)] == [
        Decimal(load("get_option_market_data_by_id", 2)["results"][0]["ask_price"])
    ] * 2
    assert market_data_requests(http) == [[OPTION_URL, instrument_url(MSFT_OPTION_ID)]]
    assert len(http.calls) == 5


@pytest.mark.parametrize("method", ["get_option_market_data", "get_option_market_data_by_id"])
def test_info_is_refused(client: Client, http: HttpMock, method: str):
    args: tuple[Any, ...] = (
        ("AAPL", *CONTRACT) if method == "get_option_market_data" else (OPTION_ID,)
    )

    with pytest.raises(TypeError, match="info"):
        getattr(client, method)(*args, info="ask_price")

    assert http.calls == []


def test_an_unknown_ticker_is_marked_in_place(client: Client, http: HttpMock):
    answer_aapl(http)
    answer_instrument(http, "ZZZZ", json=page())
    answer_msft(http)
    answer_market_data(http, [OPTION_ID, MSFT_OPTION_ID])

    result = client.get_option_market_data(["AAPL", "zzzz", "MSFT"], *CONTRACT)

    assert isinstance(result[0], OptionQuote)
    assert result[1] == UnknownSymbol("ZZZZ")
    assert isinstance(result[2], OptionQuote)
    assert [len(urls) for urls in market_data_requests(http)] == [2]


def test_each_tickers_quote_is_its_own_option_around_an_unknown_ticker(
    client: Client, http: HttpMock
):
    answer_aapl(http)
    answer_instrument(http, "ZZZZ", json=page())
    answer_msft(http)
    # Entries in reverse order, so a quote paired by position shows.
    answer_market_data(
        http,
        [OPTION_ID, MSFT_OPTION_ID],
        json=batch(entry(MSFT_OPTION_ID, ask_price="2.00"), entry(OPTION_ID, ask_price="1.00")),
    )

    result = client.get_option_market_data(["AAPL", "ZZZZ", "MSFT"], *CONTRACT)

    assert [getattr(quote, "instrument_id", quote) for quote in result] == [
        OPTION_ID,
        UnknownSymbol("ZZZZ"),
        MSFT_OPTION_ID,
    ]
    assert [str(getattr(quote, "ask_price", None)) for quote in result] == ["1.00", "None", "2.00"]


def test_a_failure_after_an_unknown_ticker_carries_no_lookup_error(client: Client, http: HttpMock):
    answer_aapl(http)
    answer_instrument(http, "ZZZZ", json=page())
    answer_market_data(http, [OPTION_ID], status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        client.get_option_market_data(["AAPL", "ZZZZ"], *CONTRACT)

    assert not isinstance(raised.value.__context__, UnknownSymbolError)
    assert raised.value.__cause__ is None


def test_a_null_entry_for_a_tickers_option_raises_not_found(client: Client, http: HttpMock):
    answer_aapl(http)
    answer_msft(http)
    answer_market_data(http, [OPTION_ID, MSFT_OPTION_ID], json=batch(entry(OPTION_ID), None))

    with pytest.raises(OptionNotFoundError) as raised:
        client.get_option_market_data(["AAPL", "MSFT"], *CONTRACT)

    assert raised.value.option_id == MSFT_OPTION_ID
    assert raised.value.symbol is None


def test_no_matching_option_raises_with_no_market_data_request(client: Client, http: HttpMock):
    answer_instrument(http)
    answer_search(http, page(), **FILTERS)

    with pytest.raises(OptionNotFoundError) as raised:
        client.get_option_market_data("AAPL", *CONTRACT)

    assert raised.value.symbol == "AAPL"
    assert market_data_requests(http) == []


def test_several_matching_options_raise_with_no_market_data_request(client: Client, http: HttpMock):
    answer_instrument(http)
    found = load("get_option_market_data", 2)["results"][0]
    answer_search(http, page(found, option(2)), **FILTERS)

    with pytest.raises(AmbiguousOptionError):
        client.get_option_market_data("AAPL", *CONTRACT)

    assert market_data_requests(http) == []


def test_a_ticker_without_a_tradable_chain_raises_for_the_whole_call(
    client: Client, http: HttpMock
):
    answer_aapl(http)
    no_chain = instrument_page("MSFT")
    no_chain["results"][0]["tradable_chain_id"] = None
    answer_instrument(http, "MSFT", json=no_chain)

    with pytest.raises(NoTradableChainError):
        client.get_option_market_data(["AAPL", "MSFT"], *CONTRACT)

    assert market_data_requests(http) == []


@pytest.mark.parametrize(
    ("args", "error", "argument"),
    [
        (("AAPL", "2026-01-02", 122.5, "call"), TypeError, "strike_price"),
        (("AAPL", "2026-01-02", True, "call"), TypeError, "strike_price"),
        (("AAPL", "2026-01-02", "abc", "call"), ValueError, "strike_price"),
        (("AAPL", "2026-01-02", "122.5555", "both"), ValueError, "option_type"),
        (("AAPL", "2026-1-2", "122.5555", "call"), ValueError, "expiration_date"),
        (
            ("AAPL", datetime.datetime(2026, 1, 2, 9, 30, tzinfo=datetime.UTC), "122.5555", "call"),
            TypeError,
            r"^get_option_market_data\(\): "
            r"expiration_date must be a datetime\.date or a str .*not datetime",
        ),
        (("  ", *CONTRACT), ValueError, "input_symbols"),
    ],
    ids=["float", "bool", "abc", "both", "short-date", "datetime", "blank"],
)
def test_a_refused_input_raises_before_any_request(
    client: Client, http: HttpMock, args: tuple[Any, ...], error: type[Exception], argument: str
):
    with pytest.raises(error, match=argument):
        client.get_option_market_data(*args)

    assert http.calls == []


# Login guard


@pytest.mark.parametrize(
    ("method", "args"),
    [
        ("get_option_market_data_by_id", (OPTION_ID,)),
        ("get_option_market_data", ("AAPL", *CONTRACT)),
    ],
)
def test_a_client_not_logged_in_is_refused_before_any_request(
    logged_out_client: Client, http: HttpMock, method: str, args: tuple[Any, ...]
):
    with pytest.raises(LoginRequiredError, match=method):
        getattr(logged_out_client, method)(*args)

    assert http.calls == []
