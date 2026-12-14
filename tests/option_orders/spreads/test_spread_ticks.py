"""A spread's net price below 3.00 is held to the coarsest tick its legs give, on both clients.

Through the three spread methods, with SPX legs named by id: each leg's tick is the one its
``min_ticks`` gives at the net price, and the largest of them is the spread's. A net price off it
is refused after the legs' by-id reads, before the ``indexes/`` read the leg-underlying check
sends, the account read and the POST; every one of those is answered, so only the rule keeps them
unsent. A leg whose ``min_ticks`` gives no tick is left out; with none giving one, whole cents is
the whole rule. A net price at or above 3.00 is sent as before, whatever the legs' ticks.
"""

from typing import Any

import pytest

from tests.conftest import HttpMock
from tests.option_orders.index.payloads import (
    LISTING,
    SPREAD_METHODS,
    SPXW_CHAIN,
    TICKS_A,
    TICKS_B,
    Option,
    answer_by_id,
    answer_index,
    answer_placement,
    by_id_read,
    by_id_record,
    exactly,
    id_leg,
    index_read,
    order_post,
    requests,
    spread_body,
)

pytestmark = pytest.mark.unit

# SPX's recorded schedule (0.05 below 3.00, 0.10 at or above) on two SPXW options, and a leg
# ticking in cents below 3.00.
SPX_BUY = Option("SPXW call 6100, SPX ticks", SPXW_CHAIN, "SPXW", "6100", ticks=TICKS_A)
SPX_SELL = Option("SPXW call 6150, SPX ticks", SPXW_CHAIN, "SPXW", "6150", ticks=TICKS_A)
CENT_LEG = Option("SPXW call 6200, cent ticks", SPXW_CHAIN, "SPXW", "6200", ticks=TICKS_B)

# Each form of a ``min_ticks`` that gives no tick for a price below 3.00.
NO_TICK: dict[str, Any] = {
    "null": None,
    "fields null": {"above_tick": None, "below_tick": None, "cutoff_price": None},
    "zero": {"above_tick": "0.00", "below_tick": "0.00", "cutoff_price": "3.00"},
    "negative": {"above_tick": "-0.05", "below_tick": "-0.05", "cutoff_price": "3.00"},
    "no cutoff, unequal": {"above_tick": "0.10", "below_tick": "0.05", "cutoff_price": None},
}
REMOVED = "removed"


def refusal(price: str, tick: str) -> str:
    return exactly(
        f"price is {price}, not a multiple of the legs' coarsest tick {tick} "
        "for net prices below 3.00"
    )


def place(client: Any, name: str, price: str, legs: list[Option]) -> Any:
    """Place an SPX spread by ``name`` at ``price``: buy the first leg, sell the others, by id."""
    spread = [id_leg(legs[0]), *(id_leg(leg, "sell") for leg in legs[1:])]
    if name == "order_option_spread":
        return client.order_option_spread("SPX", 2, "debit", price, spread=spread)
    return getattr(client, name)("SPX", 2, price, spread=spread)


def answer(http: HttpMock, legs: list[Option], ticks: dict[str, Any] | None = None) -> None:
    """Answer each leg's by-id read, SPXW's index record, the listing and the POST.

    ``ticks`` maps a leg's name to the ``min_ticks`` its record holds instead of its own, or to
    :data:`REMOVED` for a record without the field.
    """
    for leg in legs:
        record = by_id_record(leg)
        changed = (ticks or {}).get(leg.name, record["min_ticks"])
        if changed == REMOVED:
            del record["min_ticks"]
        else:
            record["min_ticks"] = changed
        answer_by_id(http, leg, json=record)
    answer_index(http, "SPX", [SPXW_CHAIN])
    answer_placement(http)


def reads(legs: list[Option]) -> list[Any]:
    return [by_id_read(leg) for leg in legs]


