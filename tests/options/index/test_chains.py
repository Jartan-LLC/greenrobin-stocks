"""An index's chains: one record read, one read per listed chain, and the pick.

Every client case runs on ``Client`` and ``AsyncClient`` through the harness. "Two-chain
SPX" is a record listing chains A then B, whose pages carry ``SPX`` and ``SPXW``.
"""

from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    Client,
    IncompleteResponseError,
    NoTradableChainError,
    OptionChain,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from greenrobin_stocks._options import chain_for_symbol, chain_id_for_symbol
from greenrobin_stocks._options._lookups import ChainRef, pick_chain
from tests.conftest import HttpMock
from tests.options.index.payloads import (
    CHAIN_A,
    CHAIN_B,
    CHAIN_C,
    INDEXES,
    OPTION_CHAINS,
    OPTION_INSTRUMENTS,
    answer_chain,
    answer_chains,
    answer_index,
    answer_search,
    chain_record,
    chain_request,
    index_record,
    index_request,
    page,
    paths,
    search_query,
    search_request,
    sent,
)

pytestmark = pytest.mark.unit

TWO_CHAIN_SPX = [(CHAIN_A, "SPX"), (CHAIN_B, "SPXW")]
TWO_CHAIN_REQUESTS = [index_request("SPX"), chain_request(CHAIN_A), chain_request(CHAIN_B)]

# The chain lookups of both methods and the operations, each returning the picked chain's id.
CHAIN_ID_CALLS: dict[str, Callable[[Client, str], str]] = {
    "get_chains": lambda client, symbol: str(client.get_chains(symbol).id),
    "_id_for_chain": lambda client, symbol: client._id_for_chain(symbol),
    "chain_for_symbol": lambda client, symbol: str(
        client._run(chain_for_symbol(client._state, symbol)).id
    ),
    "chain_id_for_symbol": lambda client, symbol: client._run(
        chain_id_for_symbol(client._state, symbol)
    ),
}
METHODS: dict[str, Callable[[Client, str], object]] = {
    "get_chains": lambda client, symbol: client.get_chains(symbol),
    "find_tradable_options": lambda client, symbol: client.find_tradable_options(symbol),
}


# One listed chain


def test_an_index_listing_one_chain_returns_it_after_two_requests(client: Client, http: HttpMock):
    answer_chains(http, "XSP", [(CHAIN_A, "XSP")])

    found = client.get_chains("XSP")

    assert isinstance(found, OptionChain)
    assert (found.id, found.symbol) == (CHAIN_A, "XSP")
    assert found.trade_value_multiplier is not None
    assert found.min_ticks is not None
    assert found.raw == chain_record(CHAIN_A, "XSP")
    assert sent(http) == [index_request("XSP"), chain_request(CHAIN_A)]


# The index's own chain among several


@pytest.mark.parametrize("chains", [TWO_CHAIN_SPX, TWO_CHAIN_SPX[::-1]], ids=["A-B", "B-A"])
def test_the_chain_carrying_the_index_symbol_is_picked(
    client: Client, http: HttpMock, chains: list[tuple[str, str]]
):
    answer_chains(http, "SPX", chains)

    found = client.get_chains("SPX")

    assert (found.id, found.symbol) == (CHAIN_A, "SPX")
    assert sent(http) == [index_request("SPX")] + [chain_request(i) for i, _ in chains]


# None or several carry the index symbol


@pytest.mark.parametrize("symbols", [("SPXW", "SPXQ"), ("SPX", "SPX")], ids=["none-own", "two-own"])
def test_no_single_own_chain_is_ambiguous_over_the_chains(
    client: Client, http: HttpMock, symbols: tuple[str, str]
):
    answer_chains(http, "SPX", [(CHAIN_A, symbols[0]), (CHAIN_B, symbols[1])])

    with pytest.raises(AmbiguousOptionError) as raised:
        client.get_chains("SPX")

    error = raised.value
    assert error.symbol == "SPX"
    assert error.candidate_ids == (CHAIN_A, CHAIN_B)
    assert (error.expiration_date, error.strike_price, error.option_type) == (None, None, None)
    assert str(error) == (
        f"several candidates match symbol='SPX': "
        f"'{CHAIN_A}' ('{symbols[0]}'), '{CHAIN_B}' ('{symbols[1]}')"
    )
    assert sent(http) == TWO_CHAIN_REQUESTS


# The helpers and operations pick as get_chains does


@pytest.mark.parametrize("call", CHAIN_ID_CALLS)
def test_each_chain_lookup_returns_the_picked_chains_id(client: Client, http: HttpMock, call: str):
    answer_chains(http, "SPX", TWO_CHAIN_SPX[::-1])

    assert CHAIN_ID_CALLS[call](client, "SPX") == CHAIN_A
    assert sent(http) == [index_request("SPX"), chain_request(CHAIN_B), chain_request(CHAIN_A)]


