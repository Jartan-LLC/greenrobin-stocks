"""One index option by contract, across every listed chain (ST-002 AC-002-1 to AC-002-1d).

Every client case runs on ``Client`` and ``AsyncClient`` through the harness. "Two-chain
SPX" is a record listing chains A then B, whose pages carry ``SPX`` and ``SPXW``.
"""

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    Client,
    IncompleteResponseError,
    NoTradableChainError,
    OptionInstrument,
    OptionNotFoundError,
    RequestRefusedError,
    UnknownSymbolError,
)
from greenrobin_stocks._options import option_for_contract, option_id_for_contract
from tests.conftest import HttpMock
from tests.options.index.payloads import (
    CHAIN_A,
    CHAIN_B,
    CHAIN_C,
    CONTRACT,
    CONTRACT_FILTERS,
    INDEXES,
    OPTION_CHAINS,
    OPTION_INSTRUMENTS,
    answer_chains,
    answer_index,
    answer_search,
    chain_request,
    index_record,
    index_request,
    option_record,
    page,
    search_request,
    sent,
)

pytestmark = pytest.mark.unit

TWO_CHAIN_SPX = [(CHAIN_A, "SPX"), (CHAIN_B, "SPXW")]
FIVE_REQUESTS = [
    index_request("SPX"),
    chain_request(CHAIN_A),
    chain_request(CHAIN_B),
    search_request(CHAIN_A, "SPX", **CONTRACT_FILTERS),
    search_request(CHAIN_B, "SPXW", **CONTRACT_FILTERS),
]

# The one-option lookup by contract on the client and as the operations, each giving the id.
ID_CALLS: dict[str, Callable[[Client], str]] = {
    "get_option_instrument_data": lambda client: str(
        client.get_option_instrument_data("SPX", *CONTRACT).id
    ),
    "_id_for_option": lambda client: client._id_for_option("SPX", *CONTRACT),
    "option_for_contract": lambda client: str(
        client._run(option_for_contract(client._state, "SPX", *CONTRACT)).id
    ),
    "option_id_for_contract": lambda client: client._run(
        option_id_for_contract(client._state, "SPX", *CONTRACT)
    ),
}


def answer_two_chains(http: HttpMock, on_a: list[Any], on_b: list[Any]) -> None:
    answer_chains(http, "SPX", TWO_CHAIN_SPX)
    answer_search(http, CHAIN_A, "SPX", *on_a, **CONTRACT_FILTERS)
    answer_search(http, CHAIN_B, "SPXW", *on_b, **CONTRACT_FILTERS)


# AC-002-1


def test_the_one_match_in_any_chain_is_returned(client: Client, http: HttpMock):
    match = option_record(CHAIN_B, "SPXW", "B call")
    answer_two_chains(http, [], [match])

    found = client.get_option_instrument_data("SPX", *CONTRACT)

    assert isinstance(found, OptionInstrument)
    assert (found.id, found.url, found.chain_id, found.chain_symbol) == (
        match["id"],
        match["url"],
        CHAIN_B,
        "SPXW",
    )
    assert sent(http) == FIVE_REQUESTS
    assert [q for _, url, q in sent(http) if url == OPTION_INSTRUMENTS and not q] == []
    assert f"{OPTION_INSTRUMENTS}{match['id']}/" not in [url for _, url, _ in sent(http)]


@pytest.mark.parametrize("call", ID_CALLS)
def test_each_lookup_by_contract_gives_the_matchs_id(client: Client, http: HttpMock, call: str):
    match = option_record(CHAIN_B, "SPXW", "B call")
    answer_two_chains(http, [], [match])

    assert ID_CALLS[call](client) == match["id"]
    assert sent(http) == FIVE_REQUESTS


# AC-002-1b


@pytest.mark.parametrize(
    "where", ["one-per-chain", "two-in-one-chain"], ids=["one-per-chain", "two-in-one-chain"]
)
def test_two_matches_are_ambiguous_naming_the_contract_and_candidates(
    client: Client, http: HttpMock, where: str
):
    if where == "one-per-chain":
        first, second = (
            option_record(CHAIN_A, "SPX", "A call"),
            option_record(CHAIN_B, "SPXW", "B call"),
        )
        answer_two_chains(http, [first], [second])
    else:
        first, second = option_record(CHAIN_B, "SPXW", "B1"), option_record(CHAIN_B, "SPXW", "B2")
        answer_two_chains(http, [], [first, second])

    with pytest.raises(AmbiguousOptionError) as raised:
        client.get_option_instrument_data("SPX", *CONTRACT)

    error = raised.value
    assert (error.symbol, error.expiration_date, error.strike_price, error.option_type) == (
        "SPX",
        "2026-01-02",
        Decimal(6000),
        "call",
    )
    assert error.candidate_ids == (first["id"], second["id"])
    assert str(error) == (
        "several candidates match symbol='SPX', expiration_date='2026-01-02', "
        "strike_price='6000', option_type='call': "
        f"'{first['id']}' ('{first['chain_symbol']}'), '{second['id']}' ('{second['chain_symbol']}')"
    )
    assert sent(http) == FIVE_REQUESTS


