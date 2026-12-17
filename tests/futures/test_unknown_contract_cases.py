"""``UnknownContractError``'s cases: a missing contract apart from a contract with no quote.

By symbol, a contract the lookup found whose quote is missing carries the found id beside the
symbol and says it has no quote; an unknown symbol keeps its own message and no id. By id, a
quote read answered with no item says no quote was found, with no cause, and a 404 keeps the
"no contract has the id" message, chained. Every client case runs on both clients.
"""

import dataclasses
import importlib
import inspect
import pkgutil
import typing
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    RequestRefusedError,
    UnknownContract,
    UnknownContractError,
    _futures,
)
from greenrobin_stocks._futures import _reads
from tests.conftest import HttpMock
from tests.docstring_raises import entries, has_section
from tests.futures.fixtures import event_contract_payloads as event
from tests.futures.fixtures.futures_payloads import (
    CONTRACT_BY_SYMBOL_URL,
    CONTRACT_ID,
    QUOTES_URL,
    lookup_answer,
)

pytestmark = pytest.mark.unit

NOT_FOUND = {"status": 404, "json": {"detail": "Not found."}}
# The quotes read's answers that hold no quote for the id sent, and its 404.
NO_QUOTE: list[Any] = [
    pytest.param({"json": {"data": [None]}}, id="null-item"),
    pytest.param({"json": {"data": []}}, id="no-item"),
]
QUOTE_ANSWERS: list[Any] = [*NO_QUOTE, pytest.param(NOT_FOUND, id="404")]


def _assert_cause(error: BaseException, answer: dict[str, Any]) -> None:
    if answer is NOT_FOUND:
        assert isinstance(error.__cause__, RequestRefusedError)
        assert error.__cause__.status == 404
    else:
        assert error.__cause__ is None


# By symbol: the contract found has no quote


@pytest.mark.parametrize("answer", QUOTE_ANSWERS)
def test_a_found_contract_with_no_quote_says_so_and_carries_its_id(
    client: Client, http: HttpMock, answer: dict[str, Any]
):
    http.get(CONTRACT_BY_SYMBOL_URL, json=lookup_answer())
    http.get(QUOTES_URL, **answer)

    with pytest.raises(UnknownContractError) as raised:
        client.get_futures_quote(" esz26 ")

    error = raised.value
    assert error.args == ("the futures contract with the symbol 'ESZ26' has no quote",)
    assert (error.product, error.symbol, error.contract_id) == ("futures", "ESZ26", CONTRACT_ID)
    _assert_cause(error, answer)


@pytest.mark.parametrize(
    "lookup",
    [
        pytest.param({"status": 404, "json": {}}, id="404"),
        pytest.param({"json": {"result": None}}, id="no-result"),
    ],
)
def test_an_unknown_symbol_keeps_its_message_and_no_id(
    client: Client, http: HttpMock, lookup: dict[str, Any]
):
    http.get(CONTRACT_BY_SYMBOL_URL, **lookup)

    with pytest.raises(UnknownContractError) as raised:
        client.get_futures_quote(" esz26 ")

    error = raised.value
    assert error.args == ("no futures contract has the symbol 'ESZ26'",)
    assert (error.symbol, error.contract_id) == ("ESZ26", None)
    assert (error.__cause__ is None) == ("status" not in lookup)


# By id: no quote apart from a 404


def _futures_quote(client: Client, contract_id: str) -> object:
    return client.get_futures_quote_by_id(contract_id)


def _event_contract_quote(client: Client, contract_id: str) -> object:
    return client.get_event_contract_quote_by_id(contract_id)


BY_ID: list[Any] = [
    pytest.param((_futures_quote, QUOTES_URL, CONTRACT_ID, "futures contract"), id="futures"),
    pytest.param(
        (_event_contract_quote, event.QUOTES_URL, event.CONTRACT_ID, "event contract"),
        id="event-contracts",
    ),
]
ByIdRead = tuple[Callable[[Client, str], object], str, str, str]