def sent(name: str, price: str, legs: list[Option]) -> list[Any]:
    """The requests of a spread that is sent: the reads, the index record, listing and POST."""
    direction = "credit" if name == "order_option_credit_spread" else "debit"
    sides = [("buy", legs[0]), *(("sell", leg) for leg in legs[1:])]
    body = spread_body(sides, direction=direction, price=price)
    return [*reads(legs), index_read("SPX"), LISTING, order_post(body)]


# SPX legs


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_an_spx_spread_off_the_legs_tick_below_3_is_refused_after_the_legs_reads(
    client: Any, http: HttpMock, name: str
):
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs)

    with pytest.raises(ValueError, match=refusal("1.03", "0.05")):
        place(client, name, "1.03", legs)

    assert requests(http) == reads(legs)


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_an_spx_spread_on_the_legs_tick_below_3_is_sent(client: Any, http: HttpMock, name: str):
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs)

    place(client, name, "1.05", legs)

    assert requests(http) == sent(name, "1.05", legs)


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_an_spx_spread_at_3_05_off_the_legs_above_tick_is_sent_as_before(
    client: Any, http: HttpMock, name: str
):
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs)

    place(client, name, "3.05", legs)

    assert requests(http) == sent(name, "3.05", legs)


# Legs whose ticks differ: the coarsest holds, whichever leg comes first


@pytest.mark.parametrize(
    "legs", [[SPX_BUY, CENT_LEG], [CENT_LEG, SPX_BUY]], ids=["coarse-first", "cent-first"]
)
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_a_net_price_on_the_finer_tick_only_is_refused(
    client: Any, http: HttpMock, name: str, legs: list[Option]
):
    answer(http, legs)

    with pytest.raises(ValueError, match=refusal("1.03", "0.05")):
        place(client, name, "1.03", legs)

    assert requests(http) == reads(legs)


@pytest.mark.parametrize(
    "legs", [[SPX_BUY, CENT_LEG], [CENT_LEG, SPX_BUY]], ids=["coarse-first", "cent-first"]
)
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_a_net_price_on_the_coarsest_tick_is_sent(
    client: Any, http: HttpMock, name: str, legs: list[Option]
):
    answer(http, legs)

    place(client, name, "1.05", legs)

    assert requests(http) == sent(name, "1.05", legs)


# A leg whose tick can't be read


@pytest.mark.parametrize("form", [*NO_TICK, REMOVED])
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_a_leg_with_no_tick_is_left_out_and_the_other_legs_tick_holds(
    client: Any, http: HttpMock, name: str, form: str
):
    legs = [CENT_LEG, SPX_BUY]
    answer(http, legs, {CENT_LEG.name: NO_TICK.get(form, REMOVED)})

    with pytest.raises(ValueError, match=refusal("1.03", "0.05")):
        place(client, name, "1.03", legs)

    assert requests(http) == reads(legs)


@pytest.mark.parametrize("form", [*NO_TICK, REMOVED])
@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_with_no_leg_giving_a_tick_a_whole_cents_net_price_is_sent(
    client: Any, http: HttpMock, name: str, form: str
):
    legs = [SPX_BUY, SPX_SELL]
    unreadable = NO_TICK.get(form, REMOVED)
    answer(http, legs, {SPX_BUY.name: unreadable, SPX_SELL.name: unreadable})

    place(client, name, "1.03", legs)

    assert requests(http) == sent(name, "1.03", legs)


@pytest.mark.parametrize("name", SPREAD_METHODS)
def test_a_net_price_off_whole_cents_is_refused_before_any_request(
    client: Any, http: HttpMock, name: str
):
    legs = [SPX_BUY, SPX_SELL]
    answer(http, legs, {SPX_BUY.name: None, SPX_SELL.name: None})

    with pytest.raises(
        ValueError,
        match=exactly("price is 1.035, but an option price is a whole number of cents ($0.01)"),
    ):
        place(client, name, "1.035", legs)

    assert http.calls == []
