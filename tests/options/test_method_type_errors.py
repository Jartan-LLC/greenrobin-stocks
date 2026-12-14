"""The options ``TypeError`` messages name the public method called, on both clients.

An ``option_type`` that isn't a ``str``, and ``None`` for a filter a finder requires, each
raise ``TypeError`` before any request; the message leads with the method, as
``name(): ``, then names the argument.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

DATE = "2026-01-02"
STRIKE = "122.5555"

# Each public method that checks an option type, with its call giving option_type=5.
OPTION_TYPE_CALLS: dict[str, tuple[tuple[Any, ...], dict[str, Any]]] = {
    "find_tradable_options": (("AAPL",), {"option_type": 5}),
    "get_option_instrument_data": (("AAPL", DATE, STRIKE, 5), {}),
    "get_option_market_data": (("AAPL", DATE, STRIKE, 5), {}),
    "get_option_historicals": (("AAPL", DATE, STRIKE, 5), {}),
    "find_options_by_expiration": (("AAPL", DATE), {"option_type": 5}),
    "find_options_by_strike": (("AAPL", STRIKE), {"option_type": 5}),
    "find_options_by_expiration_and_strike": (("AAPL", DATE, STRIKE), {"option_type": 5}),
    "find_options_by_specific_profitability": (("AAPL",), {"option_type": 5}),
}

# Each finder's required filter left None, as (method, arguments, the argument named).
NONE_CALLS: list[Any] = [
    pytest.param("find_options_by_expiration", (None,), "expiration_date", id="by-expiration"),
    pytest.param("find_options_by_strike", (None,), "strike_price", id="by-strike"),
    pytest.param(
        "find_options_by_expiration_and_strike",
        (None, STRIKE),
        "expiration_date",
        id="by-expiration-and-strike-date",
    ),
    pytest.param(
        "find_options_by_expiration_and_strike",
        (DATE, None),
        "strike_price",
        id="by-expiration-and-strike-strike",
    ),
]


@pytest.mark.parametrize("method", OPTION_TYPE_CALLS)
def test_an_option_type_other_than_a_str_names_the_method(
    client: Client, http: HttpMock, method: str
):
    args, kwargs = OPTION_TYPE_CALLS[method]

    with pytest.raises(TypeError, match=rf"^{method}\(\): option_type must be a str\b.*not int$"):
        getattr(client, method)(*args, **kwargs)

    assert http.calls == []


@pytest.mark.parametrize(("method", "args", "argument"), NONE_CALLS)
def test_a_required_filter_left_none_names_the_method(
    client: Client, http: HttpMock, method: str, args: tuple[Any, ...], argument: str
):
    with pytest.raises(TypeError, match=rf"^{method}\(\): {argument} is required, not None$"):
        getattr(client, method)("AAPL", *args)

    assert http.calls == []
