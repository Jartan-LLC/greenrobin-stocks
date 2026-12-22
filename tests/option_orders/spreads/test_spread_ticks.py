"""A spread's net price is held to its chains' multi-leg tick at every price, on both clients.

Through each spread method, with SPX legs named by id. Below 3.00 as at or above it, the net price
is held to the ``min_ticks_multileg`` tick of each chain the legs sit on, read after the
leg-underlying check: SPX's record again, then each chain it lists. The legs' own ``min_ticks``
don't hold. A net price off a used chain's tick is refused after those reads, before the account
read and the POST; both are answered, so only the rule keeps them unsent. A chain whose
``min_ticks_multileg`` gives no tick is left out, and with none giving one whole cents is the
whole rule. A chain the index lists but no leg sits on is read and not used.
"""

from dataclasses import replace
from typing import Any

import pytest

from tests.conftest import HttpMock
from tests.option_orders.index.payloads import (
    LISTING,
    OPTION_CHAINS,
    SPREAD_METHODS,
    SPX_CHAIN,
    SPXW_CHAIN,
    TICKS_A,
    TICKS_B,
    XSP_CHAIN,
    Option,
    answer_by_id,
    answer_index,
    answer_placement,
    by_id_read,
    by_id_record,
    chain_page,
    chain_read,
    exactly,
    id_leg,
    index_read,
    order_post,
    requests,
    spread_body,
)

pytestmark = pytest.mark.unit

# SPX's recorded schedule (0.05 below 3.00, 0.10 at or above) on two SPXW options, and two legs
# ticking in cents below 3.00.
SPX_BUY = Option("SPXW call 6100, SPX ticks", SPXW_CHAIN, "SPXW", "6100", ticks=TICKS_A)
SPX_SELL = Option("SPXW call 6150, SPX ticks", SPXW_CHAIN, "SPXW", "6150", ticks=TICKS_A)
CENT_LEG = Option("SPXW call 6200, cent ticks", SPXW_CHAIN, "SPXW", "6200", ticks=TICKS_B)
CENT_LEG_2 = Option("SPXW call 6250, cent ticks", SPXW_CHAIN, "SPXW", "6250", ticks=TICKS_B)
# An option on SPX's own chain, and one on a chain SPX doesn't list.
SPX_OWN = Option("SPX call 6150, SPX chain", SPX_CHAIN, "SPX", "6150", ticks=TICKS_A)
XSP_LEG = Option("XSP call 630, not SPX's", XSP_CHAIN, "XSP", "630", ticks=TICKS_A)

# The multi-leg schedules: the captured chain's five cents, a ten-cent one at or above 3.00,
# ten cents throughout, and a cent throughout.
FIVE_CENTS = {"above_tick": "0.05", "below_tick": "0.05", "cutoff_price": "0.00"}
TEN_CENTS_ABOVE = {"above_tick": "0.10", "below_tick": "0.05", "cutoff_price": "3.00"}
TEN_CENTS = {"above_tick": "0.10", "below_tick": "0.10", "cutoff_price": "0.00"}
CENTS = {"above_tick": "0.01", "below_tick": "0.01", "cutoff_price": "0.00"}

# Each form of a chain's ``min_ticks_multileg`` that gives no tick, below 3.00 or at or above it.
NO_TICK: dict[str, Any] = {
    "null": None,
    "fields null": {"above_tick": None, "below_tick": None, "cutoff_price": None},
    "zero": {"above_tick": "0.00", "below_tick": "0.00", "cutoff_price": "3.00"},
    "negative": {"above_tick": "-0.05", "below_tick": "-0.05", "cutoff_price": "3.00"},
    "no cutoff, unequal": {"above_tick": "0.10", "below_tick": "0.05", "cutoff_price": None},
}
REMOVED = "removed"

# A chain SPX lists: (id, symbol, its ``min_ticks_multileg`` or REMOVED).
Chain = tuple[str, str, Any]
SPXW_ONLY: list[Chain] = [(SPXW_CHAIN, "SPXW", FIVE_CENTS)]
SPX_AND_SPXW: list[Chain] = [(SPX_CHAIN, "SPX", TEN_CENTS_ABOVE), (SPXW_CHAIN, "SPXW", FIVE_CENTS)]


