"""Market data of index options, by contract and by id.

Every client case runs on ``Client`` and ``AsyncClient`` through the harness. "Two-chain
SPX" is a record listing chains A then B, whose pages carry ``SPX`` and ``SPXW``.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    Client,
    NoTradableChain,
    NoTradableChainError,
    OptionNotFoundError,
    OptionQuote,
    QuotedOption,
    UnexpectedResponseError,
    UnknownSymbol,
)
from tests.conftest import HttpMock
from tests.options.index.payloads import (
    AAPL_CHAIN_ID,
    CHAIN_A,
    CHAIN_B,
    CHAIN_C,
    CONTRACT,
    CONTRACT_FILTERS,
    INDEXES,
    MARKET_DATA,
    OPTION_CHAINS,
    OPTION_INSTRUMENTS,
    answer_aapl,
    answer_chains,
    answer_index,
    answer_search,
    index_record,
    index_request,
    market_entry,
    option_record,
    page,
    paths,
    sent,
)

pytestmark = pytest.mark.unit

TWO_CHAIN_SPX = [(CHAIN_A, "SPX"), (CHAIN_B, "SPXW")]


def answer_spx(http: HttpMock, on_a: list[Any], on_b: list[Any]) -> None:
    answer_chains(http, "SPX", TWO_CHAIN_SPX)
    answer_search(http, CHAIN_A, "SPX", *on_a, **CONTRACT_FILTERS)
    answer_search(http, CHAIN_B, "SPXW", *on_b, **CONTRACT_FILTERS)


def answer_market_data(http: HttpMock, *option_ids: str) -> None:
    http.get(MARKET_DATA, json={"results": [market_entry(i) for i in option_ids]})


def market_data_requests(http: HttpMock) -> list[list[str]]:
    """The instrument URLs of each market-data request, in order."""
    return [q["instruments"].split(",") for _, url, q in sent(http) if url == MARKET_DATA]


def url_of(option: dict[str, Any]) -> str:
    return f"{OPTION_INSTRUMENTS}{option['id']}/"


def test_an_index_contracts_market_data_after_its_lookup(client: Client, http: HttpMock):
    match = option_record(CHAIN_B, "SPXW", "B call")
    answer_spx(http, [], [match])
    answer_market_data(http, match["id"])

    [quote] = client.get_option_market_data("SPX", *CONTRACT)

    assert isinstance(quote, OptionQuote)
    assert quote.instrument_id == match["id"]
    assert len(sent(http)) == 6
    assert paths(http)[:5] == [
        INDEXES,
        OPTION_CHAINS,
        OPTION_CHAINS,
        OPTION_INSTRUMENTS,
        OPTION_INSTRUMENTS,
    ]
    assert market_data_requests(http) == [[url_of(match)]]


def test_index_and_stock_tickers_share_one_market_data_request(client: Client, http: HttpMock):
    spx = option_record(CHAIN_A, "SPX", "SPX call")
    aapl = option_record(AAPL_CHAIN_ID, "AAPL", "AAPL call")
    xsp = option_record(CHAIN_C, "XSP", "XSP call")
    answer_spx(http, [spx], [])
    answer_aapl(http, aapl, **CONTRACT_FILTERS)
    answer_chains(http, "XSP", [(CHAIN_C, "XSP")])
    answer_search(http, CHAIN_C, "XSP", xsp, **CONTRACT_FILTERS)
    answer_market_data(http, xsp["id"], spx["id"], aapl["id"])

    found = client.get_option_market_data(["SPX", "AAPL", "XSP"], *CONTRACT)

    assert [getattr(quote, "instrument_id", None) for quote in found] == [
        spx["id"],
        aapl["id"],
        xsp["id"],
    ]
    assert market_data_requests(http) == [[url_of(spx), url_of(aapl), url_of(xsp)]]


def test_a_finder_reads_every_listed_chains_options_with_their_market_data(
    client: Client, http: HttpMock
):
    on_a = option_record(CHAIN_A, "SPX", "A call")
    on_b = option_record(CHAIN_B, "SPXW", "B call")
    answer_spx(http, [on_a], [on_b])
    answer_market_data(http, on_a["id"], on_b["id"])

    found = client.find_options_by_expiration_and_strike(
        "SPX", CONTRACT[0], CONTRACT[1], option_type=CONTRACT[2]
    )

    quoted = [q for q in found if isinstance(q, QuotedOption)]
    assert len(quoted) == len(found)
    assert [(q.option.chain_symbol, getattr(q.quote, "instrument_id", None)) for q in quoted] == [
        ("SPX", on_a["id"]),
        ("SPXW", on_b["id"]),
    ]
    assert market_data_requests(http) == [[url_of(on_a), url_of(on_b)]]


def test_an_unknown_index_ticker_is_marked_in_place(client: Client, http: HttpMock):
    aapl = option_record(AAPL_CHAIN_ID, "AAPL", "AAPL call")
    http.get(INDEXES, query={"symbol": "NDX"}, json=page())
    answer_aapl(http, aapl, **CONTRACT_FILTERS)
    answer_market_data(http, aapl["id"])

    found = client.get_option_market_data(["NDX", "AAPL"], *CONTRACT)

    assert found[0] == UnknownSymbol("NDX")
    assert isinstance(found[1], OptionQuote)
    assert market_data_requests(http) == [[url_of(aapl)]]


def answer_no_chains(http: HttpMock) -> None:
    http.get(
        INDEXES,
        query={"symbol": "SPX"},
        json=page(index_record("SPX", [], tradable_chain_ids=[])),
    )


def answer_missing_chain(http: HttpMock) -> None:
    answer_index(http, "SPX", [CHAIN_A])
    http.get(OPTION_CHAINS, query={"ids": CHAIN_A}, json=page())


def answer_no_match(http: HttpMock) -> None:
    answer_spx(http, [], [])


def answer_two_matches(http: HttpMock) -> None:
    answer_spx(
        http, [option_record(CHAIN_A, "SPX", "A call")], [option_record(CHAIN_B, "SPXW", "B call")]
    )


def test_a_chainless_index_is_marked_between_the_others_in_a_finder(client: Client, http: HttpMock):
    aapl = option_record(AAPL_CHAIN_ID, "AAPL", "AAPL call")
    xsp = option_record(CHAIN_C, "XSP", "XSP call")
    answer_aapl(http, aapl, **CONTRACT_FILTERS)
    answer_no_chains(http)
    answer_chains(http, "XSP", [(CHAIN_C, "XSP")])
    answer_search(http, CHAIN_C, "XSP", xsp, **CONTRACT_FILTERS)
    answer_market_data(http, xsp["id"], aapl["id"])

    found = client.find_options_by_expiration_and_strike(
        ["AAPL", "SPX", "XSP"], CONTRACT[0], CONTRACT[1], option_type=CONTRACT[2]
    )

    first, marker, last = found
    assert marker == NoTradableChain("SPX")
    assert isinstance(first, QuotedOption)
    assert isinstance(last, QuotedOption)
    assert [(q.option.id, getattr(q.quote, "instrument_id", None)) for q in (first, last)] == [
        (aapl["id"], aapl["id"]),
        (xsp["id"], xsp["id"]),
    ]
    assert market_data_requests(http) == [[url_of(aapl), url_of(xsp)]]
    # The chainless index costs its record read only: the next request is XSP's.
    assert sent(http)[2:4] == [index_request("SPX"), index_request("XSP")]


WHOLE_CALL_FAILURES: dict[str, tuple[Callable[[HttpMock], None], type[Exception]]] = {
    "no-chains": (answer_no_chains, NoTradableChainError),
    "missing-chain": (answer_missing_chain, UnexpectedResponseError),
    "no-match": (answer_no_match, OptionNotFoundError),
    "two-matches": (answer_two_matches, AmbiguousOptionError),
}


@pytest.mark.parametrize("failure", WHOLE_CALL_FAILURES)
def test_an_index_lookup_failure_raises_for_the_whole_call(
    client: Client, http: HttpMock, failure: str
):
    answer, error = WHOLE_CALL_FAILURES[failure]
    aapl = option_record(AAPL_CHAIN_ID, "AAPL", "AAPL call")
    answer_aapl(http, aapl, **CONTRACT_FILTERS)
    answer(http)

    with pytest.raises(error):
        client.get_option_market_data(["AAPL", "SPX"], *CONTRACT)
    assert MARKET_DATA not in paths(http)


# The by-id reads need no index record


def test_an_index_options_market_data_by_id_is_one_request(client: Client, http: HttpMock):
    option_id = option_record(CHAIN_B, "SPXW", "B call")["id"]
    answer_market_data(http, option_id)

    quote = client.get_option_market_data_by_id(option_id)

    assert quote.instrument_id == option_id
    assert market_data_requests(http) == [[f"{OPTION_INSTRUMENTS}{option_id}/"]]
    assert len(http.calls) == 1


def test_an_index_option_by_id_is_one_request(client: Client, http: HttpMock):
    option = option_record(CHAIN_B, "SPXW", "B call")
    http.get(url_of(option), json=option)

    found = client.get_option_instrument_data_by_id(option["id"])

    assert (found.id, found.chain_symbol) == (option["id"], "SPXW")
    assert paths(http) == [url_of(option)]
