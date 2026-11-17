"""ST-002's lookup by contract on both clients: ``get_option_instrument_data`` and ``_id_for_option``.

Every case runs on ``Client`` and ``AsyncClient`` through the harness, on the copied
fixtures and synthetic variants of them, and asserts the exact requests sent: the
instrument lookup, then the search's pages, and nothing after them.
"""

import datetime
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
    OptionTickSchedule,
    UnknownSymbolError,
)
from tests.conftest import HttpMock
from tests.options.lookups.fixtures import (
    CHAIN_ID,
    CONTRACT,
    CONTRACT_QUERY,
    INSTRUMENT_REQUEST,
    OPTION_ID,
    OPTION_INSTRUMENTS,
    OPTION_URL,
    OTHER_CHAIN_ID,
    OTHER_OPTION_ID,
    PAGE_2,
    answer_instrument,
    empty_page,
    instrument_page,
    option_page,
    other_option,
    page,
    sent,
)

pytestmark = pytest.mark.unit

SEARCH = ("GET", OPTION_INSTRUMENTS, CONTRACT_QUERY)


# The by-contract lookup and its id helper, as calls on the harness client.
def by_contract(client: Client, *args: Any) -> object:
    return client.get_option_instrument_data(*args)


def id_by_contract(client: Client, *args: Any) -> object:
    return client._id_for_option(*args)


CALLS: dict[str, Callable[..., object]] = {
    "get_option_instrument_data": by_contract,
    "_id_for_option": id_by_contract,
}


def answer_search(http: HttpMock, answer: Any, **query: str) -> None:
    http.get(OPTION_INSTRUMENTS, query={**CONTRACT_QUERY, **query}, json=answer)


def assert_no_list_url(http: HttpMock) -> None:
    for call in http.calls:
        url = call.request.url
        assert "None" not in url.path
        assert not (str(url.copy_with(query=None)) == OPTION_INSTRUMENTS and not url.query)


# AC-002-1, AC-002-1b


def test_the_matching_option_is_returned_after_two_requests(client: Client, http: HttpMock):
    answer_instrument(http)
    answer_search(http, option_page())

    found = client.get_option_instrument_data("aapl", "2026-01-02", "122.5555", "call")

    assert isinstance(found, OptionInstrument)
    assert found.raw == option_page()["results"][0]
    assert (found.id, found.url, found.chain_id, found.chain_symbol) == (
        OPTION_ID,
        OPTION_URL,
        CHAIN_ID,
        "AAPL",
    )
    assert found.expiration_date == datetime.date(2026, 1, 2)
    assert found.strike_price == Decimal("122.5555")
    assert (found.type, found.state, found.tradability, found.rhs_tradability) == (
        "call",
        "active",
        "tradable",
        "tradable",
    )
    assert found.trade_value_multiplier == Decimal("122.5555")
    assert isinstance(found.min_ticks, OptionTickSchedule)
    assert found.min_ticks.cutoff_price == Decimal("1.55")
    assert isinstance(found.created_at, datetime.datetime)
    assert sent(http) == [INSTRUMENT_REQUEST, SEARCH]
    assert_no_list_url(http)


def test_a_match_on_a_later_page_is_returned_after_three_requests(client: Client, http: HttpMock):
    answer_instrument(http)
    answer_search(http, page(other_option(type="put"), link=PAGE_2))
    http.get(PAGE_2, json=option_page())

    found = client.get_option_instrument_data("AAPL", *CONTRACT)

    assert found.id == OPTION_ID
    assert sent(http) == [INSTRUMENT_REQUEST, SEARCH, ("GET", OPTION_INSTRUMENTS, {"cursor": "c2"})]


# AC-002-2, AC-002-2b


@pytest.mark.parametrize("call", CALLS)
def test_no_result_raises_not_found_with_no_further_request(
    client: Client, http: HttpMock, call: str
):
    answer_instrument(http)
    answer_search(http, empty_page())

    with pytest.raises(OptionNotFoundError) as raised:
        CALLS[call](client, "AAPL", *CONTRACT)

    error = raised.value
    assert (error.symbol, error.expiration_date, error.strike_price, error.option_type) == (
        "AAPL",
        "2026-01-02",
        Decimal("122.5555"),
        "call",
    )
    assert error.option_id is None
    assert sent(http) == [INSTRUMENT_REQUEST, SEARCH]


def test_the_committed_page_asked_for_another_strike_is_not_found(client: Client, http: HttpMock):
    answer_instrument(http)
    answer_search(http, option_page(), strike_price="122.5")

    with pytest.raises(OptionNotFoundError) as raised:
        client.get_option_instrument_data("AAPL", "2026-01-02", "122.5", "call")

    assert raised.value.strike_price == Decimal("122.5")
    assert str(raised.value) == (
        "no option matches symbol='AAPL', expiration_date='2026-01-02', "
        "strike_price='122.5', option_type='call'"
    )
    assert len(http.calls) == 2


