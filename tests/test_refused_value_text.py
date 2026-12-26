"""A refused value a message shows is written by ``str``'s own ``__repr__``.

A ``str`` subclass with its own ``__repr__`` can't change the message or raise in place of
the ``ValueError``. The futures symbol's case is in ``tests/futures/test_futures_contracts.py``.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._options import index_chain_ids
from tests.conftest import SYMBOL, HttpMock
from tests.harness import run_routine
from tests.support import ReprRaises

pytestmark = pytest.mark.unit

Call = Callable[[Any, object], object]
CASES: list[tuple[str, Call, str, str]] = [
    (
        "market",
        lambda c, v: c.get_market_hours(v, "2026-01-02"),
        "XN/AS",
        "market must hold only ASCII letters and digits, not 'XN/AS'",
    ),
    (
        "price_type",
        lambda c, v: c.get_latest_price(SYMBOL, price_type=v),
        "last_price",
        "price_type must be 'ask_price', 'bid_price' or None, not 'last_price'",
    ),
    (
        "option_type",
        lambda c, v: c.find_tradable_options(SYMBOL, option_type=v),
        "both",
        "find_tradable_options(): option_type must be 'call' or 'put', not 'both'",
    ),
    (
        "index-symbol",
        lambda c, v: run_routine(c, index_chain_ids(c._state, v)),  # pyright: ignore[reportArgumentType]
        "AAPL",
        "symbol must be one of 'SPX', 'NDX', 'VIX', 'RUT', 'XSP', not 'AAPL'",
    ),
    (
        "type_profit",
        lambda c, v: c.find_options_by_specific_profitability(SYMBOL, type_profit=v),
        "chance",
        "find_options_by_specific_profitability(): type_profit must be "
        "'chance_of_profit_short' or 'chance_of_profit_long', not 'chance'",
    ),
]


@pytest.mark.parametrize(
    ("case_id", "call", "value", "message"), CASES, ids=[case[0] for case in CASES]
)
def test_a_refused_value_is_shown_by_its_text_not_its_own_repr(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client, http: HttpMock, case_id: str, call: Call, value: str, message: str
):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        call(client, ReprRaises(value))

    assert str(raised.value) == message, case_id
    assert http.calls == []