@pytest.mark.parametrize("call", ID_CALLS)
def test_each_lookup_by_contract_is_ambiguous_across_chains(
    client: Client, http: HttpMock, call: str
):
    answer_two_chains(
        http, [option_record(CHAIN_A, "SPX", "A call")], [option_record(CHAIN_B, "SPXW", "B call")]
    )

    with pytest.raises(AmbiguousOptionError):
        ID_CALLS[call](client)


# AC-002-1c


@pytest.mark.parametrize(
    "changes",
    [
        None,
        {"expiration_date": "2026-01-09"},
        {"strike_price": "6005.0000"},
        {"type": "put"},
        {"chain_id": CHAIN_C},
    ],
    ids=["empty", "date", "strike", "type", "chain"],
)
def test_no_match_in_any_chain_is_not_found_after_every_search(
    client: Client, http: HttpMock, changes: dict[str, str] | None
):
    on_b = [] if changes is None else [option_record(CHAIN_B, "SPXW", "B near", **changes)]
    answer_two_chains(http, [], on_b)

    with pytest.raises(OptionNotFoundError) as raised:
        client.get_option_instrument_data("SPX", *CONTRACT)

    error = raised.value
    assert (error.symbol, error.expiration_date, error.strike_price, error.option_type) == (
        "SPX",
        "2026-01-02",
        Decimal(6000),
        "call",
    )
    assert sent(http) == FIVE_REQUESTS


# AC-002-1d: ST-001's failures, on the method and the helper


def answer_unknown(http: HttpMock) -> None:
    http.get(INDEXES, query={"symbol": "SPX"}, json=page())


def answer_no_chains(http: HttpMock) -> None:
    http.get(
        INDEXES,
        query={"symbol": "SPX"},
        json=page(index_record("SPX", [], tradable_chain_ids=None)),
    )


def answer_missing_chain(http: HttpMock) -> None:
    answer_index(http, "SPX", [CHAIN_A])
    http.get(OPTION_CHAINS, query={"ids": CHAIN_A}, json=page())


def answer_failed_search(http: HttpMock) -> None:
    answer_chains(http, "SPX", TWO_CHAIN_SPX)
    answer_search(http, CHAIN_A, "SPX", **CONTRACT_FILTERS)
    http.get(
        OPTION_INSTRUMENTS,
        query=search_request(CHAIN_B, "SPXW", **CONTRACT_FILTERS)[2],
        status=500,
        json={"detail": "synthetic"},
    )


FAILURES: dict[str, tuple[Callable[[HttpMock], None], type[Exception]]] = {
    "unknown": (answer_unknown, UnknownSymbolError),
    "no-chains": (answer_no_chains, NoTradableChainError),
    "missing-chain": (answer_missing_chain, IncompleteResponseError),
    "500": (answer_failed_search, RequestRefusedError),
}


@pytest.mark.parametrize("call", ["get_option_instrument_data", "_id_for_option"])
@pytest.mark.parametrize("failure", FAILURES)
def test_st_001s_failures_reach_the_caller(client: Client, http: HttpMock, call: str, failure: str):
    answer, error = FAILURES[failure]
    answer(http)

    with pytest.raises(Exception) as raised:  # noqa: PT011 -- the class is checked exactly below
        ID_CALLS[call](client)

    assert type(raised.value) is error


@pytest.mark.parametrize("call", ["get_option_instrument_data", "_id_for_option"])
@pytest.mark.parametrize(
    ("contract", "error"),
    [
        (("2026-01-02", 6000.0, "call"), TypeError),
        (("2026-01-02", True, "call"), TypeError),
        (("2026-01-02", "abc", "call"), ValueError),
        (("2026-01-02", "6000", "both"), ValueError),
        (("2026-1-2", "6000", "call"), ValueError),
    ],
    ids=["float", "bool", "abc", "both", "short-date"],
)
def test_a_refused_input_sends_nothing(
    client: Client, http: HttpMock, call: str, contract: tuple[Any, ...], error: type[Exception]
):
    method = getattr(client, call)

    with pytest.raises(error):
        method("SPX", *contract)
    assert http.calls == []