def test_the_chain_id_is_the_listed_one_as_read(client: Client, http: HttpMock):
    answer_chains(http, "XSP", [(CHAIN_A.upper(), "XSP")])

    assert client._id_for_chain("XSP") == CHAIN_A.upper()


@pytest.mark.parametrize("call", CHAIN_ID_CALLS)
def test_each_chain_lookup_is_ambiguous_where_get_chains_is(
    client: Client, http: HttpMock, call: str
):
    answer_chains(http, "SPX", [(CHAIN_A, "SPXW"), (CHAIN_B, "SPXQ")])

    with pytest.raises(AmbiguousOptionError):
        CHAIN_ID_CALLS[call](client, "SPX")
    assert sent(http) == TWO_CHAIN_REQUESTS


# A listed chain a field can't read


def malformed(record: dict[str, Any]) -> dict[str, Any]:
    record["trade_value_multiplier"] = "many"
    return record


def answer_spx_with_malformed(http: HttpMock, broken: str) -> None:
    """Answer two-chain SPX, chain ``broken`` holding a multiplier no field can read."""
    answer_index(http, "SPX", [CHAIN_A, CHAIN_B])
    for chain_id, symbol in TWO_CHAIN_SPX:
        record = chain_record(chain_id, symbol)
        if chain_id == broken:
            malformed(record)
        http.get(OPTION_CHAINS, query={"ids": chain_id}, json=page(record))


@pytest.mark.parametrize("call", CHAIN_ID_CALLS)
def test_another_chain_a_field_cant_read_doesnt_stop_the_pick(
    client: Client, http: HttpMock, call: str
):
    answer_spx_with_malformed(http, CHAIN_B)

    assert CHAIN_ID_CALLS[call](client, "SPX") == CHAIN_A
    assert sent(http) == TWO_CHAIN_REQUESTS


@pytest.mark.parametrize("call", CHAIN_ID_CALLS)
def test_the_picked_chain_a_field_cant_read_raises(client: Client, http: HttpMock, call: str):
    answer_spx_with_malformed(http, CHAIN_A)

    with pytest.raises(
        UnreadableFieldError, match=r"^OptionChain\.trade_value_multiplier: expected a decimal"
    ):
        CHAIN_ID_CALLS[call](client, "SPX")
    assert sent(http) == TWO_CHAIN_REQUESTS


def test_the_search_still_raises_on_any_chain_a_field_cant_read(client: Client, http: HttpMock):
    answer_spx_with_malformed(http, CHAIN_B)

    with pytest.raises(UnreadableFieldError, match=r"^OptionChain\.trade_value_multiplier: "):
        client.find_tradable_options("SPX")
    assert sent(http) == TWO_CHAIN_REQUESTS


@pytest.mark.parametrize("method", METHODS)
def test_a_chain_symbol_that_isnt_text_raises_before_the_next_chain_read(
    client: Client, http: HttpMock, method: str
):
    answer_index(http, "SPX", [CHAIN_B, CHAIN_A])
    record = chain_record(CHAIN_B, "SPXW")
    record["symbol"] = 5
    http.get(OPTION_CHAINS, query={"ids": CHAIN_B}, json=page(record))

    with pytest.raises(UnreadableFieldError, match=r"^OptionChain\.symbol: expected a string$"):
        METHODS[method](client, "SPX")
    assert sent(http) == [index_request("SPX"), chain_request(CHAIN_B)]


# The record read fails, before any chain request


def no_chains(record: dict[str, Any]) -> dict[str, Any]:
    record["tradable_chain_ids"] = None
    return record


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize(
    ("results", "error"),
    [
        ([], UnknownSymbolError),
        ([index_record("SPX", [CHAIN_A]), index_record("SPX", [CHAIN_B])], UnexpectedResponseError),
        ([no_chains(index_record("SPX", []))], NoTradableChainError),
    ],
    ids=["unknown", "two-records", "no-chains"],
)
def test_a_record_read_failure_stops_after_one_request(
    client: Client, http: HttpMock, method: str, results: list[Any], error: type[Exception]
):
    http.get(INDEXES, query={"symbol": "SPX"}, json=page(*results))

    with pytest.raises(error):
        METHODS[method](client, "SPX")

    assert sent(http) == [index_request("SPX")]
    assert OPTION_CHAINS not in paths(http)


