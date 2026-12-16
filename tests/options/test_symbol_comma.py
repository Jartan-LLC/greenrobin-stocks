"""Every option method that takes a symbol refuses one holding a comma, and says so.

A symbol holding a comma, given alone or inside a list of tickers, raises ``ValueError``
before any request, and the method's ``ValueError`` entry, on both clients, names the case.
Each case's expected message comes from the symbol rule given the same value, so the test
holds the refusal, not the rule's wording.
"""

import re
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._market_data import normalize_symbol, normalize_symbols
from greenrobin_stocks._options import chain_for_symbol
from tests.conftest import HttpMock
from tests.docstring_raises import entries

pytestmark = pytest.mark.unit

COMMA = "A,B"
CONTRACT = {"expiration_date": "2026-01-02", "strike_price": "122.5555", "option_type": "call"}

# Each method's valid call, its symbol argument first.
CALLS: dict[str, dict[str, Any]] = {
    "get_chains": {"symbol": "AAPL"},
    "find_tradable_options": {"symbol": "AAPL"},
    "get_option_instrument_data": {"symbol": "AAPL", **CONTRACT},
    "get_option_historicals": {"symbol": "AAPL", **CONTRACT},
    "get_option_market_data": {"input_symbols": "AAPL", **CONTRACT},
    "find_options_by_expiration": {
        "input_symbols": "AAPL",
        "expiration_date": CONTRACT["expiration_date"],
    },
    "find_options_by_strike": {"input_symbols": "AAPL", "strike_price": CONTRACT["strike_price"]},
    "find_options_by_expiration_and_strike": {
        "input_symbols": "AAPL",
        "expiration_date": CONTRACT["expiration_date"],
        "strike_price": CONTRACT["strike_price"],
    },
    "find_options_by_specific_profitability": {"input_symbols": "AAPL"},
}
TAKES_A_LIST = tuple(method for method in CALLS if "input_symbols" in CALLS[method])


def _refusal(symbols: object, *, many: bool) -> ValueError:
    try:
        normalize_symbols(symbols) if many else normalize_symbol(symbols)
    except ValueError as error:
        return error
    raise AssertionError("the symbol rule accepted the value")


def _cases() -> list[Any]:
    cases = [pytest.param(method, COMMA, id=f"{method}-symbol") for method in CALLS]
    cases += [
        pytest.param(method, ["AAPL", COMMA], id=f"{method}-in-a-list") for method in TAKES_A_LIST
    ]
    return cases


@pytest.mark.parametrize(("method", "symbols"), _cases())
def test_a_symbol_holding_a_comma_is_refused_before_sending(
    client: Client, http: HttpMock, method: str, symbols: object
):
    arguments = dict(CALLS[method])
    name = next(iter(arguments))
    arguments.pop(name)
    expected = _refusal(symbols, many=method in TAKES_A_LIST)

    with pytest.raises(ValueError, match=re.escape(str(expected))):
        getattr(client, method)(symbols, **arguments)
    assert http.calls == []


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize("method", CALLS)
def test_each_methods_value_error_entry_names_the_comma(cls: type[Client], method: str):
    assert "comma" in entries(getattr(cls, method))["ValueError"]


def test_the_chain_routines_value_error_entry_names_the_comma():
    assert "comma" in entries(chain_for_symbol)["ValueError"]