def multileg_refusal(price: str, tick: str) -> str:
    return exactly(f"price is {price}, not a multiple of the chain's multi-leg tick {tick}")


def place(client: Any, name: str, price: str, legs: list[Option]) -> Any:
    """Place an SPX spread by ``name`` at ``price``: buy the first leg, sell the others, by id."""
    spread = [id_leg(legs[0]), *(id_leg(leg, "sell") for leg in legs[1:])]
    if name == "order_option_spread":
        return client.order_option_spread("SPX", 2, "debit", price, spread=spread)
    return getattr(client, name)("SPX", 2, price, spread=spread)


def answer(
    http: HttpMock,
    legs: list[Option],
    ticks: dict[str, Any] | None = None,
    chains: list[Chain] = SPXW_ONLY,
) -> None:
    """Answer each leg's by-id read, SPX's index record, its chains, the listing and the POST.

    ``ticks`` maps a leg's name to the ``min_ticks`` its record holds instead of its own, or to
    :data:`REMOVED` for a record without the field. SPX lists ``chains``, each read answered
    with its ``min_ticks_multileg``.
    """
    for leg in legs:
        record = by_id_record(leg)
        changed = (ticks or {}).get(leg.name, record["min_ticks"])
        if changed == REMOVED:
            del record["min_ticks"]
        else:
            record["min_ticks"] = changed
        answer_by_id(http, leg, json=record)
    answer_index(http, "SPX", [chain_id for chain_id, _, _ in chains])
    for chain_id, symbol, multileg in chains:
        chain = chain_page(chain_id, symbol)
        if multileg == REMOVED:
            del chain["results"][0]["min_ticks_multileg"]
        else:
            chain["results"][0]["min_ticks_multileg"] = multileg
        http.get(OPTION_CHAINS, query={"ids": chain_id}, json=chain)
    answer_placement(http)


def reads(legs: list[Option]) -> list[Any]:
    return [by_id_read(leg) for leg in legs]


def chain_reads(*chain_ids: str) -> list[Any]:
    """The multi-leg step's reads: SPX's record, then each chain it lists."""
    return [index_read("SPX"), *(chain_read(chain_id) for chain_id in chain_ids)]


def sent(name: str, price: str, legs: list[Option], chains: list[Any] | None = None) -> list[Any]:
    """The requests of a spread that is sent: the reads, the index record, ``chains``, the
    listing and the POST."""
    direction = "credit" if name == "order_option_credit_spread" else "debit"
    sides = [("buy", legs[0]), *(("sell", leg) for leg in legs[1:])]
    body = spread_body(sides, direction=direction, price=price)
    return [*reads(legs), index_read("SPX"), *(chains or []), LISTING, order_post(body)]


# Below 3.00: the chains' multi-leg tick, not the legs'


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_below_3_a_net_price_on_the_multileg_tick_and_off_the_legs_tick_is_sent(
    client: Any, http: HttpMock, name: str
):
    # GIVEN legs ticking in 0.05 below 3.00 on SPXW, whose multi-leg tick is a cent, a shape
    # Robinhood accepted
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs, chains=[(SPXW_CHAIN, "SPXW", CENTS)])

    place(client, name, "1.03", legs)

    assert requests(http) == sent(name, "1.03", legs, chain_reads(SPXW_CHAIN))


@pytest.mark.parametrize("price", ["1.03", "2.97"])
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_below_3_a_net_price_off_the_multileg_tick_is_refused_after_the_chain_reads(
    client: Any, http: HttpMock, name: str, price: str
):
    # GIVEN legs ticking in cents below 3.00, on a chain whose multi-leg tick is 0.05
    legs = [CENT_LEG, CENT_LEG_2]
    answer(http, legs)

    with pytest.raises(ValueError, match=multileg_refusal(price, "0.05")):
        place(client, name, price, legs)

    assert requests(http) == [*reads(legs), index_read("SPX"), *chain_reads(SPXW_CHAIN)]


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_below_3_an_spx_spread_on_the_multileg_tick_is_sent_after_the_chain_reads(
    client: Any, http: HttpMock, name: str
):
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs)

    place(client, name, "1.05", legs)

    assert requests(http) == sent(name, "1.05", legs, chain_reads(SPXW_CHAIN))


