"""The option operations other areas call, and the read by id behind them, run on both drivers.

Each operation runs through the harness's ``run_routine``, so on the ``AsyncClient`` run
the awaiting driver runs it. None carries the login guard, so each runs on a client not
logged in.
"""

import re
from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import (
    AmbiguousOptionError,
    Client,
    IncompleteResponseError,
    NoTradableChainError,
    OptionChain,
    OptionInstrument,
    OptionNotFoundError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownSymbolError,
)
from greenrobin_stocks._core import ClientState, Routine
from greenrobin_stocks._options import (
    FoundOption,
    chain_for_symbol,
    check_contract,
    find_contract,
    option_for_contract,
    option_for_order_by_id,
    tradable_options,
)
from greenrobin_stocks._options._lookups import option_for_id
from tests.conftest import HttpMock
from tests.harness import run_routine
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
    OTHER_OPTION_ID,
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
    "tradable_options": tradable_options,
    "option_for_contract": lambda state, symbol: option_for_contract(
        state, symbol, *CONTRACT, method="get_option_instrument_data"
    ),
}


Operation = Callable[[ClientState], Routine[Any]]


def run(client: Client, operation: Callable[..., Routine[Any]], *args: Any, **kwargs: Any) -> Any:
    return run_routine(client, operation(client._state, *args, **kwargs))


# Results and request counts


def test_chain_for_symbol(logged_out_client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(CHAIN_URL, json=chain())

    found = run(logged_out_client, chain_for_symbol, "aapl")

    assert isinstance(found, OptionChain)
    assert found.id == CHAIN_ID
    assert sent(http) == [INSTRUMENT_REQUEST, CHAIN_REQUEST]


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

    found = run(
        logged_out_client,
        option_for_contract,
        "AAPL",
        *CONTRACT,
        method="get_option_instrument_data",
    )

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

    found = run(
        logged_out_client,
        option_for_contract,
        "AAPL",
        *CONTRACT,
        method="get_option_instrument_data",
    )

    assert found.id == OPTION_ID
    assert len(http.calls) == 3


def test_option_for_id(logged_out_client: Client, http: HttpMock):
    http.get(OPTION_URL, json=option())

    found = run(logged_out_client, option_for_id, OPTION_ID)

    assert (found.id, found.url) == (OPTION_ID, OPTION_URL)
    assert sent(http) == [("GET", OPTION_URL, {})]


# The found option: the record, with the id and url the lookup checked


def answer_search(http: HttpMock) -> None:
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, query=CONTRACT_QUERY, json=page(option()))


def answer_by_id(http: HttpMock) -> None:
    http.get(OPTION_URL, json=option())


# Each lookup returning the found option: how its record is answered, and the lookup.
FOUND_LOOKUPS: dict[str, tuple[Callable[[HttpMock], None], Operation]] = {
    "option_for_contract": (
        answer_search,
        lambda state: option_for_contract(
            state, "AAPL", *CONTRACT, method="get_option_instrument_data"
        ),
    ),
    "find_contract": (
        answer_search,
        lambda state: find_contract(state, "AAPL", check_contract(*CONTRACT)),
    ),
    "option_for_id": (answer_by_id, lambda state: option_for_id(state, OPTION_ID)),
    "option_for_order_by_id": (
        answer_by_id,
        lambda state: option_for_order_by_id(state, OPTION_ID),
    ),
}


@pytest.mark.parametrize("case", FOUND_LOOKUPS)
def test_each_lookup_returns_the_found_option_of_the_record(
    logged_out_client: Client, http: HttpMock, case: str
):
    answer, operation = FOUND_LOOKUPS[case]
    answer(http)

    found = run(logged_out_client, operation)

    assert isinstance(found, FoundOption)
    assert (found.id, found.url) == (OPTION_ID, OPTION_URL)
    assert isinstance(found.option, OptionInstrument)
    assert found.option.raw == option()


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


def test_no_match_is_not_found(logged_out_client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, json=page(other_option(type="put")))

    with pytest.raises(OptionNotFoundError):
        run(
            logged_out_client,
            option_for_contract,
            "AAPL",
            *CONTRACT,
            method="get_option_instrument_data",
        )
    assert len(http.calls) == 2


def test_two_matches_are_ambiguous(logged_out_client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, json=page(option(), other_option()))

    with pytest.raises(AmbiguousOptionError):
        run(
            logged_out_client,
            option_for_contract,
            "AAPL",
            *CONTRACT,
            method="get_option_instrument_data",
        )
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


