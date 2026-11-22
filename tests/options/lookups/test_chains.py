"""Chain lookups on both clients: ``get_chains``, ``_id_for_chain`` and ``_id_for_group``.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent.
"""

from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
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
from tests.conftest import HttpMock
from tests.options.lookups.fixtures import (
    CHAIN_ID,
    CHAIN_REQUEST,
    CHAIN_URL,
    INSTRUMENT_REQUEST,
    UNDERLYING_ID,
    answer_instrument,
    chain,
    empty_page,
    instrument_page,
    page,
    sent,
)

pytestmark = pytest.mark.unit

# Each lookup that reaches a chain, as a call on the harness client.
CHAIN_CALLS: dict[str, Callable[[Client, Any], object]] = {
    "get_chains": lambda client, symbol: client.get_chains(symbol),
    "find_tradable_options": lambda client, symbol: client.find_tradable_options(symbol),
    "_id_for_chain": lambda client, symbol: client._id_for_chain(symbol),
    "_id_for_group": lambda client, symbol: client._id_for_group(symbol),
}
SYMBOL_CALLS: dict[str, Callable[[Client, Any], object]] = {
    name: CHAIN_CALLS[name] for name in ("get_chains", "_id_for_chain", "_id_for_group")
}


def no_chain_page(how: str) -> dict[str, Any]:
    """The captured instrument page with its ``tradable_chain_id`` nulled, removed or blank."""
    answer = instrument_page()
    record = answer["results"][0]
    if how == "removed":
        del record["tradable_chain_id"]
    else:
        record["tradable_chain_id"] = None if how == "null" else ""
    return answer


def test_a_symbols_chain_is_read_with_two_requests(client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(CHAIN_URL, json=chain())

    found = client.get_chains(" aapl")

    assert isinstance(found, OptionChain)
    assert found.id == CHAIN_ID
    assert found.symbol == "AAPL"
    assert found.raw == chain()
    assert sent(http) == [INSTRUMENT_REQUEST, CHAIN_REQUEST]


def test_nothing_is_remembered_between_calls(client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(CHAIN_URL, json=chain())

    client.get_chains("AAPL")
    client.get_chains("AAPL")

    assert sent(http) == [INSTRUMENT_REQUEST, CHAIN_REQUEST] * 2


@pytest.mark.parametrize("how", ["null", "removed", "blank"])
@pytest.mark.parametrize("call", CHAIN_CALLS)
def test_a_symbol_without_a_tradable_chain_raises_after_one_request(
    client: Client, http: HttpMock, how: str, call: str
):
    answer_instrument(http, json=no_chain_page(how))

    with pytest.raises(NoTradableChainError) as raised:
        CHAIN_CALLS[call](client, "aapl")

    assert raised.value.symbol == "AAPL"
    assert "'AAPL'" in str(raised.value)
    assert sent(http) == [INSTRUMENT_REQUEST]
    assert not any(
        "options/chains/" in str(c.request.url) or "None" in str(c.request.url) for c in http.calls
    )


@pytest.mark.parametrize("call", CHAIN_CALLS)
def test_an_unknown_symbol_raises_after_one_request(client: Client, http: HttpMock, call: str):
    answer_instrument(http, json=empty_page())

    with pytest.raises(UnknownSymbolError) as raised:
        CHAIN_CALLS[call](client, "AAPL")

    assert raised.value.symbol == "AAPL"
    assert sent(http) == [INSTRUMENT_REQUEST]


# Chain answer gaps


@pytest.mark.parametrize("answer", [page(chain()), {}], ids=["list-page", "empty-object"])
def test_a_chain_answer_without_an_id_raises(client: Client, http: HttpMock, answer: Any):
    answer_instrument(http)
    http.get(CHAIN_URL, json=answer)

    with pytest.raises(IncompleteResponseError) as raised:
        client.get_chains("AAPL")

    assert (raised.value.field, raised.value.subject) == ("id", "AAPL")


def test_the_record_of_another_chain_is_refused(client: Client, http: HttpMock):
    other = chain()
    other["id"] = "00000000-0000-4000-8000-000000000000"
    answer_instrument(http)
    http.get(CHAIN_URL, json=other)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.get_chains("AAPL")

    assert (raised.value.status, raised.value.body) == (None, other)


def test_a_chain_answer_that_isnt_an_object_is_unreadable(client: Client, http: HttpMock):
    answer_instrument(http)
    http.get(CHAIN_URL, json=[chain()])

    with pytest.raises(UnreadableFieldError):
        client.get_chains("AAPL")


def test_the_chain_id_helper_returns_the_tradable_chain_id_after_one_request(
    client: Client, http: HttpMock
):
    answer_instrument(http)

    assert client._id_for_chain("aapl") == CHAIN_ID
    assert sent(http) == [INSTRUMENT_REQUEST]


def test_the_group_id_helper_returns_the_first_underlying_id_after_two_requests(
    client: Client, http: HttpMock
):
    answer_instrument(http)
    http.get(CHAIN_URL, json=chain())

    assert client._id_for_group("AAPL") == UNDERLYING_ID
    assert sent(http) == [INSTRUMENT_REQUEST, CHAIN_REQUEST]


@pytest.mark.parametrize(
    "underlying",
    ["removed", None, [], [{"instrument": "x", "quantity": 1}]],
    ids=["removed", "null", "empty", "first-without-id"],
)
def test_a_chain_without_underlying_instruments_has_no_group_id(
    client: Client, http: HttpMock, underlying: Any
):
    record = chain()
    if underlying == "removed":
        del record["underlying_instruments"]
    else:
        record["underlying_instruments"] = underlying
    answer_instrument(http)
    http.get(CHAIN_URL, json=record)

    with pytest.raises(IncompleteResponseError) as raised:
        client._id_for_group("AAPL")

    assert (raised.value.field, raised.value.subject) == ("underlying_instruments", "AAPL")


@pytest.mark.parametrize(
    ("symbol", "error"),
    [("  ", ValueError), (42, TypeError), (None, TypeError)],
    ids=["blank", "int", "None"],
)
@pytest.mark.parametrize("call", SYMBOL_CALLS)
def test_a_bad_symbol_is_refused_before_any_request(
    client: Client, http: HttpMock, symbol: object, error: type[Exception], call: str
):
    with pytest.raises(error, match=r"^symbol"):
        SYMBOL_CALLS[call](client, symbol)
    assert http.calls == []


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
        ({"body": "<html>not json</html>"}, UnexpectedResponseError),
    ],
    ids=["500", "timeout", "not-json"],
)
def test_a_failed_chain_request_raises_the_request_paths_exception(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    answer_instrument(http)
    http.get(CHAIN_URL, **reply)

    with pytest.raises(Exception) as raised:  # noqa: PT011 -- the class is checked exactly below
        client.get_chains("AAPL")

    assert type(raised.value) is error
    assert sent(http) == [INSTRUMENT_REQUEST, CHAIN_REQUEST]


def test_a_failed_instrument_request_raises_for_the_helpers(client: Client, http: HttpMock):
    answer_instrument(http, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError):
        client._id_for_chain("AAPL")
    assert sent(http) == [INSTRUMENT_REQUEST]