@pytest.mark.parametrize(
    "changes",
    [
        {"expiration_date": "2026-01-09"},
        {"strike_price": "122.5556"},
        {"type": "put"},
        {"chain_id": OTHER_CHAIN_ID},
    ],
    ids=["date", "strike", "type", "chain"],
)
def test_a_mismatched_result_alone_is_not_found(
    client: Client, http: HttpMock, changes: dict[str, Any]
):
    answer_instrument(http)
    answer_search(http, page(other_option(**changes)))

    with pytest.raises(OptionNotFoundError):
        client.get_option_instrument_data("AAPL", *CONTRACT)
    assert len(http.calls) == 2


# AC-002-2c


@pytest.mark.parametrize("call", CALLS)
def test_two_matching_results_are_ambiguous(client: Client, http: HttpMock, call: str):
    answer_instrument(http)
    answer_search(http, page(option_page()["results"][0], other_option()))

    with pytest.raises(AmbiguousOptionError) as raised:
        CALLS[call](client, "AAPL", *CONTRACT)

    error = raised.value
    assert error.candidate_ids == (OPTION_ID, OTHER_OPTION_ID)
    assert (error.symbol, error.expiration_date, error.option_type) == (
        "AAPL",
        "2026-01-02",
        "call",
    )
    assert f"'{OPTION_ID}' ('AAPL'), '{OTHER_OPTION_ID}' ('AAPL')" in str(error)
    assert len(http.calls) == 2


# A sole match without its id or URL (LD-8)


@pytest.mark.parametrize("field", ["id", "url"])
def test_a_match_without_its_id_or_url_raises_naming_the_field(
    client: Client, http: HttpMock, field: str
):
    record = option_page()["results"][0]
    del record[field]
    answer_instrument(http)
    answer_search(http, page(record))

    with pytest.raises(IncompleteResponseError) as raised:
        client.get_option_instrument_data("AAPL", *CONTRACT)

    assert (raised.value.field, raised.value.subject) == (field, "AAPL")


# AC-002-2d


def no_chain_page() -> dict[str, Any]:
    answer = instrument_page()
    answer["results"][0]["tradable_chain_id"] = None
    return answer


@pytest.mark.parametrize(
    ("instrument", "error"),
    [(no_chain_page(), NoTradableChainError), (empty_page(), UnknownSymbolError)],
    ids=["no-chain", "unknown"],
)
@pytest.mark.parametrize("call", CALLS)
def test_no_chain_or_an_unknown_symbol_raises_after_one_request(
    client: Client, http: HttpMock, instrument: dict[str, Any], error: type[Exception], call: str
):
    answer_instrument(http, json=instrument)

    with pytest.raises(error):
        CALLS[call](client, "AAPL", *CONTRACT)
    assert sent(http) == [INSTRUMENT_REQUEST]


# AC-002-3


@pytest.mark.parametrize(
    ("arguments", "refusal"),
    [
        (("AAPL", "2026-01-02", 122.5, "call"), (TypeError, r"^strike_price .*not float; to pass")),
        (("AAPL", "2026-01-02", True, "call"), (TypeError, r"^strike_price")),
        (("AAPL", "2026-01-02", "abc", "call"), (ValueError, r"^strike_price")),
        (("AAPL", "2026-01-02", None, "call"), (TypeError, r"^strike_price")),
        ((" ", *CONTRACT), (ValueError, r"^symbol")),
        ((5, *CONTRACT), (TypeError, r"^symbol")),
        (("AAPL", "2026-02-30", "1", "call"), (ValueError, r"^expiration_date")),
        (("AAPL", None, "1", "call"), (TypeError, r"^expiration_date")),
        (("AAPL", "2026-01-02", "1", "both"), (ValueError, r"^option_type")),
        (("AAPL", "2026-01-02", "1", None), (TypeError, r"^option_type")),
    ],
    ids=[
        "float",
        "bool",
        "abc",
        "no-strike",
        "blank-symbol",
        "int-symbol",
        "no-such-day",
        "no-date",
        "both",
        "no-type",
    ],
)
@pytest.mark.parametrize("call", CALLS)
def test_a_refused_input_raises_before_any_request(
    client: Client,
    http: HttpMock,
    arguments: tuple[Any, ...],
    refusal: tuple[type[Exception], str],
    call: str,
):
    error, message = refusal
    with pytest.raises(error, match=message):
        CALLS[call](client, *arguments)
    assert http.calls == []


# AC-002-6


def test_the_option_id_helper_returns_the_matching_id_after_the_same_requests(
    client: Client, http: HttpMock
):
    answer_instrument(http)
    answer_search(http, option_page())

    assert client._id_for_option(" aapl ", "2026-01-02", Decimal("122.5555"), " CALL") == OPTION_ID
    assert sent(http) == [INSTRUMENT_REQUEST, SEARCH]