# The read by id for an order: an id the order side checked, read as it is. The opening rule
# is the order side's (tests/option_orders/placement/test_opening.py). The states other than
# "active" are synthetic: every captured option record is "active".


def without(record: dict[str, Any], field: str) -> dict[str, Any]:
    return {name: value for name, value in record.items() if name != field}


@pytest.mark.parametrize(
    ("record", "state"),
    [
        pytest.param(option, "active", id="active"),
        pytest.param(lambda: {**option(), "state": "inactive"}, "inactive", id="inactive"),
        pytest.param(lambda: {**option(), "state": "expired"}, "expired", id="expired"),
        pytest.param(lambda: without(option(), "state"), None, id="removed"),
    ],
)
def test_an_order_read_by_id_returns_the_option_whatever_its_state_after_one_request(
    logged_out_client: Client,
    http: HttpMock,
    record: Callable[[], dict[str, Any]],
    state: str | None,
):
    http.get(OPTION_URL, json=record())

    found = run(logged_out_client, option_for_order_by_id, OPTION_ID)

    assert (found.id, found.url, found.option.state) == (OPTION_ID, OPTION_URL, state)
    assert sent(http) == [("GET", OPTION_URL, {})]


# Each read check, with an inactive state where the record has one, and what it raises.
READ_CHECKS: dict[str, tuple[int, Callable[[], dict[str, Any]], type[Exception]]] = {
    "not-found": (404, lambda: {"detail": "Not found."}, OptionNotFoundError),
    "another-option": (
        200,
        lambda: {**option(), "id": OTHER_OPTION_ID, "state": "inactive"},
        UnexpectedResponseError,
    ),
    "no-url": (
        200,
        lambda: {**without(option(), "url"), "state": "inactive"},
        IncompleteResponseError,
    ),
}


@pytest.mark.parametrize("case", READ_CHECKS)
def test_an_order_read_by_id_raises_the_read_checks(
    logged_out_client: Client, http: HttpMock, case: str
):
    status, record, error = READ_CHECKS[case]
    http.get(OPTION_URL, status=status, json=record())

    with pytest.raises(error) as raised:
        run(logged_out_client, option_for_order_by_id, OPTION_ID)
    if isinstance(raised.value, OptionNotFoundError):
        assert raised.value.option_id == OPTION_ID
    if isinstance(raised.value, IncompleteResponseError):
        assert raised.value.field == "url"


# Refusals before any request


# The lead each operation's refusals carry: the public method its routine checks for.
SYMBOL_LEADS = {
    "chain_for_symbol": "",
    "tradable_options": "find_tradable_options(): ",
    "option_for_contract": "get_option_instrument_data(): ",
}


@pytest.mark.parametrize("name", SYMBOL_OPERATIONS)
def test_a_bad_symbol_is_refused_before_any_request(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(TypeError, match=rf"^{re.escape(SYMBOL_LEADS[name])}symbol"):
        run(logged_out_client, SYMBOL_OPERATIONS[name], 5)
    assert http.calls == []


# Each operation called with one refused input, and the argument the refusal names after
# the lead of the method its routine checks for.
REFUSED: dict[str, tuple[Operation, str]] = {
    "filter-strike": (
        lambda state: tradable_options(state, "AAPL", strike_price=1.5),
        "find_tradable_options(): strike_price",
    ),
    "filter-type": (
        lambda state: tradable_options(state, "AAPL", option_type="both"),
        "find_tradable_options(): option_type",
    ),
    "contract-strike": (
        lambda state: option_for_contract(
            state, "AAPL", "2026-01-02", 1.5, "call", method="get_option_instrument_data"
        ),
        "get_option_instrument_data(): strike_price",
    ),
    "contract-date": (
        lambda state: option_for_contract(
            state, "AAPL", "x", "1", "call", method="get_option_instrument_data"
        ),
        "get_option_instrument_data(): expiration_date",
    ),
    "id": (lambda state: option_for_id(state, "not-an-id"), "option_id"),
}


@pytest.mark.parametrize("case", REFUSED)
def test_a_bad_input_is_refused_before_any_request(
    logged_out_client: Client, http: HttpMock, case: str
):
    operation, named = REFUSED[case]
    with pytest.raises((TypeError, ValueError), match=rf"^{re.escape(named)}"):
        run(logged_out_client, operation)
    assert http.calls == []
