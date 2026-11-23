"""The final gate's order checks whose answer is Robinhood's, offline: R-152's orders.

A stock limit buy whose price is written with trailing zeros past its band, an XSP buy limit
whose quantity is the string ``"1.0"`` and an XSP debit spread at a whole-cent net price off
the legs' tick each rest and are cancelled at once when Robinhood takes them; when it refuses
one, the refusal is the step's answer, recorded with its reason line, and the run goes on.
Every cancel's reply is recorded by its shape: the model's class and the fields it holds, or
``none``. Every run takes ``final_gate_setup``'s collaborators and ``final_gate_scenario``'s
answers, as the run core's tests do; each test asserts its own steps' lines only.
"""

import dataclasses
import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import OptionOrder, OptionTickSchedule, StockOrder
from greenrobin_stocks._documents._watchlists.models import Watchlist
from greenrobin_stocks._models.base import build, declared_fields
from tests.conftest import HttpMock
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.output import REASON_PREFIX, SCREEN_CLOSE, reply_shape
from tests.integration.final_gate.run import RunArguments, run
from tests.integration.final_gate.safeguards import (
    NO_QUOTE,
    OFF_TICK_NONE,
    Quote,
    off_tick_spread_price,
    with_trailing_zeros,
)
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FINAL_GATE_ORDER_IDS,
    FINAL_GATE_REASON,
    FINAL_GATE_XSP_EXPIRATION,
    FINAL_GATE_XSP_ID,
    FINAL_GATE_XSP_OTHER_IDS,
    FINAL_GATE_XSP_SPREAD_ID,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenario,
    FinalGateScenarioFactory,
    final_gate_order_keys,
    non_gets,
)

pytestmark = pytest.mark.unit

API = "https://api.robinhood.com"
ORDERS_URL = f"{API}/orders/"
OPTION_ORDERS_URL = f"{API}/options/orders/"
APPROVE_ALL = f"{APPROVAL_WORD}\n" * 30
GATE = FINAL_GATE_ACCOUNTS[1]
RESTED = "rested, cancel confirmed"
REFUSED = "rejected, RequestRefusedError, status 400"

LIMIT_BUY = "limit buy"
PADDED = "limit buy with trailing zeros"
CONTRACT_BUY = "XSP buy limit by contract"
QUANTITY = "XSP buy limit with quantity 1.0"
STOP_LIMIT = "XSP stop-limit buy"
SPREAD = "XSP debit spread"
OFF_TICK = "XSP debit spread off the tick"
BOUGHT_ROLE = "XSP off-tick spread bought leg"
SOLD_ROLE = "XSP off-tick spread sold leg"
NO_PAIR = "no pair of the expiration prices a spread off the tick"
PAIR_WHY = "the narrowest strike gap whose spread prices off the tick, at or above the cutoff"

XSP_TICKS = build(
    OptionTickSchedule, {"above_tick": "0.05", "below_tick": "0.01", "cutoff_price": "3.00"}
)
WIDE_SPREAD = {FINAL_GATE_XSP_ID: ("8.00", "8.20"), FINAL_GATE_XSP_SPREAD_ID: ("1.00", "1.20")}
"""Leg quotes whose spread bid, 6.80, puts half of it, 3.40, in the band of the 0.05 tick."""


@dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run: its collaborators and exit code, and the scenario it ran."""

    scenario: FinalGateScenario

    def screen(self, name: str) -> list[str]:
        """The approval screen of ``name``'s order, from its step line to its close."""
        rest = self.lines[self.lines.index(f"step: {name}") :]
        return rest[: rest.index(SCREEN_CLOSE)]

    def after(self, name: str) -> str:
        """The line after ``name``'s step line, outside the screens."""
        outside = self.outside
        return outside[outside.index(f"{name}: {self.outcome(name)}") + 1]


def start(
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    typed: str = APPROVE_ALL,
    *,
    arguments: RunArguments | None = None,
    **overrides: Any,
) -> Ran:
    scenario = scenario_factory(**overrides)
    setup = setup_factory(typed, confirm=APPROVAL_WORD)
    code = run(
        arguments or scenario.arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
    )
    return Ran(setup, code, scenario)


def refusal() -> FinalGateRefusal:
    return FinalGateRefusal(400, {"price": [f"{FINAL_GATE_REASON} for {GATE.number}"]})


def masked_reason() -> str:
    return f"{REASON_PREFIX}price: {FINAL_GATE_REASON} for {{id}}"


