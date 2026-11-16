"""Option searches when a lookup fails: the exception they raise today.

Issue #6 changes how a failed request reports, and these tests change with it.
"""

from collections.abc import Callable
from typing import Any

import pytest
import responses
from responses import matchers

import greenrobin_stocks as rh
from greenrobin_stocks import options
from tests.conftest import API, CHAIN_ID, EXPIRATION, OPTION_ID, SYMBOL

pytestmark = pytest.mark.unit


@pytest.fixture
def no_chain(http: responses.RequestsMock) -> None:
    """No instrument for ``SYMBOL``, so it has no option chain."""
    http.get(
        f"{API}/instruments/",
        match=[matchers.query_param_matcher({"symbol": SYMBOL})],
        json={"results": []},
    )


@pytest.mark.parametrize(
    ("call", "error"),
    [
        (lambda: rh.find_options_by_expiration(SYMBOL, EXPIRATION), AttributeError),
        (lambda: rh.find_options_by_strike(SYMBOL, "200"), TypeError),
        (
            lambda: rh.find_options_by_expiration_and_strike(SYMBOL, EXPIRATION, "200"),
            AttributeError,
        ),
        (
            lambda: rh.find_options_by_specific_profitability(SYMBOL, expiration_date=EXPIRATION),
            AttributeError,
        ),
        (lambda: rh.find_options_by_specific_profitability(SYMBOL), TypeError),
    ],
    ids=[
        "find_options_by_expiration",
        "find_options_by_strike",
        "find_options_by_expiration_and_strike",
        "find_options_by_specific_profitability_with_a_date",
        "find_options_by_specific_profitability_without_a_date",
    ],
)
def test_option_search_raises_when_the_stock_has_no_chain(
    call: Callable[[], Any], error: type[Exception], logged_in: None, no_chain: None
):
    with pytest.raises(error):
        call()


def test_profitability_search_raises_type_error_when_an_option_instrument_request_fails(
    http: responses.RequestsMock, logged_in: None, stock_api: None
):
    http.get(
        f"{API}/options/instruments/",
        json={"results": [{"id": OPTION_ID, "expiration_date": EXPIRATION}], "next": None},
    )
    http.get(f"{API}/options/instruments/{OPTION_ID}/", status=503)

    with pytest.raises(TypeError):
        rh.find_options_by_specific_profitability(SYMBOL)


def test_id_for_chain(http: responses.RequestsMock, stock_api: None):
    assert options.id_for_chain("aapl") == CHAIN_ID


def test_id_for_chain_of_an_unknown_symbol_is_none(http: responses.RequestsMock):
    http.get(f"{API}/instruments/", json={"results": []})

    assert options.id_for_chain("NOPE") is None


def test_id_for_group(http: responses.RequestsMock, stock_api: None):
    http.get(
        f"{API}/options/chains/{CHAIN_ID}/", json={"underlying_instruments": [{"id": "GROUP1"}]}
    )

    assert options.id_for_group(SYMBOL) == "GROUP1"


def test_id_for_group_raises_type_error_when_the_chain_request_fails(
    http: responses.RequestsMock, stock_api: None
):
    http.get(f"{API}/options/chains/{CHAIN_ID}/", status=404)

    with pytest.raises(TypeError):
        options.id_for_group(SYMBOL)


def test_id_for_option(http: responses.RequestsMock, option_api: None):
    assert options.id_for_option("aapl", EXPIRATION, "200", "call") == OPTION_ID


def test_id_for_option_with_no_match_on_the_date_is_none(
    http: responses.RequestsMock, stock_api: None
):
    http.get(
        f"{API}/options/instruments/",
        json={"results": [{"id": OPTION_ID, "expiration_date": "2027-01-15"}], "next": None},
    )

    assert options.id_for_option("aapl", EXPIRATION, "200", "call") is None


def test_id_for_option_raises_type_error_when_the_instruments_request_fails(
    http: responses.RequestsMock, stock_api: None
):
    http.get(f"{API}/options/instruments/", status=404)

    with pytest.raises(TypeError):
        options.id_for_option("aapl", EXPIRATION, "200", "call")
