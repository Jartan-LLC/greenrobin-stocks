"""A strike at or below zero is refused before any request, on both clients.

Single legs by contract name ``strike``; a spread's contract leg names ``spread[i].strike``.
Without the refusal, the order would send the option lookup's reads first.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client, OptionNotFoundError
from tests.conftest import HttpMock
from tests.option_orders.placement.support import (
    CALL_BY_NAME,
    CONTRACT_METHODS,
    CONTRACT_QUERY,
    INSTRUMENTS,
    OPTION_INSTRUMENTS,
    exactly,
    instrument_page,
    requests,
)
from tests.option_orders.spreads.support import METHODS, Call, contract_leg

pytestmark = pytest.mark.unit

STRIKES = ["0", "-5"]


@pytest.mark.parametrize("name", CONTRACT_METHODS)
@pytest.mark.parametrize("strike", STRIKES)
def test_a_single_legs_strike_at_or_below_zero_is_refused_with_no_request(
    client: Client, http: HttpMock, name: str, strike: str
):
    _, leading, keywords = CALL_BY_NAME[name]

    with pytest.raises(
        ValueError, match=exactly(f"strike must be greater than zero, not {strike}")
    ) as raised:
        getattr(client, name)(*leading, **{**keywords, "strike": strike})

    assert type(raised.value) is ValueError
    assert http.calls == []


@pytest.mark.parametrize("call", METHODS, ids=[name for name, _, _ in METHODS])
@pytest.mark.parametrize("strike", STRIKES)
@pytest.mark.parametrize("position", [0, 1])
def test_a_spread_contract_legs_strike_at_or_below_zero_is_refused_with_no_request(
    client: Client, http: HttpMock, call: Call, strike: str, position: int
):
    name, leading, keywords = call
    legs = [contract_leg(), contract_leg("127.5", action="sell")]
    legs[position] = contract_leg(strike, action=legs[position]["action"])
    spread: Any = legs

    with pytest.raises(
        ValueError,
        match=exactly(f"spread[{position}].strike must be greater than zero, not {strike}"),
    ) as raised:
        getattr(client, name)(*leading, spread=spread, **keywords)

    assert type(raised.value) is ValueError
    assert http.calls == []


def test_the_smallest_positive_strike_passes_the_check_and_reaches_the_lookup(
    client: Client, http: HttpMock
):
    name, leading, keywords = CALL_BY_NAME["order_buy_option_limit"]
    http.get(INSTRUMENTS, query={"symbol": "AAPL"}, json=instrument_page())
    query = {**CONTRACT_QUERY, "strike_price": "0.01"}
    http.get(OPTION_INSTRUMENTS, query=query, json={"next": None, "previous": None, "results": []})

    with pytest.raises(OptionNotFoundError):
        getattr(client, name)(*leading, **{**keywords, "strike": "0.01"})

    assert requests(http) == [
        ("GET", INSTRUMENTS, {"symbol": "AAPL"}, None),
        ("GET", OPTION_INSTRUMENTS, query, None),
    ]