def placed(http: HttpMock, key: str) -> list[Mapping[str, Any]]:
    """The bodies of the order requests sent for ``key``'s order, named as the scenario does."""
    sent = [
        request
        for request in non_gets(http)
        if str(request.url).split("?", 1)[0] in {ORDERS_URL, OPTION_ORDERS_URL}
    ]
    return [
        json.loads(request.content)
        for request, found in zip(sent, final_gate_order_keys(sent), strict=True)
        if found == key
    ]


def cancels(http: HttpMock) -> list[str]:
    """The order id of each cancel sent, in order."""
    return [
        request.url.path.split("/")[-3]
        for request in non_gets(http)
        if request.url.path.endswith("/cancel/")
    ]


# The pure parts: the padded price, the off-tick net price and a reply's shape


@pytest.mark.parametrize(
    ("price", "written"),
    [("0.2134", "0.213400"), ("10.05", "10.0500"), ("12.00", "12.0000")],
)
def test_the_padded_price_is_the_price_with_two_more_zero_places(price: str, written: str) -> None:
    assert with_trailing_zeros(Decimal(price)) == written
    assert Decimal(written) == Decimal(price)


@pytest.mark.parametrize(
    ("bid", "expected"),
    [
        pytest.param("6.80", Decimal("3.39"), id="half-the-bid-on-the-tick-steps-a-cent-down"),
        pytest.param("6.84", Decimal("3.42"), id="half-the-bid-already-off-the-tick"),
        pytest.param("0.07", OFF_TICK_NONE, id="every-cent-on-the-tick-below-the-cutoff"),
        pytest.param("6.00", OFF_TICK_NONE, id="a-cent-down-leaves-the-band"),
        pytest.param(None, NO_QUOTE, id="no-bid"),
    ],
)
def test_the_off_tick_net_price_is_the_highest_cent_under_half_the_bid_off_both_legs_ticks(
    bid: str | None, expected: Decimal | str
) -> None:
    quote = Quote(None if bid is None else Decimal(bid), Decimal("7.00"))

    assert off_tick_spread_price(quote, XSP_TICKS, XSP_TICKS) == expected


def test_the_off_tick_net_price_needs_both_legs_ticks() -> None:
    quote = Quote(Decimal("6.80"), Decimal("7.00"))

    assert off_tick_spread_price(quote, XSP_TICKS, None) == NO_QUOTE
    assert off_tick_spread_price(quote, None, XSP_TICKS) == NO_QUOTE


def test_a_replys_shape_is_its_class_and_held_fields_or_none() -> None:
    order_id = "0d0000ff-0000-4000-8000-0000000000ff"
    order = build(StockOrder, {"id": order_id, "state": "cancelled", "price": None})
    held = [name for name in declared_fields(StockOrder) if name in {"id", "state"}]

    assert reply_shape(None) == "none"
    assert reply_shape(order) == f"StockOrder, fields {', '.join(held)}"
    assert reply_shape(build(Watchlist, {})) == "Watchlist, fields none"
    assert reply_shape({"id": order_id}) == "dict"
    assert order_id not in reply_shape(order)


# The stock limit buy with trailing zeros