@pytest.mark.parametrize("form", [*NO_TICK, REMOVED])
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_below_3_with_no_multileg_tick_a_whole_cents_net_price_off_the_legs_tick_is_sent(
    client: Any, http: HttpMock, name: str, form: str
):
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs, chains=[(SPXW_CHAIN, "SPXW", NO_TICK.get(form, REMOVED))])

    place(client, name, "1.03", legs)

    assert requests(http) == sent(name, "1.03", legs, chain_reads(SPXW_CHAIN))


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_below_3_legs_all_on_spxw_are_held_to_spxws_multileg_tick_alone(
    client: Any, http: HttpMock, name: str
):
    # GIVEN SPX's own chain ticking in 0.10, which no leg sits on, and SPXW's in cents
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs, chains=[(SPX_CHAIN, "SPX", TEN_CENTS), (SPXW_CHAIN, "SPXW", CENTS)])

    place(client, name, "1.03", legs)

    assert requests(http) == sent(name, "1.03", legs, chain_reads(SPX_CHAIN, SPXW_CHAIN))


BELOW_TWO_CHAINS: list[Chain] = [(SPX_CHAIN, "SPX", TEN_CENTS), (SPXW_CHAIN, "SPXW", FIVE_CENTS)]


@pytest.mark.parametrize(
    "legs", [[SPX_OWN, SPX_SELL], [SPX_SELL, SPX_OWN]], ids=["spx-first", "spxw-first"]
)
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_below_3_legs_on_two_chains_are_refused_off_the_coarser_multileg_tick(
    client: Any, http: HttpMock, name: str, legs: list[Option]
):
    answer(http, legs, chains=BELOW_TWO_CHAINS)

    with pytest.raises(ValueError, match=multileg_refusal("1.05", "0.10")):
        place(client, name, "1.05", legs)

    assert requests(http) == [
        *reads(legs),
        index_read("SPX"),
        *chain_reads(SPX_CHAIN, SPXW_CHAIN),
    ]


@pytest.mark.parametrize(
    "legs", [[SPX_OWN, SPX_SELL], [SPX_SELL, SPX_OWN]], ids=["spx-first", "spxw-first"]
)
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_below_3_legs_on_two_chains_are_sent_on_each_chains_multileg_tick(
    client: Any, http: HttpMock, name: str, legs: list[Option]
):
    answer(http, legs, chains=BELOW_TWO_CHAINS)

    place(client, name, "1.10", legs)

    assert requests(http) == sent(name, "1.10", legs, chain_reads(SPX_CHAIN, SPXW_CHAIN))


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_below_3_a_leg_off_the_indexs_chains_is_refused_before_any_chain_read(
    client: Any, http: HttpMock, name: str
):
    legs = [SPX_BUY, XSP_LEG]
    answer(http, legs)

    with pytest.raises(
        ValueError,
        match=exactly("spread[1] names an option of 'XSP', which is not on a chain 'SPX' lists"),
    ):
        place(client, name, "1.05", legs)

    assert requests(http) == [*reads(legs), index_read("SPX")]


@pytest.mark.parametrize("listed_as", ["upper", "lower"])
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_a_listed_chain_id_in_another_letter_case_still_holds_the_legs_to_its_multileg_tick(
    client: Any, http: HttpMock, name: str, listed_as: str
):
    # GIVEN SPX listing SPXW's chain id in a letter case the legs' ``chain_id`` doesn't use
    upper = SPXW_CHAIN.upper()
    assert upper != SPXW_CHAIN
    listed = upper if listed_as == "upper" else SPXW_CHAIN
    legs = [SPX_BUY, SPX_SELL]
    if listed_as == "lower":
        legs = [replace(leg, chain_id=upper) for leg in legs]
    answer(http, legs, chains=[(listed, "SPXW", FIVE_CENTS)])

    with pytest.raises(ValueError, match=multileg_refusal("1.03", "0.05")):
        place(client, name, "1.03", legs)

    assert requests(http) == [*reads(legs), index_read("SPX"), *chain_reads(listed)]


