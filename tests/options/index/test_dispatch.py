"""Which symbols take the index path: exactly SPX, NDX, VIX, RUT and XSP (ST-001 AC-001-1, 1b).

Every client case runs on ``Client`` and ``AsyncClient`` through the harness.
"""

from collections.abc import Callable

import pytest

from greenrobin_stocks import Client, OptionQuote, UnknownSymbol, UnknownSymbolError
from greenrobin_stocks._options import is_index_symbol
from tests.conftest import HttpMock
from tests.options.index.payloads import (
    AAPL_CHAIN_ID,
    CHAIN_A,
    CONTRACT,
    CONTRACT_FILTERS,
    INDEX_SYMBOLS,
    INDEXES,
    INSTRUMENTS,
    MARKET_DATA,
    OPTION_CHAINS,
    aapl_instrument_page,
    answer_aapl,
    answer_chains,
    answer_search,
    index_request,
    load,
    market_entry,
    option_record,
    page,
    paths,
    search_request,
    sent,
)

pytestmark = pytest.mark.unit

AAPL_INSTRUMENT = ("GET", INSTRUMENTS, {"symbol": "AAPL"})


@pytest.mark.parametrize("symbol", INDEX_SYMBOLS)
def test_the_five_index_symbols_are_index_symbols(symbol: str):
    assert is_index_symbol(symbol) is True


@pytest.mark.parametrize("symbol", ["SPXW", "spx", " SPX", "AAPL", ""])
def test_no_other_string_is_an_index_symbol(symbol: str):
    assert is_index_symbol(symbol) is False


def asked_forms() -> list[tuple[str, str]]:
    return [(s, s) for s in INDEX_SYMBOLS] + [(f" {s.lower()} ", s) for s in INDEX_SYMBOLS]


def assert_no_stock_or_placeholder_request(http: HttpMock) -> None:
    assert INSTRUMENTS not in paths(http)
    assert [url for url in paths(http) if "None" in url] == []
    assert f"{OPTION_CHAINS}None/" not in paths(http)


# AC-001-1


@pytest.mark.parametrize(("given", "upper"), asked_forms())
def test_get_chains_on_an_index_reads_its_record_first(
    client: Client, http: HttpMock, given: str, upper: str
):
    answer_chains(http, upper, [(CHAIN_A, upper)])

    found = client.get_chains(given)

    assert found.symbol == upper
    assert sent(http)[0] == index_request(upper)
    assert_no_stock_or_placeholder_request(http)


@pytest.mark.parametrize(("given", "upper"), asked_forms())
def test_find_tradable_options_on_an_index_reads_its_record_first(
    client: Client, http: HttpMock, given: str, upper: str
):
    answer_chains(http, upper, [(CHAIN_A, upper)])
    answer_search(http, CHAIN_A, upper)

    assert client.find_tradable_options(given) == []
    assert sent(http)[0] == index_request(upper)
    assert_no_stock_or_placeholder_request(http)


# AC-001-1b: AAPL keeps Scope 1's and Scope 2's sequences, with no indexes/ request


def test_get_chains_on_aapl_sends_no_index_request(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=aapl_instrument_page())
    http.get(f"{OPTION_CHAINS}{AAPL_CHAIN_ID}/", json=load("get_chains", 2))

    assert client.get_chains("AAPL").symbol == "AAPL"
    assert sent(http) == [AAPL_INSTRUMENT, ("GET", f"{OPTION_CHAINS}{AAPL_CHAIN_ID}/", {})]


def test_find_tradable_options_on_aapl_sends_no_index_request(client: Client, http: HttpMock):
    answer_aapl(http, load("find_tradable_options", 3)["results"][0])

    assert len(client.find_tradable_options("AAPL")) == 1
    assert sent(http) == [AAPL_INSTRUMENT, search_request(AAPL_CHAIN_ID, "AAPL")]


def test_one_option_on_aapl_sends_no_index_request(client: Client, http: HttpMock):
    option = option_record(AAPL_CHAIN_ID, "AAPL", "aapl call")
    answer_aapl(http, option, **CONTRACT_FILTERS)

    assert client.get_option_instrument_data("AAPL", *CONTRACT).id == option["id"]
    assert sent(http) == [
        AAPL_INSTRUMENT,
        search_request(AAPL_CHAIN_ID, "AAPL", **CONTRACT_FILTERS),
    ]


def test_market_data_on_aapl_sends_no_index_request(client: Client, http: HttpMock):
    option = option_record(AAPL_CHAIN_ID, "AAPL", "aapl call")
    answer_aapl(http, option, **CONTRACT_FILTERS)
    http.get(MARKET_DATA, json={"results": [market_entry(option["id"])]})

    [quote] = client.get_option_market_data("AAPL", *CONTRACT)

    assert isinstance(quote, OptionQuote)
    assert quote.instrument_id == option["id"]
    assert paths(http) == [INSTRUMENTS, search_request(AAPL_CHAIN_ID, "AAPL")[1], MARKET_DATA]


# AC-001-1b: SPXW is not an index symbol, so it is looked up as a stock


SPXW_CALLS: dict[str, Callable[[Client], object]] = {
    "get_chains": lambda client: client.get_chains("SPXW"),
    "find_tradable_options": lambda client: client.find_tradable_options("SPXW"),
    "get_option_instrument_data": lambda client: client.get_option_instrument_data(
        "SPXW", *CONTRACT
    ),
}


@pytest.mark.parametrize("call", SPXW_CALLS)
def test_spxw_is_looked_up_as_a_stock(client: Client, http: HttpMock, call: str):
    http.get(INSTRUMENTS, query={"symbol": "SPXW"}, json=page())

    with pytest.raises(UnknownSymbolError) as raised:
        SPXW_CALLS[call](client)

    assert raised.value.symbol == "SPXW"
    assert sent(http) == [("GET", INSTRUMENTS, {"symbol": "SPXW"})]


def test_market_data_marks_spxw_unknown_as_a_stock(client: Client, http: HttpMock):
    http.get(INSTRUMENTS, query={"symbol": "SPXW"}, json=page())

    assert client.get_option_market_data("SPXW", *CONTRACT) == [UnknownSymbol("SPXW")]
    assert sent(http) == [("GET", INSTRUMENTS, {"symbol": "SPXW"})]
    assert INDEXES not in paths(http)