def test_the_padded_limit_buy_rests_after_the_limit_buy_with_its_price_padded(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    assert ran.outcome(PADDED) == RESTED
    names = [line.split(": ", 1)[0] for line in ran.outside]
    assert names.index(LIMIT_BUY) < names.index(PADDED) < names.index("limit sell")
    ((plain,), (padded,)) = placed(http, LIMIT_BUY), placed(http, PADDED)
    assert padded["price"] == f"{plain['price']}00"
    assert {key: value for key, value in padded.items() if key not in {"price", "ref_id"}} == {
        key: value for key, value in plain.items() if key not in {"price", "ref_id"}
    }
    screen = ran.screen(PADDED)
    assert any(line.startswith("body: ") and padded["price"] in line for line in screen)
    assert f"most it can cost: {Decimal(plain['price']):f}" in screen
    assert ran.scenario.order_ids[PADDED] in cancels(http)


def test_a_refused_padded_limit_buy_is_its_answer_and_the_run_goes_on(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, answers={PADDED: refusal()})

    assert ran.outcome(PADDED) == REFUSED
    assert ran.after(PADDED) == masked_reason()
    assert ran.outcome("limit sell") == RESTED
    assert ran.outcome(SPREAD) == RESTED
    assert ran.scenario.order_ids[PADDED] not in cancels(http)
    assert not any(line.startswith(("still open", "stopped at")) for line in ran.outside)
    assert ran.code == 0


def test_the_padded_limit_buy_short_of_cash_is_skipped_with_no_screen(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    first, gate, last = FINAL_GATE_ACCOUNTS
    poor = dataclasses.replace(gate, cash="0.10", unsettled_funds="0.00")
    ran = start(final_gate_setup, final_gate_scenario, accounts=(first, poor, last))

    assert ran.outcome(PADDED) == "skipped, settled cash short"
    assert not ran.screened(PADDED)
    assert placed(http, PADDED) == []


# The XSP buy limit with quantity "1.0"


def test_the_quantity_string_buy_rests_after_the_buy_by_contract_with_its_body_but_the_quantity(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    assert ran.outcome(QUANTITY) == RESTED
    names = [line.split(": ", 1)[0] for line in ran.outside]
    assert names.index(CONTRACT_BUY) < names.index(QUANTITY) < names.index(STOP_LIMIT)
    ((by_contract,), (quantity,)) = placed(http, CONTRACT_BUY), placed(http, QUANTITY)
    assert (by_contract["quantity"], quantity["quantity"]) == ("1", "1.0")
    assert {key: value for key, value in quantity.items() if key not in {"quantity", "ref_id"}} == {
        key: value for key, value in by_contract.items() if key not in {"quantity", "ref_id"}
    }
    screen = ran.screen(QUANTITY)
    (body,) = [line.removeprefix("body: ") for line in screen if line.startswith("body: ")]
    assert json.loads(body)["quantity"] == "1.0"
    assert "most it can cost: 6.000000" in screen
    assert ran.scenario.order_ids[QUANTITY] in cancels(http)


def test_a_refused_quantity_string_buy_is_its_answer_and_the_next_xsp_order_goes_on(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, answers={QUANTITY: refusal()})

    assert ran.outcome(QUANTITY) == REFUSED
    assert ran.after(QUANTITY) == masked_reason()
    assert ran.outcome(STOP_LIMIT) == RESTED
    assert len(placed(http, STOP_LIMIT)) == 1
    assert ran.code == 0


# The XSP debit spread off the tick


def test_the_off_tick_spread_rests_after_the_spread_a_cent_below_its_net_price(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, option_quotes=WIDE_SPREAD)

    assert (ran.outcome(SPREAD), ran.outcome(OFF_TICK)) == (RESTED, RESTED)
    ((spread,), (off_tick,)) = placed(http, SPREAD), placed(http, OFF_TICK)
    assert (spread["price"], off_tick["price"]) == ("3.40", "3.39")
    assert off_tick["legs"] == spread["legs"]
    assert "most it can cost: 339.000000" in ran.screen(OFF_TICK)
    assert ran.scenario.order_ids[OFF_TICK] in cancels(http)
    names = [line.split(": ", 1)[0] for line in ran.outside]
    assert names.index(SPREAD) < names.index(OFF_TICK)


def test_a_refused_off_tick_spread_is_its_answer_with_no_retry(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        option_quotes=WIDE_SPREAD,
        answers={OFF_TICK: refusal()},
    )

    assert ran.outcome(OFF_TICK) == REFUSED
    assert ran.after(OFF_TICK) == masked_reason()
    assert len(placed(http, OFF_TICK)) == 1
    assert ran.scenario.order_ids[OFF_TICK] not in cancels(http)
    assert ran.code == 0


def test_with_no_pair_pricing_off_the_tick_the_step_skips_naming_why(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN the default chain, every spread of which prices below the 3.00 cutoff
    ran = start(final_gate_setup, final_gate_scenario)

    reason = f"no usable contract: {NO_PAIR}"
    assert f"{BOUGHT_ROLE}: none ({reason})" in ran.confirmation
    assert f"{SOLD_ROLE}: none ({reason})" in ran.confirmation
    assert ran.outcome(SPREAD) == RESTED
    assert ran.outcome(OFF_TICK) == f"skipped, {reason}"
    assert not ran.screened(OFF_TICK)
    assert placed(http, OFF_TICK) == []


def test_the_off_tick_spread_trades_its_own_picked_legs_the_narrowest_gap_off_the_tick(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN 610 bidding 9.00 and 611 asking 1.10 on the debit spread's expiration: their
    # spread bids 7.90, half of it 3.95 is on the 0.05 tick, so 3.94; the debit spread's own
    # legs, 600 and 605, price below the cutoff
    bought_id, sold_id = FINAL_GATE_XSP_OTHER_IDS[:2]
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        option_quotes={bought_id: ("9.00", "9.20"), sold_id: ("1.00", "1.10")},
    )

    contract = f"XSP {FINAL_GATE_XSP_EXPIRATION} call"
    assert f"{BOUGHT_ROLE}: {contract} 610, bid 9.00, ask 9.20 ({PAIR_WHY})" in ran.confirmation
    assert f"{SOLD_ROLE}: {contract} 611, bid 1.00, ask 1.10 ({PAIR_WHY})" in ran.confirmation
    assert ran.outcome(OFF_TICK) == RESTED
    (off_tick,) = placed(http, OFF_TICK)
    legs = {leg["side"]: leg["option"] for leg in off_tick["legs"]}
    assert legs == {
        "buy": f"{API}/options/instruments/{bought_id}/",
        "sell": f"{API}/options/instruments/{sold_id}/",
    }
    assert off_tick["price"] == "3.94"
    assert "most it can cost: 394.000000" in ran.screen(OFF_TICK)
    assert ran.scenario.order_ids[OFF_TICK] in cancels(http)
    # AND the debit spread keeps its own legs
    (spread,) = placed(http, SPREAD)
    assert {leg["option"] for leg in spread["legs"]} == {
        f"{API}/options/instruments/{FINAL_GATE_XSP_ID}/",
        f"{API}/options/instruments/{FINAL_GATE_XSP_SPREAD_ID}/",
    }
    assert ran.code == 0


def test_the_off_tick_spread_short_of_cash_for_its_own_debit_is_skipped(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN settled cash of 300.00, short of the 394.00 the off-tick spread can cost
    bought_id, sold_id = FINAL_GATE_XSP_OTHER_IDS[:2]
    first, gate, last = FINAL_GATE_ACCOUNTS
    poor = dataclasses.replace(gate, cash="300.00", unsettled_funds="0.00")
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        accounts=(first, poor, last),
        option_quotes={bought_id: ("9.00", "9.20"), sold_id: ("1.00", "1.10")},
    )

    assert ran.outcome(OFF_TICK) == "skipped, settled cash short"
    assert not ran.screened(OFF_TICK)


# Every cancel's reply, by its shape


def test_each_cancel_reply_is_recorded_by_its_shape_before_its_step_line(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN the limit buy's cancel answered with the order, the XSP spread's with an option
    # order, and every other cancel with {} as by default
    limit_id, spread_id = FINAL_GATE_ORDER_IDS[LIMIT_BUY], FINAL_GATE_ORDER_IDS[SPREAD]
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        cancels={
            LIMIT_BUY: {"id": limit_id, "state": "cancelled"},
            SPREAD: {"id": spread_id, "state": "cancelled", "direction": "debit"},
        },
    )
    code = ran.code

    outside = ran.outside
    stock = [name for name in declared_fields(StockOrder) if name in {"id", "state"}]
    option = [name for name in declared_fields(OptionOrder) if name in {"id", "state", "direction"}]
    expected = {
        LIMIT_BUY: f"StockOrder, fields {', '.join(stock)}",
        SPREAD: f"OptionOrder, fields {', '.join(option)}",
        PADDED: "none",
        QUANTITY: "none",
    }
    for name, shape in expected.items():
        at = outside.index(f"{name}: {RESTED}")
        assert outside[at - 1] == f"cancel reply of {name}: {shape}", name
    assert not any(order_id in line for line in outside for order_id in (limit_id, spread_id))
    assert code == 0


def test_every_cancel_the_run_sends_has_one_reply_line(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    replies = [line for line in ran.outside if line.startswith("cancel reply of ")]
    rested = [line.split(": ", 1)[0] for line in ran.outside if line.endswith(f": {RESTED}")]
    assert replies == [f"cancel reply of {name}: none" for name in rested]
    assert len(replies) == len(cancels(http))


def test_a_cancel_reply_that_isnt_an_order_still_stops_as_before(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN the limit buy's cancel answered with a non-empty object holding no order id
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        cancels={LIMIT_BUY: {"detail": "planted"}},
    )

    assert not any(line.startswith(f"cancel reply of {LIMIT_BUY}") for line in ran.outside)
    assert ran.outside[-2:] == [
        f"stopped at {LIMIT_BUY}: UnexpectedResponseError, status 200",
        f"still open: {LIMIT_BUY}",
    ]