# A listed chain missing from its page, or without a symbol


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize(
    "answer",
    [
        page(),
        page(chain_record(CHAIN_C, "SPXW")),
        page(chain_record(CHAIN_B, "SPXW"), chain_record(CHAIN_B, "SPXW")),
    ],
    ids=["empty", "another-id", "twice"],
)
def test_a_listed_chain_missing_from_its_page_is_unexpected(
    client: Client, http: HttpMock, method: str, answer: dict[str, Any]
):
    answer_index(http, "SPX", [CHAIN_A, CHAIN_B])
    answer_chain(http, CHAIN_A, "SPX")
    http.get(OPTION_CHAINS, query={"ids": CHAIN_B}, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        METHODS[method](client, "SPX")

    assert str(raised.value).endswith("/options/chains/: no single chain of the listed id")
    assert (raised.value.status, raised.value.body) == (None, answer["results"])
    assert sent(http) == TWO_CHAIN_REQUESTS


@pytest.mark.parametrize("method", METHODS)
def test_a_chain_without_a_symbol_is_incomplete(client: Client, http: HttpMock, method: str):
    answer_index(http, "SPX", [CHAIN_A, CHAIN_B])
    record = chain_record(CHAIN_A, "SPX")
    del record["symbol"]
    http.get(OPTION_CHAINS, query={"ids": CHAIN_A}, json=page(record))

    with pytest.raises(IncompleteResponseError) as raised:
        METHODS[method](client, "SPX")

    assert (raised.value.field, raised.value.subject) == ("symbol", f"SPX chain {CHAIN_A}")
    assert sent(http) == [index_request("SPX"), chain_request(CHAIN_A)]


def test_the_first_chains_failure_stops_before_the_second_read(client: Client, http: HttpMock):
    answer_index(http, "SPX", [CHAIN_A, CHAIN_B])
    http.get(OPTION_CHAINS, query={"ids": CHAIN_A}, json=page())

    with pytest.raises(UnexpectedResponseError):
        client.get_chains("SPX")
    assert sent(http) == [index_request("SPX"), chain_request(CHAIN_A)]


# Request failures reach the caller unchanged


FAILURES = [
    ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
    ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
    ({"body": "<html>not json</html>"}, UnexpectedResponseError),
]
FAILURE_IDS = ["500", "timeout", "not-json"]


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize(("reply", "error"), FAILURES, ids=FAILURE_IDS)
def test_a_failed_record_read_raises_the_request_paths_exception(
    client: Client, http: HttpMock, method: str, reply: dict[str, Any], error: type[Exception]
):
    http.get(INDEXES, query={"symbol": "SPX"}, **reply)

    with pytest.raises(Exception) as raised:  # noqa: PT011 -- the class is checked exactly below
        METHODS[method](client, "SPX")

    assert type(raised.value) is error
    assert sent(http) == [index_request("SPX")]


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize(("reply", "error"), FAILURES, ids=FAILURE_IDS)
def test_a_failed_chain_read_raises_the_request_paths_exception(
    client: Client, http: HttpMock, method: str, reply: dict[str, Any], error: type[Exception]
):
    answer_index(http, "SPX", [CHAIN_A])
    http.get(OPTION_CHAINS, query={"ids": CHAIN_A}, **reply)

    with pytest.raises(Exception) as raised:  # noqa: PT011 -- the class is checked exactly below
        METHODS[method](client, "SPX")

    assert type(raised.value) is error
    assert sent(http) == [index_request("SPX"), chain_request(CHAIN_A)]


@pytest.mark.parametrize(("reply", "error"), FAILURES, ids=FAILURE_IDS)
def test_a_failed_index_search_raises_the_request_paths_exception(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    answer_chains(http, "SPX", TWO_CHAIN_SPX)
    answer_search(http, CHAIN_A, "SPX")
    http.get(OPTION_INSTRUMENTS, query=search_query(CHAIN_B, "SPXW"), **reply)

    with pytest.raises(Exception) as raised:  # noqa: PT011 -- the class is checked exactly below
        client.find_tradable_options("SPX")

    assert type(raised.value) is error
    assert sent(http) == [
        *TWO_CHAIN_REQUESTS,
        search_request(CHAIN_A, "SPX"),
        search_request(CHAIN_B, "SPXW"),
    ]


# Nothing remembered


def test_every_call_reads_the_record_and_chains_again(client: Client, http: HttpMock):
    answer_chains(http, "SPX", TWO_CHAIN_SPX)

    client.get_chains("SPX")
    client.get_chains("SPX")

    assert sent(http) == TWO_CHAIN_REQUESTS * 2


# The pick, on the references directly


def test_the_pick_returns_the_only_reference():
    ref = ChainRef(CHAIN_A, "SPXW")
    assert pick_chain("SPX", [ref]) is ref


def test_the_pick_returns_the_one_reference_carrying_the_symbol():
    own = ChainRef(CHAIN_B, "SPX")
    assert pick_chain("SPX", [ChainRef(CHAIN_A, "SPXW"), own, ChainRef(CHAIN_C, "SPXQ")]) is own


@pytest.mark.parametrize("symbols", [("SPXW", "SPXQ"), ("SPX", "SPX")], ids=["none-own", "two-own"])
def test_the_pick_refuses_no_single_own_reference(symbols: tuple[str, str]):
    refs = [ChainRef(CHAIN_A, symbols[0]), ChainRef(CHAIN_B, symbols[1])]

    with pytest.raises(AmbiguousOptionError) as raised:
        pick_chain("SPX", refs)

    assert raised.value.candidate_ids == (CHAIN_A, CHAIN_B)


def test_the_pick_refuses_no_reference():
    with pytest.raises(NoTradableChainError):
        pick_chain("SPX", [])
