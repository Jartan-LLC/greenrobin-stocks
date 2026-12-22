"""Index spread refusals: ambiguity across chains, the net price, and the spread leg rules.

On both clients: a contract leg two chains of SPX list raises ``AmbiguousOptionError``; a
net price off the multi-leg tick of a chain the legs sit on is refused after the chain reads,
before the account read and the POST, at any price; every spread refusal family, one
representative case each, holds on ``"SPX"`` and sends nothing, the ``indexes/`` read
included.
"""

from typing import Any

import pytest

from greenrobin_stocks import AmbiguousOptionError, Client
from tests.conftest import HttpMock
from tests.option_orders.index.payloads import (
    LEG_0,
    LEG_1,
    LISTING,
    SPX_SPREAD_BODY_LEGS,
    SPX_SPREAD_CHAIN_READS,
    SPX_SPREAD_LOOKUPS,
    SPXW_CALL,
    account_reads,
    answer_placement,
    answer_spx_contract_legs,
    answer_two_chains,
    contract_leg,
    exactly,
    id_leg,
    order_post,
    order_posts,
    requests,
    spread_body,
    spx_contract_legs,
    two_chain_lookup,
)

pytestmark = pytest.mark.unit


def test_a_contract_leg_two_chains_list_raises_ambiguous_with_no_order(
    client: Client, http: HttpMock
):
    answer_two_chains(http, LEG_0, in_spx=True, in_spxw=True)

    with pytest.raises(AmbiguousOptionError):
        client.order_option_spread("SPX", 2, "debit", "0.35", spread=spx_contract_legs())

    assert requests(http) == two_chain_lookup(LEG_0)
    assert account_reads(http) == []
    assert order_posts(http) == []


def test_a_net_price_off_the_chains_multileg_tick_is_refused_after_the_chain_reads(
    client: Client, http: HttpMock
):
    answer_spx_contract_legs(http)
    answer_placement(http)

    with pytest.raises(
        ValueError,
        match=exactly("price is 0.37, not a multiple of the chain's multi-leg tick 0.05"),
    ):
        client.order_option_spread("SPX", 2, "debit", "0.37", spread=spx_contract_legs())

    assert requests(http) == [*SPX_SPREAD_LOOKUPS, *SPX_SPREAD_CHAIN_READS]


def test_a_net_price_on_the_chains_multileg_tick_is_sent(client: Client, http: HttpMock):
    answer_spx_contract_legs(http)
    answer_placement(http)

    client.order_option_spread("SPX", 2, "debit", "0.35", spread=spx_contract_legs())

    assert requests(http) == [
        *SPX_SPREAD_LOOKUPS,
        *SPX_SPREAD_CHAIN_READS,
        LISTING,
        order_post(spread_body(SPX_SPREAD_BODY_LEGS, price="0.35")),
    ]


REFUSALS: list[Any] = [
    pytest.param({"price": "0.355"}, ValueError, "whole number of cents", id="net-price"),
    pytest.param(
        {"spread": [{**contract_leg(LEG_0), "expirationDate": "2026-01-02"}, contract_leg(LEG_1)]},
        ValueError,
        "renamed 'expiration_date'",
        id="camel-case-key",
    ),
    pytest.param({"spread": [contract_leg(LEG_0)]}, ValueError, "at least two legs", id="one-leg"),
    pytest.param(
        {"spread": [contract_leg(LEG_0), contract_leg(LEG_0, "sell")]},
        ValueError,
        "name the same option",
        id="repeated",
    ),
    pytest.param(
        {"spread": [{**id_leg(SPXW_CALL), "strike": "6000"}, contract_leg(LEG_1)]},
        ValueError,
        "not both",
        id="both-forms",
    ),
    pytest.param(
        {"spread": [{"effect": "open", "action": "buy", "ratio_quantity": 1}, contract_leg(LEG_1)]},
        ValueError,
        "must give option_id or its contract",
        id="neither-form",
    ),
    pytest.param({"quantity": 0}, ValueError, "quantity", id="quantity"),
]


def call(client: Client, name: str, **changes: Any) -> None:
    arguments: dict[str, Any] = {
        "quantity": 2,
        "price": "0.35",
        "spread": spx_contract_legs(),
        **changes,
    }
    if name == "order_option_spread":
        arguments.setdefault("direction", "debit")
    getattr(client, name)("SPX", **arguments)


@pytest.mark.parametrize("name", ["order_option_spread", "order_option_credit_spread"])
@pytest.mark.parametrize(("changes", "error", "text"), REFUSALS)
def test_each_refusal_family_on_an_index_sends_nothing(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    name: str,
    changes: dict[str, Any],
    error: type[Exception],
    text: str,
):
    with pytest.raises(error, match=text):
        call(client, name, **changes)

    assert http.calls == []


def test_a_direction_outside_its_values_on_an_index_sends_nothing(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match="direction"):
        call(client, "order_option_spread", direction="both")

    assert http.calls == []