# At or above 3.00: the chain's multi-leg tick


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_an_spx_spread_at_3_03_off_the_chains_multileg_tick_is_refused_after_the_chain_reads(
    client: Any, http: HttpMock, name: str
):
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs)

    with pytest.raises(ValueError, match=multileg_refusal("3.03", "0.05")):
        place(client, name, "3.03", legs)

    assert requests(http) == [*reads(legs), index_read("SPX"), *chain_reads(SPXW_CHAIN)]


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_an_spx_spread_at_3_05_off_the_legs_above_tick_is_sent_on_the_multileg_tick(
    client: Any, http: HttpMock, name: str
):
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs)

    place(client, name, "3.05", legs)

    assert requests(http) == sent(name, "3.05", legs, chain_reads(SPXW_CHAIN))


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_an_spx_spread_at_3_00_is_held_to_the_multileg_tick_and_sent(
    client: Any, http: HttpMock, name: str
):
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs, chains=[(SPXW_CHAIN, "SPXW", TEN_CENTS_ABOVE)])

    place(client, name, "3.00", legs)

    assert requests(http) == sent(name, "3.00", legs, chain_reads(SPXW_CHAIN))


@pytest.mark.parametrize("form", [*NO_TICK, REMOVED])
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_with_no_multileg_tick_a_whole_cents_net_price_at_3_03_is_sent(
    client: Any, http: HttpMock, name: str, form: str
):
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs, chains=[(SPXW_CHAIN, "SPXW", NO_TICK.get(form, REMOVED))])

    place(client, name, "3.03", legs)

    assert requests(http) == sent(name, "3.03", legs, chain_reads(SPXW_CHAIN))


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_legs_all_on_spxw_are_held_to_spxws_multileg_tick_alone(
    client: Any, http: HttpMock, name: str
):
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs, chains=SPX_AND_SPXW)

    place(client, name, "3.05", legs)

    assert requests(http) == sent(name, "3.05", legs, chain_reads(SPX_CHAIN, SPXW_CHAIN))


@pytest.mark.parametrize(
    "legs", [[SPX_OWN, SPX_SELL], [SPX_SELL, SPX_OWN]], ids=["spx-first", "spxw-first"]
)
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_legs_on_two_chains_are_refused_off_the_coarser_multileg_tick(
    client: Any, http: HttpMock, name: str, legs: list[Option]
):
    answer(http, legs, chains=SPX_AND_SPXW)

    with pytest.raises(ValueError, match=multileg_refusal("3.05", "0.10")):
        place(client, name, "3.05", legs)

    assert requests(http) == [
        *reads(legs),
        index_read("SPX"),
        *chain_reads(SPX_CHAIN, SPXW_CHAIN),
    ]


@pytest.mark.parametrize(
    "legs", [[SPX_OWN, SPX_SELL], [SPX_SELL, SPX_OWN]], ids=["spx-first", "spxw-first"]
)
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_legs_on_two_chains_are_sent_on_each_chains_multileg_tick(
    client: Any, http: HttpMock, name: str, legs: list[Option]
):
    answer(http, legs, chains=SPX_AND_SPXW)

    place(client, name, "3.10", legs)

    assert requests(http) == sent(name, "3.10", legs, chain_reads(SPX_CHAIN, SPXW_CHAIN))


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_a_leg_off_the_indexs_chains_is_refused_before_the_multileg_step(
    client: Any, http: HttpMock, name: str
):
    legs = [SPX_BUY, XSP_LEG]
    answer(http, legs)

    with pytest.raises(
        ValueError,
        match=exactly("spread[1] names an option of 'XSP', which is not on a chain 'SPX' lists"),
    ):
        place(client, name, "3.03", legs)

    assert requests(http) == [*reads(legs), index_read("SPX")]


# Whole cents before any request


@pytest.mark.parametrize("price", ["1.035", "3.035"])
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_a_net_price_off_whole_cents_is_refused_before_any_request(
    client: Any, http: HttpMock, name: str, price: str
):
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs, {SPX_BUY.name: None, SPX_SELL.name: None})

    with pytest.raises(
        ValueError,
        match=exactly(f"price is {price}, but an option price is a whole number of cents ($0.01)"),
    ):
        place(client, name, price, legs)

    assert http.calls == []
