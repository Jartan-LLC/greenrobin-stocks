"""The chain-ids operation: an index symbol to its record's ``tradable_chain_ids``.

Each case runs ``index_chain_ids`` through the harness's ``run_routine``, so on both
drivers, and asserts the one request it sends.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    NoTradableChainError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownSymbolError,
    UnreadableFieldError,
)
from greenrobin_stocks._options import index_chain_ids
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.options.index.payloads import (
    CHAIN_A,
    CHAIN_B,
    INDEXES,
    index_record,
    index_request,
    page,
    sent,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit


def chain_ids(client: Client, symbol: object) -> list[str]:
    return run_routine(client, index_chain_ids(client._state, symbol))  # type: ignore[arg-type]


def answer(http: HttpMock, json: Any = None, **reply: Any) -> None:
    http.get(INDEXES, query={"symbol": "SPX"}, **(reply or {"json": json}))


# Results


def test_the_listed_ids_come_back_in_order_as_read_after_one_request(
    logged_out_client: Client, http: HttpMock
):
    listed = [CHAIN_B.upper(), CHAIN_A]
    answer(http, page(index_record("SPX", listed)))

    assert chain_ids(logged_out_client, " spx ") == listed
    assert sent(http) == [index_request("SPX")]


def test_an_id_listed_twice_in_any_case_is_kept_once(client: Client, http: HttpMock):
    answer(http, page(index_record("SPX", [CHAIN_A, CHAIN_A.upper(), CHAIN_B])))

    assert chain_ids(client, "SPX") == [CHAIN_A, CHAIN_B]


def test_a_record_without_a_symbol_is_accepted(client: Client, http: HttpMock):
    record = index_record("SPX", [CHAIN_A])
    del record["symbol"]
    answer(http, page(record))

    assert chain_ids(client, "SPX") == [CHAIN_A]


def test_a_record_of_the_index_in_another_case_is_accepted(client: Client, http: HttpMock):
    answer(http, page(index_record(" spx ", [CHAIN_A])))

    assert chain_ids(client, "SPX") == [CHAIN_A]


# Refused before any request

INDEX_LIST = "'SPX', 'NDX', 'VIX', 'RUT', 'XSP'"


@pytest.mark.parametrize(
    ("symbol", "error", "pattern"),
    [
        (5, TypeError, r"^symbol must be a str"),
        (None, TypeError, r"^symbol must be a str"),
        ("  ", ValueError, r"^symbol"),
        ("AAPL", ValueError, rf"^symbol must be one of {INDEX_LIST}, not 'AAPL'$"),
        ("SPXW", ValueError, rf"^symbol must be one of {INDEX_LIST}, not 'SPXW'$"),
    ],
)
def test_a_symbol_that_is_not_an_index_is_refused_before_any_request(
    client: Client, http: HttpMock, symbol: object, error: type[Exception], pattern: str
):
    with pytest.raises(error, match=pattern):
        chain_ids(client, symbol)
    assert http.calls == []


# Failures, each after the one record request


def test_no_record_is_an_unknown_symbol(client: Client, http: HttpMock):
    answer(http, page())

    with pytest.raises(UnknownSymbolError) as raised:
        chain_ids(client, "SPX")

    assert raised.value.symbol == "SPX"
    assert sent(http) == [index_request("SPX")]


@pytest.mark.parametrize(
    ("results", "reason"),
    [
        (
            [index_record("SPX", [CHAIN_A]), index_record("SPX", [CHAIN_B])],
            "the answer holds more than one index record",
        ),
        (["not an object"], "a result isn't an object"),
        ([index_record("NDX", [CHAIN_A])], "the answer holds the record of another index"),
    ],
    ids=["two-records", "not-an-object", "another-index"],
)
def test_an_answer_that_is_not_one_record_for_the_index_is_unexpected(
    client: Client, http: HttpMock, results: list[Any], reason: str
):
    answer(http, page(*results))

    with pytest.raises(UnexpectedResponseError) as raised:
        chain_ids(client, "SPX")

    assert str(raised.value).endswith(f"/indexes/: {reason}; {ANSWER_CLAUSE}")
    assert (raised.value.status, raised.value.body) == (None, results)
    assert sent(http) == [index_request("SPX")]


@pytest.mark.parametrize("listed", ["absent", None, "", []], ids=["absent", "null", "blank", "[]"])
def test_a_record_without_chains_has_no_tradable_chain(
    client: Client, http: HttpMock, listed: object
):
    record = index_record("SPX", [])
    if listed == "absent":
        del record["tradable_chain_ids"]
    else:
        record["tradable_chain_ids"] = listed
    answer(http, page(record))

    with pytest.raises(NoTradableChainError) as raised:
        chain_ids(client, "SPX")

    assert raised.value.symbol == "SPX"
    assert sent(http) == [index_request("SPX")]


@pytest.mark.parametrize("listed", [CHAIN_A, [5], ["not-a-uuid"]], ids=["str", "int", "not-uuid"])
def test_chain_ids_that_are_not_a_list_of_ids_are_unreadable(
    client: Client, http: HttpMock, listed: object
):
    answer(http, page(index_record("SPX", [], tradable_chain_ids=listed)))

    with pytest.raises(UnreadableFieldError, match=r"^IndexRecord\.tradable_chain_ids: "):
        chain_ids(client, "SPX")
    assert sent(http) == [index_request("SPX")]


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
        ({"json": {"next": None}}, UnexpectedResponseError),
    ],
    ids=["500", "no-results"],
)
def test_a_failed_record_read_raises_the_request_paths_exception(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    answer(http, **reply)

    with pytest.raises(error) as raised:
        chain_ids(client, "SPX")

    assert type(raised.value) is error
    assert sent(http) == [index_request("SPX")]
