"""The option operations other areas call (I-009-001), run on both drivers.

Each operation runs through the harness client's ``_run``, so on the ``AsyncClient`` run
the awaiting driver runs it. None carries the login guard, so each runs on a client not
logged in.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    Client,
    NoTradableChainError,
    OptionChain,
    OptionNotFoundError,
    RequestRefusedError,
    UnknownSymbolError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._options import (
    chain_for_symbol,
    chain_id_for_symbol,
    option_for_contract,
    option_for_id,
    option_id_for_contract,
    tradable_options,
)
from tests.conftest import HttpMock
from tests.options.lookups.fixtures import (
    CHAIN_ID,
    CHAIN_REQUEST,
    CHAIN_URL,
    CONTRACT,
    CONTRACT_QUERY,
    INSTRUMENT_REQUEST,
    OPTION_ID,
    OPTION_INSTRUMENTS,
    OPTION_URL,
    PAGE_2,
    SEARCH_QUERY,
    answer_instrument,
    chain,
    empty_page,
    instrument_page,
    option,
    option_page,
    other_option,
    page,
    sent,
)

pytestmark = pytest.mark.unit

SEARCH = ("GET", OPTION_INSTRUMENTS, CONTRACT_QUERY)
# Each operation taking a symbol, called on the fixtures' symbol.
SYMBOL_OPERATIONS: dict[str, Callable[[ClientState, Any], Routine[Any]]] = {
    "chain_for_symbol": chain_for_symbol,
    "chain_id_for_symbol": chain_id_for_symbol,
    "tradable_options": tradable_options,
    "option_for_contract": lambda state, symbol: option_for_contract(state, symbol, *CONTRACT),
    "option_id_for_contract": lambda state, symbol: option_id_for_contract(
        state, symbol, *CONTRACT
    ),
}
CONTRACT_OPERATIONS = {
    name: SYMBOL_OPERATIONS[name] for name in ("option_for_contract", "option_id_for_contract")
}


def run(client: Client, operation: Callable[..., Routine[Any]], *args: Any, **kwargs: Any) -> Any:
    return client._run(operation(client._state, *args, **kwargs))


# Results and request counts


def test_chain_for_symbol(logged_out_client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(CHAIN_URL, json=chain())

    found = run(logged_out_client, chain_for_symbol, "aapl")

    assert isinstance(found, OptionChain)
    assert found.id == CHAIN_ID
    assert sent(http) == [INSTRUMENT_REQUEST, CHAIN_REQUEST]


def test_chain_id_for_symbol(logged_out_client: Client, http: HttpMock):
    answer_instrument(http)

    assert run(logged_out_client, chain_id_for_symbol, "AAPL") == CHAIN_ID
    assert sent(http) == [INSTRUMENT_REQUEST]


def test_tradable_options_with_filters(logged_out_client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, json=option_page())

    found = run(
        logged_out_client,
        tradable_options,
        "AAPL",
        expiration_date="2026-01-02",
        strike_price="122.5555",
        option_type="call",
    )

    assert [o.id for o in found] == [OPTION_ID]
    assert sent(http) == [INSTRUMENT_REQUEST, SEARCH]


def test_tradable_options_without_filters(logged_out_client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, json=empty_page())

    assert run(logged_out_client, tradable_options, "AAPL") == []
    assert sent(http) == [INSTRUMENT_REQUEST, ("GET", OPTION_INSTRUMENTS, SEARCH_QUERY)]


def test_option_for_contract(logged_out_client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, query=CONTRACT_QUERY, json=option_page())

    found = run(logged_out_client, option_for_contract, "AAPL", *CONTRACT)

    assert (found.id, found.url) == (OPTION_ID, OPTION_URL)
    assert sent(http) == [INSTRUMENT_REQUEST, SEARCH]


def test_option_for_contract_over_two_pages(logged_out_client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(
        OPTION_INSTRUMENTS,
        query=CONTRACT_QUERY,
        json=page(other_option(expiration_date="2026-01-09"), link=PAGE_2),
    )
    http.get(PAGE_2, json=option_page())

    found = run(logged_out_client, option_for_contract, "AAPL", *CONTRACT)

    assert found.id == OPTION_ID
    assert len(http.calls) == 3


def test_option_id_for_contract(logged_out_client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, query=CONTRACT_QUERY, json=option_page())

    assert run(logged_out_client, option_id_for_contract, "AAPL", *CONTRACT) == OPTION_ID
    assert sent(http) == [INSTRUMENT_REQUEST, SEARCH]


def test_option_for_id(logged_out_client: Client, http: HttpMock):
    http.get(OPTION_URL, json=option())

    found = run(logged_out_client, option_for_id, OPTION_ID)

    assert (found.id, found.url) == (OPTION_ID, OPTION_URL)
    assert sent(http) == [("GET", OPTION_URL, {})]


# Failures


@pytest.mark.parametrize("name", SYMBOL_OPERATIONS)
def test_an_unknown_symbol_raises(logged_out_client: Client, http: HttpMock, name: str):
    answer_instrument(http, json=empty_page())

    with pytest.raises(UnknownSymbolError):
        run(logged_out_client, SYMBOL_OPERATIONS[name], "AAPL")
    assert sent(http) == [INSTRUMENT_REQUEST]


@pytest.mark.parametrize("name", SYMBOL_OPERATIONS)
def test_no_tradable_chain_raises_after_one_request(
    logged_out_client: Client, http: HttpMock, name: str
):
    answer = instrument_page()
    answer["results"][0]["tradable_chain_id"] = ""
    answer_instrument(http, json=answer)

    with pytest.raises(NoTradableChainError):
        run(logged_out_client, SYMBOL_OPERATIONS[name], "AAPL")
    assert sent(http) == [INSTRUMENT_REQUEST]


@pytest.mark.parametrize("name", CONTRACT_OPERATIONS)
def test_no_match_is_not_found(logged_out_client: Client, http: HttpMock, name: str):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, json=page(other_option(type="put")))

    with pytest.raises(OptionNotFoundError):
        run(logged_out_client, CONTRACT_OPERATIONS[name], "AAPL")
    assert len(http.calls) == 2


@pytest.mark.parametrize("name", CONTRACT_OPERATIONS)
def test_two_matches_are_ambiguous(logged_out_client: Client, http: HttpMock, name: str):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, json=page(option(), other_option()))

    with pytest.raises(AmbiguousOptionError):
        run(logged_out_client, CONTRACT_OPERATIONS[name], "AAPL")
    assert len(http.calls) == 2


def test_option_for_id_404_is_not_found(logged_out_client: Client, http: HttpMock):
    http.get(OPTION_URL, status=404, json={"detail": "Not found."})

    with pytest.raises(OptionNotFoundError) as raised:
        run(logged_out_client, option_for_id, OPTION_ID)
    assert raised.value.option_id == OPTION_ID


@pytest.mark.parametrize("name", SYMBOL_OPERATIONS)
def test_a_request_failure_propagates_unchanged(
    logged_out_client: Client, http: HttpMock, name: str
):
    answer_instrument(http, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        run(logged_out_client, SYMBOL_OPERATIONS[name], "AAPL")
    assert raised.value.status == 500


def test_option_for_id_failure_propagates_unchanged(logged_out_client: Client, http: HttpMock):
    http.get(OPTION_URL, status=403, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        run(logged_out_client, option_for_id, OPTION_ID)
    assert raised.value.status == 403


# Refusals before any request


@pytest.mark.parametrize("name", SYMBOL_OPERATIONS)
def test_a_bad_symbol_is_refused_before_any_request(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(TypeError, match=r"^symbol"):
        run(logged_out_client, SYMBOL_OPERATIONS[name], 5)
    assert http.calls == []


Operation = Callable[[ClientState], Routine[Any]]
# Each operation called with one refused input, and the argument the refusal names.
REFUSED: dict[str, tuple[Operation, str]] = {
    "filter-strike": (
        lambda state: tradable_options(state, "AAPL", strike_price=1.5),
        "strike_price",
    ),
    "filter-type": (
        lambda state: tradable_options(state, "AAPL", option_type="both"),
        "option_type",
    ),
    "contract-strike": (
        lambda state: option_for_contract(state, "AAPL", "2026-01-02", 1.5, "call"),
        "strike_price",
    ),
    "contract-date": (
        lambda state: option_id_for_contract(state, "AAPL", "x", "1", "call"),
        "expiration_date",
    ),
    "id": (lambda state: option_for_id(state, "not-an-id"), "option_id"),
}


@pytest.mark.parametrize("case", REFUSED)
def test_a_bad_input_is_refused_before_any_request(
    logged_out_client: Client, http: HttpMock, case: str
):
    operation, named = REFUSED[case]
    with pytest.raises((TypeError, ValueError), match=rf"^{named}"):
        run(logged_out_client, operation)
    assert http.calls == []
