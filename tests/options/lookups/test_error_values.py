"""The values the option lookup errors carry, on both clients, and after a pickle or a copy.

A contract lookup's error holds the asked expiration date as a ``datetime.date``, whichever
form the caller gave it in, while its message writes the day ``YYYY-MM-DD`` as before.
``AmbiguousOptionError.candidate_symbols`` holds each candidate's chain symbol, index for
index with ``candidate_ids``. The errors that ask for no day hold ``None``.
"""

import datetime
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import AmbiguousOptionError, Client, OptionNotFoundError
from tests.client.exceptions_support import ROUND_TRIPS
from tests.conftest import HttpMock
from tests.options.index.payloads import CHAIN_A, CHAIN_B, answer_chains
from tests.options.lookups.fixtures import (
    CONTRACT_QUERY,
    OPTION_ID,
    OPTION_INSTRUMENTS,
    OPTION_URL,
    OTHER_OPTION_ID,
    answer_instrument,
    empty_page,
    option_page,
    other_option,
    page,
)
from tests.options.quotes.fixtures import answer_market_data, batch

pytestmark = pytest.mark.unit

ASKED_DAY = datetime.date(2026, 1, 2)
ASKED = "symbol='AAPL', expiration_date='2026-01-02', strike_price='122.5555', option_type='call'"


def answer_search(http: HttpMock, answer: Any) -> None:
    http.get(OPTION_INSTRUMENTS, query=CONTRACT_QUERY, json=answer)


def two_matches(http: HttpMock) -> None:
    answer_instrument(http)
    answer_search(http, page(option_page()["results"][0], other_option(chain_symbol=None)))


@pytest.fixture(params=["2026-01-02", ASKED_DAY], ids=["str", "date"])
def expiration(request: pytest.FixtureRequest) -> str | datetime.date:
    return request.param


# The contract lookup


def test_no_match_carries_the_asked_day_as_a_date(
    client: Client, http: HttpMock, expiration: str | datetime.date
):
    answer_instrument(http)
    answer_search(http, empty_page())

    with pytest.raises(OptionNotFoundError) as raised:
        client.get_option_instrument_data("AAPL", expiration, "122.5555", "call")

    error = raised.value
    assert type(error.expiration_date) is datetime.date
    assert error.expiration_date == ASKED_DAY
    assert error.args == (f"no option matches {ASKED}",)


def test_two_matches_carry_the_asked_day_and_each_candidates_chain_symbol(
    client: Client, http: HttpMock, expiration: str | datetime.date
):
    two_matches(http)

    with pytest.raises(AmbiguousOptionError) as raised:
        client.get_option_instrument_data("AAPL", expiration, "122.5555", "call")

    error = raised.value
    assert type(error.expiration_date) is datetime.date
    assert error.expiration_date == ASKED_DAY
    assert error.candidate_ids == (OPTION_ID, OTHER_OPTION_ID)
    assert error.candidate_symbols == ("AAPL", None)
    assert error.args == (
        f"several candidates match {ASKED}: "
        f"'{OPTION_ID}' ('AAPL'), '{OTHER_OPTION_ID}' (no chain symbol)",
    )


# The errors that ask for no day


def test_two_chains_of_an_index_carry_their_symbols_and_no_day(client: Client, http: HttpMock):
    # Neither listed chain carries the index's own symbol, so neither can be picked.
    answer_chains(http, "SPX", [(CHAIN_A, "SPXW"), (CHAIN_B, "SPXQ")])

    with pytest.raises(AmbiguousOptionError) as raised:
        client.get_chains("SPX")

    error = raised.value
    assert error.candidate_ids == (CHAIN_A, CHAIN_B)
    assert error.candidate_symbols == ("SPXW", "SPXQ")
    assert error.expiration_date is None


def by_id_unknown(client: Client, http: HttpMock) -> object:
    http.get(OPTION_URL, status=404, json={"detail": "Not found."})
    return client.get_option_instrument_data_by_id(OPTION_ID)


def market_data_by_id_missing(client: Client, http: HttpMock) -> object:
    answer_market_data(http, [OPTION_ID], json=batch())
    return client.get_option_market_data_by_id(OPTION_ID)


@pytest.mark.parametrize("call", [by_id_unknown, market_data_by_id_missing])
def test_an_error_by_id_carries_no_day(
    client: Client, http: HttpMock, call: Callable[[Client, HttpMock], object]
):
    with pytest.raises(OptionNotFoundError) as raised:
        call(client, http)

    assert raised.value.option_id == OPTION_ID
    assert raised.value.expiration_date is None


# Pickle and copies


@pytest.mark.parametrize("round_trip", ROUND_TRIPS)
def test_a_not_found_error_comes_back_with_its_day(
    client: Client, http: HttpMock, round_trip: Callable[[BaseException], BaseException]
):
    answer_instrument(http)
    answer_search(http, empty_page())
    with pytest.raises(OptionNotFoundError) as raised:
        client.get_option_instrument_data("AAPL", ASKED_DAY, "122.5555", "call")
    error = raised.value

    rebuilt = round_trip(error)

    assert isinstance(rebuilt, OptionNotFoundError)
    assert rebuilt.args == error.args
    assert rebuilt.expiration_date == ASKED_DAY
    assert type(rebuilt.expiration_date) is datetime.date
    assert (rebuilt.symbol, rebuilt.strike_price, rebuilt.option_type) == (
        "AAPL",
        Decimal("122.5555"),
        "call",
    )


@pytest.mark.parametrize("round_trip", ROUND_TRIPS)
def test_an_ambiguous_error_comes_back_with_its_day_and_both_candidate_tuples(
    client: Client, http: HttpMock, round_trip: Callable[[BaseException], BaseException]
):
    two_matches(http)
    with pytest.raises(AmbiguousOptionError) as raised:
        client.get_option_instrument_data("AAPL", ASKED_DAY, "122.5555", "call")
    error = raised.value

    rebuilt = round_trip(error)

    assert isinstance(rebuilt, AmbiguousOptionError)
    assert rebuilt.args == error.args
    assert rebuilt.expiration_date == ASKED_DAY
    assert type(rebuilt.expiration_date) is datetime.date
    assert rebuilt.candidate_ids == (OPTION_ID, OTHER_OPTION_ID)
    assert rebuilt.candidate_symbols == ("AAPL", None)


@pytest.mark.parametrize("round_trip", ROUND_TRIPS)
def test_an_index_ambiguity_comes_back_with_its_chain_symbols(
    client: Client, http: HttpMock, round_trip: Callable[[BaseException], BaseException]
):
    answer_chains(http, "SPX", [(CHAIN_A, "SPXW"), (CHAIN_B, "SPXQ")])
    with pytest.raises(AmbiguousOptionError) as raised:
        client.get_chains("SPX")
    error = raised.value

    rebuilt = round_trip(error)

    assert isinstance(rebuilt, AmbiguousOptionError)
    assert rebuilt.args == error.args
    assert rebuilt.candidate_ids == (CHAIN_A, CHAIN_B)
    assert rebuilt.candidate_symbols == ("SPXW", "SPXQ")
    assert rebuilt.expiration_date is None