@pytest.mark.parametrize("answer", NO_QUOTE)
@pytest.mark.parametrize("read", BY_ID)
def test_a_quote_by_id_with_no_item_says_no_quote_was_found(
    client: Client, http: HttpMock, read: ByIdRead, answer: dict[str, Any]
):
    call, url, contract_id, noun = read
    http.get(url, **answer)

    with pytest.raises(UnknownContractError) as raised:
        call(client, contract_id)

    error = raised.value
    assert error.args == (f"no {noun} quote was found for the id {contract_id!r}",)
    assert (error.symbol, error.contract_id) == (None, contract_id)
    assert error.__cause__ is None


@pytest.mark.parametrize("read", BY_ID)
def test_a_quote_by_id_answered_404_says_no_contract_has_the_id_chained(
    client: Client, http: HttpMock, read: ByIdRead
):
    call, url, contract_id, noun = read
    http.get(url, **NOT_FOUND)

    with pytest.raises(UnknownContractError) as raised:
        call(client, contract_id)

    error = raised.value
    assert error.args == (f"no {noun} has the id {contract_id!r}",)
    assert (error.symbol, error.contract_id) == (None, contract_id)
    _assert_cause(error, NOT_FOUND)


# The exception's accepted and refused combinations


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param({}, id="neither"),
        pytest.param({"symbol": "ESZ26", "contract_id": CONTRACT_ID}, id="both-not-missing"),
        pytest.param({"quote_missing": True}, id="missing-neither"),
        pytest.param({"symbol": "ESZ26", "quote_missing": True}, id="missing-symbol-only"),
    ],
)
def test_the_exception_refuses_a_combination_no_case_has(arguments: dict[str, Any]):
    with pytest.raises(TypeError, match=r"^give "):
        UnknownContractError(product="futures", **arguments)


def test_the_exception_takes_the_symbol_and_the_found_id_for_a_missing_quote():
    error = UnknownContractError(
        product="futures", symbol="ESZ26", contract_id=CONTRACT_ID, quote_missing=True
    )

    assert (error.symbol, error.contract_id) == ("ESZ26", CONTRACT_ID)
    assert CONTRACT_ID not in str(error)
    assert not hasattr(error, "quote_missing")


# The batch report names one contract by id


def test_the_report_has_the_product_and_a_required_str_id():
    assert [f.name for f in dataclasses.fields(UnknownContract)] == ["product", "contract_id"]
    assert typing.get_type_hints(UnknownContract)["contract_id"] is str
    with pytest.raises(TypeError):
        UnknownContract("futures")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        UnknownContract("futures", CONTRACT_ID)  # type: ignore[misc]
    assert UnknownContract("futures", contract_id=CONTRACT_ID).contract_id == CONTRACT_ID


# The reads package re-exports nothing of the futures request base


@pytest.mark.parametrize("name", ["PRODUCT", "futures_post", "resolve_futures_account"])
def test_the_reads_package_doesnt_re_export_the_request_base(name: str):
    assert not hasattr(_reads, name)


# The Raises sections


READS = (
    "get_futures_contract",
    "get_futures_contract_by_id",
    "get_futures_contracts",
    "get_futures_quote",
    "get_futures_quote_by_id",
    "get_futures_quotes_by_id",
    "get_event_contract_quote_by_id",
    "get_event_contract_quotes_by_id",
)


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("name", READS)
def test_each_quote_and_contract_read_names_unexpected_response(cls: type, name: str):
    assert entries(getattr(cls, name))["UnexpectedResponseError"]


def _documented() -> Iterator[Callable[..., object]]:
    """Every function, class and method defined under the futures slot."""
    names = [m.name for m in pkgutil.walk_packages(_futures.__path__, f"{_futures.__name__}.")]
    for module in [_futures, *(importlib.import_module(name) for name in names)]:
        for value in vars(module).values():
            if getattr(value, "__module__", None) != module.__name__:
                continue
            if inspect.isfunction(value):
                yield value
            elif inspect.isclass(value):
                yield value
                yield from (v for v in vars(value).values() if inspect.isfunction(v))


def test_no_raises_entry_under_the_slot_starts_with_also():
    found = [
        f"{function.__qualname__}: {name}"
        for function in _documented()
        if has_section(function)
        for name, text in entries(function).items()
        if text.startswith("Also")
    ]

    assert found == []


def test_the_walk_reaches_the_quote_read_methods():
    qualnames = {function.__qualname__ for function in _documented()}

    assert {"SyncMethods.get_futures_quote_by_id", "AsyncMethods.get_futures_quote_by_id"} <= (
        qualnames
    )
