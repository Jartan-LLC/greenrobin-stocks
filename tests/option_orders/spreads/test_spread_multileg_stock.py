"""A stock spread's net price is held to its chain's multi-leg tick at every price, on both clients.

Through each spread method, on the base AAPL spread by contract. After the legs' lookups the
chain is read (the instrument again, then ``options/chains/<id>/``), and a net price off its
``min_ticks_multileg`` tick (the captured chain's 0.05) is refused there, before the account read
and the POST; both are answered, so only the rule keeps them unsent. Below 3.00 too the chain's
tick holds, not the legs': on a chain ticking in cents, 1.03 is sent though the legs' captured
``min_ticks`` give 0.05 there.
"""

from typing import Any

import pytest

from tests.conftest import HttpMock
from tests.option_orders.index.payloads import requests
from tests.option_orders.spreads.support import (
    CHAIN_ID,
    CHAIN_READS,
    CHAIN_URL,
    CONTRACT_LOOKUPS,
    LISTING,
    METHOD_NAMES,
    answer_spread,
    chain_record,
    contract_legs,
    exactly,
    expected_body,
    order_post,
)

pytestmark = pytest.mark.unit

CENTS = {"above_tick": "0.01", "below_tick": "0.01", "cutoff_price": "0.00"}


def place(client: Any, name: str, price: str) -> Any:
    """Place the base spread, buy the captured call and sell the second, by ``name``."""
    legs = contract_legs()
    if name == "order_option_spread":
        return client.order_option_spread("aapl", 2, "debit", price, spread=legs)
    return getattr(client, name)("aapl", 2, price, spread=legs)


def answer(http: HttpMock, **changes: Any) -> None:
    """Answer the base spread, its chain record's fields set to ``changes`` if given."""
    if changes:
        chain = chain_record()
        chain.update(changes)
        http.get(CHAIN_URL, query={}, json=chain)
    answer_spread(http)


def sent(name: str, price: str) -> list[Any]:
    direction = "credit" if name == "order_option_credit_spread" else "debit"
    body = expected_body(direction=direction, price=price)
    return [*CONTRACT_LOOKUPS, *CHAIN_READS, LISTING, order_post(body)]


@pytest.mark.parametrize("price", ["3.03", "1.03"])
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_a_stock_spread_off_the_chains_multileg_tick_is_refused_after_the_chain_reads(
    client: Any, http: HttpMock, name: str, price: str
):
    answer(http)

    with pytest.raises(
        ValueError,
        match=exactly(f"price is {price}, not a multiple of the chain's multi-leg tick 0.05"),
    ):
        place(client, name, price)

    assert requests(http) == [*CONTRACT_LOOKUPS, *CHAIN_READS]


@pytest.mark.parametrize("price", ["3.00", "3.05", "2.95"])
@pytest.mark.parametrize("name", METHOD_NAMES)
def test_a_stock_spread_on_the_chains_multileg_tick_is_sent_after_the_chain_reads(
    client: Any, http: HttpMock, name: str, price: str
):
    answer(http)

    place(client, name, price)

    assert requests(http) == sent(name, price)


@pytest.mark.parametrize("name", METHOD_NAMES)
def test_a_stock_spread_below_3_on_the_multileg_tick_and_off_the_legs_tick_is_sent(
    client: Any, http: HttpMock, name: str
):
    # GIVEN legs whose captured ticks give 0.05 at 1.03, on a chain whose multi-leg tick is a cent
    answer(http, min_ticks_multileg=CENTS)

    place(client, name, "1.03")

    assert requests(http) == sent(name, "1.03")


@pytest.mark.parametrize("name", METHOD_NAMES)
def test_a_chain_id_in_another_letter_case_still_holds_the_net_price_to_its_multileg_tick(
    client: Any, http: HttpMock, name: str
):
    # GIVEN the chain read answering with the legs' ``chain_id`` upper-cased
    upper = CHAIN_ID.upper()
    assert upper != CHAIN_ID
    answer(http, id=upper)

    with pytest.raises(
        ValueError,
        match=exactly("price is 3.03, not a multiple of the chain's multi-leg tick 0.05"),
    ):
        place(client, name, "3.03")

    assert requests(http) == [*CONTRACT_LOOKUPS, *CHAIN_READS]
