"""``OptionNotFoundError``'s message names which cause applied, on both clients.

Three causes raise it for an option id: Robinhood answers 404 for the id, a market-data
answer has no entry for the option, or it holds ``null`` in the option's place where the
read's result is the quote. Each gets its own message; the attributes are the same for all
three: ``option_id`` set, the contract fields ``None``.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client, OptionNotFoundError
from tests.client.exceptions_support import ROUND_TRIPS
from tests.conftest import HttpMock
from tests.options.quotes.fixtures import (
    CONTRACT,
    OPTION_ID,
    OPTION_URL,
    answer_instrument,
    answer_market_data,
    answer_search,
    batch,
    load,
    option,
    page,
)

pytestmark = pytest.mark.unit

FILTERS = {"expiration_dates": "2026-01-02", "strike_price": "122.5555", "type": "call"}
NO_SUCH_OPTION = f"no option matches option_id='{OPTION_ID}'"
NO_ENTRY = f"no market-data entry for option_id='{OPTION_ID}'"
NULL_ENTRY = (
    f"a null market-data entry for option_id='{OPTION_ID}': Robinhood has no market data for it yet"
)


def answer_404(http: HttpMock) -> None:
    http.get(OPTION_URL, status=404, json={"detail": "Not found."})


def answer_contract_search(http: HttpMock) -> None:
    answer_instrument(http)
    answer_search(http, load("get_option_market_data", 2), **FILTERS)


def by_id_404(client: Client, http: HttpMock) -> object:
    answer_404(http)
    return client.get_option_instrument_data_by_id(OPTION_ID.upper())


def market_data_by_id_missing(client: Client, http: HttpMock) -> object:
    answer_market_data(http, [OPTION_ID], json=batch())
    return client.get_option_market_data_by_id(OPTION_ID)


def market_data_by_id_null(client: Client, http: HttpMock) -> object:
    answer_market_data(http, [OPTION_ID], json=batch(None))
    return client.get_option_market_data_by_id(OPTION_ID)


def market_data_by_contract_missing(client: Client, http: HttpMock) -> object:
    answer_contract_search(http)
    answer_market_data(http, [OPTION_ID], json=batch())
    return client.get_option_market_data("AAPL", *CONTRACT)


def market_data_by_contract_null(client: Client, http: HttpMock) -> object:
    answer_contract_search(http)
    answer_market_data(http, [OPTION_ID], json=batch(None))
    return client.get_option_market_data("AAPL", *CONTRACT)


def finder_missing(client: Client, http: HttpMock) -> object:
    found = option(0, id=OPTION_ID, url=OPTION_URL)
    answer_instrument(http)
    answer_search(http, page(found), strike_price="122.5555")
    answer_market_data(http, [OPTION_ID], json=batch())
    return client.find_options_by_strike("AAPL", "122.5555")


CASES: list[Any] = [
    pytest.param(by_id_404, NO_SUCH_OPTION, id="404-by-id"),
    pytest.param(market_data_by_id_missing, NO_ENTRY, id="missing-by-id"),
    pytest.param(market_data_by_contract_missing, NO_ENTRY, id="missing-by-contract"),
    pytest.param(finder_missing, NO_ENTRY, id="missing-in-a-finder"),
    pytest.param(market_data_by_id_null, NULL_ENTRY, id="null-by-id"),
    pytest.param(market_data_by_contract_null, NULL_ENTRY, id="null-by-contract"),
]


@pytest.mark.parametrize(("call", "message"), CASES)
def test_each_cause_gets_its_own_message_and_the_same_attributes(
    client: Client,
    http: HttpMock,
    call: Callable[[Client, HttpMock], object],
    message: str,
):
    with pytest.raises(OptionNotFoundError) as raised:
        call(client, http)

    error = raised.value
    assert error.args == (message,)
    assert error.option_id == OPTION_ID
    assert (error.symbol, error.expiration_date, error.strike_price, error.option_type) == (
        None,
        None,
        None,
        None,
    )


def test_the_three_messages_differ():
    assert len({NO_SUCH_OPTION, NO_ENTRY, NULL_ENTRY}) == 3


@pytest.mark.parametrize("round_trip", ROUND_TRIPS)
@pytest.mark.parametrize(("call", "message"), CASES)
def test_each_cause_comes_back_whole(
    client: Client,
    http: HttpMock,
    call: Callable[[Client, HttpMock], object],
    message: str,
    round_trip: Callable[[BaseException], BaseException],
):
    with pytest.raises(OptionNotFoundError) as raised:
        call(client, http)

    rebuilt = round_trip(raised.value)

    assert type(rebuilt) is OptionNotFoundError
    assert rebuilt.args == (message,)
    assert vars(rebuilt) == vars(raised.value)
