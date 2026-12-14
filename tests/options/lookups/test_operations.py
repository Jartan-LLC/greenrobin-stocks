"""The option operations other areas call, and the read by id behind them, run on both drivers.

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
    InactiveOptionError,
    IncompleteResponseError,
    NoTradableChainError,
    OptionChain,
    OptionInstrument,
    OptionNotFoundError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownSymbolError,
    _options,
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
        state, symbol, *CONTRACT, method=None
    ),
}


Operation = Callable[[ClientState], Routine[Any]]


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

    found = run(logged_out_client, option_for_contract, "AAPL", *CONTRACT, method=None)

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

    found = run(logged_out_client, option_for_contract, "AAPL", *CONTRACT, method=None)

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
        lambda state: option_for_contract(state, "AAPL", *CONTRACT, method=None),
    ),
    "find_contract": (
        answer_search,
        lambda state: find_contract(state, "AAPL", check_contract(*CONTRACT, method=None)),
    ),
    "option_for_id": (answer_by_id, lambda state: option_for_id(state, OPTION_ID)),
    "order-opening": (
        answer_by_id,
        lambda state: option_for_order_by_id(state, OPTION_ID, opening=True),
    ),
    "order-closing": (
        answer_by_id,
        lambda state: option_for_order_by_id(state, OPTION_ID, opening=False),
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


@pytest.mark.parametrize("value", [7, None, b"58ed3651-0ef6-5622-97ba-9152a88f9150"])
@pytest.mark.parametrize("opening", [True, False])
def test_an_order_read_by_id_refuses_an_id_other_than_a_str_before_any_request(
    logged_out_client: Client, http: HttpMock, value: object, opening: bool
):
    with pytest.raises(TypeError, match=r"^option_id"):
        run(logged_out_client, option_for_order_by_id, value, opening=opening)
    assert http.calls == []


def test_the_root_does_not_re_import_option_filters():
    assert not hasattr(_options, "OptionFilters")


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
        run(logged_out_client, option_for_contract, "AAPL", *CONTRACT, method=None)
    assert len(http.calls) == 2


def test_two_matches_are_ambiguous(logged_out_client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(OPTION_INSTRUMENTS, json=page(option(), other_option()))

    with pytest.raises(AmbiguousOptionError):
        run(logged_out_client, option_for_contract, "AAPL", *CONTRACT, method=None)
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


# The read by id for an order. The states other than "active" are synthetic: every
# captured option record is "active".


def without(record: dict[str, Any], field: str) -> dict[str, Any]:
    return {name: value for name, value in record.items() if name != field}


def test_an_opening_read_by_id_returns_an_active_option_after_one_request(
    logged_out_client: Client, http: HttpMock
):
    http.get(OPTION_URL, json=option())

    found = run(logged_out_client, option_for_order_by_id, OPTION_ID, opening=True)

    assert (found.id, found.url) == (OPTION_ID, OPTION_URL)
    assert sent(http) == [("GET", OPTION_URL, {})]


@pytest.mark.parametrize("value", ["inactive", "expired"])
def test_an_opening_read_by_id_refuses_an_inactive_option_after_one_request(
    logged_out_client: Client, http: HttpMock, value: str
):
    http.get(OPTION_URL, json={**option(), "state": value})

    with pytest.raises(InactiveOptionError) as raised:
        run(logged_out_client, option_for_order_by_id, OPTION_ID, opening=True)
    assert (raised.value.option_id, raised.value.state) == (OPTION_ID, value)
    assert sent(http) == [("GET", OPTION_URL, {})]


def test_an_opening_read_by_id_names_the_id_lower_cased(logged_out_client: Client, http: HttpMock):
    http.get(OPTION_URL, json={**option(), "state": "inactive"})

    with pytest.raises(InactiveOptionError) as raised:
        run(logged_out_client, option_for_order_by_id, OPTION_ID.upper(), opening=True)
    assert raised.value.option_id == OPTION_ID


@pytest.mark.parametrize(
    "record",
    [
        pytest.param(lambda: without(option(), "state"), id="removed"),
        pytest.param(lambda: {**option(), "state": None}, id="null"),
        pytest.param(lambda: {**option(), "state": ""}, id="empty"),
    ],
)
def test_an_opening_read_by_id_refuses_a_record_without_state(
    logged_out_client: Client, http: HttpMock, record: Callable[[], dict[str, Any]]
):
    http.get(OPTION_URL, json=record())

    with pytest.raises(IncompleteResponseError) as raised:
        run(logged_out_client, option_for_order_by_id, OPTION_ID, opening=True)
    assert (raised.value.field, raised.value.subject) == ("state", OPTION_ID)
    assert sent(http) == [("GET", OPTION_URL, {})]


@pytest.mark.parametrize(
    ("record", "state"),
    [
        pytest.param(lambda: {**option(), "state": "inactive"}, "inactive", id="inactive"),
        pytest.param(lambda: {**option(), "state": "expired"}, "expired", id="expired"),
        pytest.param(lambda: without(option(), "state"), None, id="removed"),
    ],
)
def test_a_closing_read_by_id_returns_the_option_whatever_its_state(
    logged_out_client: Client,
    http: HttpMock,
    record: Callable[[], dict[str, Any]],
    state: str | None,
):
    http.get(OPTION_URL, json=record())

    found = run(logged_out_client, option_for_order_by_id, OPTION_ID, opening=False)

    assert (found.id, found.option.state) == (OPTION_ID, state)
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


@pytest.mark.parametrize("opening", [True, False])
@pytest.mark.parametrize("case", READ_CHECKS)
def test_an_order_read_by_id_raises_the_read_checks_first(
    logged_out_client: Client, http: HttpMock, case: str, opening: bool
):
    status, record, error = READ_CHECKS[case]
    http.get(OPTION_URL, status=status, json=record())

    with pytest.raises(error) as raised:
        run(logged_out_client, option_for_order_by_id, OPTION_ID, opening=opening)
    if isinstance(raised.value, OptionNotFoundError):
        assert raised.value.option_id == OPTION_ID
    if isinstance(raised.value, IncompleteResponseError):
        assert raised.value.field == "url"


# Refusals before any request


@pytest.mark.parametrize("name", SYMBOL_OPERATIONS)
def test_a_bad_symbol_is_refused_before_any_request(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(TypeError, match=r"^symbol"):
        run(logged_out_client, SYMBOL_OPERATIONS[name], 5)
    assert http.calls == []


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
        lambda state: option_for_contract(state, "AAPL", "2026-01-02", 1.5, "call", method=None),
        "strike_price",
    ),
    "contract-date": (
        lambda state: option_for_contract(state, "AAPL", "x", "1", "call", method=None),
        "expiration_date",
    ),
    "id": (lambda state: option_for_id(state, "not-an-id"), "option_id"),
    "order-id": (
        lambda state: option_for_order_by_id(state, "not-an-id", opening=True),
        "option_id",
    ),
}


@pytest.mark.parametrize("case", REFUSED)
def test_a_bad_input_is_refused_before_any_request(
    logged_out_client: Client, http: HttpMock, case: str
):
    operation, named = REFUSED[case]
    with pytest.raises((TypeError, ValueError), match=rf"^{named}"):
        run(logged_out_client, operation)
    assert http.calls == []
