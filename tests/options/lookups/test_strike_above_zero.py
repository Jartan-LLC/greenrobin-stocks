"""Every option read taking a strike refuses one at or below zero before anything is sent.

The reads check their strike through ``check_contract`` or ``check_filters``; the option
orders keep their own strike rule, so they are not called here.
"""

from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock
from tests.docstring_raises import entries

pytestmark = pytest.mark.unit

DATE = "2026-12-18"

# Each read's symbol argument first, then the other arguments of a valid call but the strike.
READS: dict[str, tuple[str, dict[str, Any]]] = {
    "find_tradable_options": ("AAPL", {}),
    "get_option_instrument_data": (
        "AAPL",
        {"expiration_date": DATE, "option_type": "call"},
    ),
    "get_option_market_data": ("AAPL", {"expiration_date": DATE, "option_type": "call"}),
    "get_option_historicals": ("AAPL", {"expiration_date": DATE, "option_type": "call"}),
    "find_options_by_strike": ("AAPL", {}),
    "find_options_by_expiration_and_strike": ("AAPL", {"expiration_date": DATE}),
    "find_options_by_specific_profitability": ("AAPL", {}),
}


@pytest.mark.parametrize(
    "strike", [0, "-5", Decimal(0)], ids=["int-zero", "str-minus-5", "decimal-zero"]
)
@pytest.mark.parametrize("method", READS)
def test_a_strike_at_or_below_zero_is_refused_before_any_request(
    client: Client, http: HttpMock, method: str, strike: object
):
    symbol, others = READS[method]

    with pytest.raises(ValueError, match=rf"^{method}\(\): strike_price must be greater than zero"):
        getattr(client, method)(symbol, strike_price=strike, **others)

    assert http.calls == []


@pytest.mark.parametrize("method", READS)
def test_each_reads_value_error_entry_names_the_strike(method: str):
    assert "strike_price" in entries(getattr(Client, method))["ValueError"]
