"""The final gate's checks of order forms no live order has tried, offline.

A stock limit buy whose price is written with trailing zeros past its band and an XSP buy
limit whose quantity is the string ``"1.0"`` each rest and are cancelled at once when Robinhood
takes them; when it refuses one, the refusal is the step's answer, recorded with its reason
line, and the run goes on. The SPX spreads' net prices, off every tick, on it and at $3.05,
are checked here as pure functions; ``test_final_gate_spreads.py`` runs the spread steps. Every
cancel's reply is recorded by its shape: the model's class and the fields it holds, or
``none``. Every run takes ``final_gate_setup``'s collaborators and ``final_gate_scenario``'s
answers, as the run core's tests do; each test asserts its own steps' lines only.
"""

import dataclasses
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import OptionOrder, OptionTickSchedule, StockOrder
from greenrobin_stocks._documents._watchlists.models import Watchlist
from greenrobin_stocks._models.base import build, declared_fields
from tests.conftest import HttpMock
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.output import SCREEN_CLOSE, reply_shape
from tests.integration.final_gate.run import RunArguments, run
from tests.integration.final_gate.safeguards import (
    NO_QUOTE,
    TOO_NEAR,
    Quote,
    with_trailing_zeros,
)
from tests.integration.final_gate.spread_prices import (
    OFF_TICK_NONE,
    SCHEDULE_NONE,
    SCHEDULE_PRICE,
    SpreadTicks,
    off_tick_spread_price,
    on_tick_spread_price,
    schedule_spread_price,
)
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FINAL_GATE_ORDER_IDS,
    FinalGateFactory,
    FinalGateRun,
    FinalGateScenario,
    FinalGateScenarioFactory,
    cancelled_ids,
    masked_reason,
    placed,
    refusal,
)

pytestmark = pytest.mark.unit

REFUSED_FIELD = "price"
"""The field a planted refusal's reason is under."""

API = "https://api.robinhood.com"
ORDERS_URL = f"{API}/orders/"
OPTION_ORDERS_URL = f"{API}/options/orders/"
APPROVE_ALL = f"{APPROVAL_WORD}\n" * 30
GATE = FINAL_GATE_ACCOUNTS[1]
RESTED = "rested, cancel confirmed"
XSP_RESTED = "rested (state confirmed), cancel confirmed"
SPREAD_RESTED = f"{XSP_RESTED}, price kept: yes"
REFUSED = "rejected, RequestRefusedError, status 400"

LIMIT_BUY = "limit buy"
PADDED = "limit buy with trailing zeros"
CONTRACT_BUY = "XSP buy limit by contract"
QUANTITY = "XSP buy limit with quantity 1.0"
STOP_LIMIT = "XSP stop-limit buy"
SPREAD = "XSP debit spread"


def schedule_at(below: str | None, above: str, cutoff: str) -> OptionTickSchedule:
    return build(
        OptionTickSchedule, {"below_tick": below, "above_tick": above, "cutoff_price": cutoff}
    )


def schedule(below: str, above: str) -> OptionTickSchedule:
    return build(
        OptionTickSchedule, {"below_tick": below, "above_tick": above, "cutoff_price": "3.00"}
    )


SPX_LEGS = schedule("0.05", "0.10")
"""SPX's leg ticks: five cents below 3.00, ten at or above."""
SPX_MULTILEG = schedule("0.05", "0.05")
"""SPX's multi-leg tick: five cents at every price."""
CENT = schedule("0.01", "0.01")
"""XSP's ticks: a cent at every price."""
CENT_THEN_NICKEL = schedule("0.01", "0.05")
"""A cent below 3.00, five cents at or above: no index chain's, for the rule alone."""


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


# The pure parts: the padded price, the SPX spreads' net prices and a reply's shape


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
        pytest.param("0.18", Decimal("0.09"), id="half-the-bid-off-every-tick"),
        pytest.param("0.20", Decimal("0.09"), id="half-the-bid-on-the-tick-steps-a-cent-down"),
        pytest.param("0.12", Decimal("0.06"), id="the-lowest-above-every-tick"),
        pytest.param("0.10", OFF_TICK_NONE, id="a-cent-down-is-under-the-tick"),
        pytest.param("6.20", Decimal("3.09"), id="above-the-cutoff-off-ten-and-five-cents"),
        pytest.param("6.10", Decimal("3.04"), id="three-oh-five-is-on-the-multi-leg-tick"),
        pytest.param(None, NO_QUOTE, id="no-bid"),
    ],
)
def test_the_off_tick_net_price_is_off_and_above_the_legs_and_the_multi_leg_tick(
    bid: str | None, expected: Decimal | str
) -> None:
    quote = Quote(None if bid is None else Decimal(bid), Decimal("7.00"))

    assert (
        off_tick_spread_price(
            quote, SpreadTicks(bought=SPX_LEGS, sold=SPX_LEGS, multileg=SPX_MULTILEG)
        )
        == expected
    )


@pytest.mark.parametrize(
    "ticks",
    [
        pytest.param(CENT, id="a-cent-at-every-price"),
        pytest.param(CENT_THEN_NICKEL, id="a-cent-below-the-cutoff"),
    ],
)
def test_no_net_price_is_off_a_cent_tick(ticks: OptionTickSchedule) -> None:
    quote = Quote(Decimal("0.18"), Decimal("0.25"))

    assert (
        off_tick_spread_price(quote, SpreadTicks(bought=ticks, sold=ticks, multileg=ticks))
        == OFF_TICK_NONE
    )


def test_the_off_tick_net_price_needs_every_tick() -> None:
    quote = Quote(Decimal("0.18"), Decimal("0.25"))

    assert (
        off_tick_spread_price(quote, SpreadTicks(bought=SPX_LEGS, sold=None, multileg=SPX_MULTILEG))
        == NO_QUOTE
    )
    assert (
        off_tick_spread_price(quote, SpreadTicks(bought=None, sold=SPX_LEGS, multileg=SPX_MULTILEG))
        == NO_QUOTE
    )
    assert (
        off_tick_spread_price(quote, SpreadTicks(bought=SPX_LEGS, sold=SPX_LEGS, multileg=None))
        == NO_QUOTE
    )


@pytest.mark.parametrize(
    ("bid", "off_tick", "control"),
    [
        pytest.param("0.18", "0.09", "0.05", id="below-the-cutoff"),
        pytest.param("0.12", "0.06", "0.05", id="the-lowest"),
        pytest.param("6.20", "3.09", "3.00", id="above-the-cutoff"),
        pytest.param("8.00", "3.99", "3.90", id="higher-up"),
    ],
)
def test_the_controls_price_is_the_off_tick_price_floored_onto_every_tick(
    bid: str, off_tick: str, control: str
) -> None:
    quote = Quote(Decimal(bid), Decimal("9.00"))

    price = on_tick_spread_price(
        quote, SpreadTicks(bought=SPX_LEGS, sold=SPX_LEGS, multileg=SPX_MULTILEG)
    )

    assert off_tick_spread_price(
        quote, SpreadTicks(bought=SPX_LEGS, sold=SPX_LEGS, multileg=SPX_MULTILEG)
    ) == Decimal(off_tick)
    assert price == Decimal(control)
    assert Decimal(0) < Decimal(control) < Decimal(off_tick)


def test_the_controls_price_gives_the_off_tick_prices_refusal() -> None:
    quote = Quote(Decimal("0.10"), Decimal("9.00"))

    assert (
        on_tick_spread_price(
            quote, SpreadTicks(bought=SPX_LEGS, sold=SPX_LEGS, multileg=SPX_MULTILEG)
        )
        == OFF_TICK_NONE
    )


def test_the_controls_price_needs_a_tick_where_it_lands() -> None:
    # The off-tick price is 3.04, at or above a 3.03 cutoff; floored to the legs' ten cents it
    # lands on 3.00, below the cutoff, where these legs give no tick
    legs = schedule_at(None, "0.10", "3.03")
    quote = Quote(Decimal("6.08"), Decimal("9.00"))

    assert off_tick_spread_price(
        quote, SpreadTicks(bought=legs, sold=legs, multileg=SPX_MULTILEG)
    ) == Decimal("3.04")
    assert (
        on_tick_spread_price(quote, SpreadTicks(bought=legs, sold=legs, multileg=SPX_MULTILEG))
        == NO_QUOTE
    )


@pytest.mark.parametrize(
    ("bid", "expected"),
    [
        # Robinhood may re-price 3.05 to 3.10, which must be at most half the bid too
        pytest.param("6.20", Decimal("3.05"), id="half-the-bid-is-the-re-priced-price"),
        pytest.param("9.80", Decimal("3.05"), id="far-below-half-the-bid"),
        pytest.param("6.19", TOO_NEAR, id="half-the-bid-under-the-re-priced-price"),
        pytest.param("6.10", TOO_NEAR, id="half-the-bid-is-the-price-sent"),
        pytest.param("0.00", TOO_NEAR, id="no-debit"),
        pytest.param(None, NO_QUOTE, id="no-bid"),
    ],
)
def test_the_schedule_price_is_three_oh_five_re_priced_at_most_half_the_spreads_bid(
    bid: str | None, expected: Decimal | str
) -> None:
    quote = Quote(None if bid is None else Decimal(bid), Decimal("11.00"))

    assert (
        schedule_spread_price(
            quote, SpreadTicks(bought=SPX_LEGS, sold=SPX_LEGS, multileg=SPX_MULTILEG)
        )
        == expected
    )


@pytest.mark.parametrize(
    ("bought", "sold", "multileg"),
    [
        pytest.param(SPX_MULTILEG, SPX_LEGS, SPX_MULTILEG, id="the-bought-leg-on-five-cents"),
        pytest.param(SPX_LEGS, SPX_MULTILEG, SPX_MULTILEG, id="the-sold-leg-on-five-cents"),
        pytest.param(SPX_LEGS, SPX_LEGS, SPX_LEGS, id="the-multi-leg-tick-ten-cents"),
        pytest.param(CENT, CENT, CENT, id="a-cent-at-every-price"),
    ],
)
def test_the_schedule_price_needs_the_multi_leg_tick_on_it_and_each_legs_off_it(
    bought: OptionTickSchedule, sold: OptionTickSchedule, multileg: OptionTickSchedule
) -> None:
    quote = Quote(Decimal("9.80"), Decimal("11.00"))

    assert (
        schedule_spread_price(quote, SpreadTicks(bought=bought, sold=sold, multileg=multileg))
        == SCHEDULE_NONE
    )


def test_the_schedule_price_needs_every_tick() -> None:
    quote = Quote(Decimal("9.80"), Decimal("11.00"))

    assert (
        schedule_spread_price(quote, SpreadTicks(bought=SPX_LEGS, sold=None, multileg=SPX_MULTILEG))
        == NO_QUOTE
    )
    assert (
        schedule_spread_price(quote, SpreadTicks(bought=None, sold=SPX_LEGS, multileg=SPX_MULTILEG))
        == NO_QUOTE
    )
    assert (
        schedule_spread_price(quote, SpreadTicks(bought=SPX_LEGS, sold=SPX_LEGS, multileg=None))
        == NO_QUOTE
    )


def test_the_schedule_price_and_its_refusal_are_the_plans() -> None:
    assert Decimal("3.05") == SCHEDULE_PRICE
    assert SCHEDULE_NONE == "3.05 isn't on the multi-leg tick and off each leg's tick"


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
    assert ran.scenario.order_ids[PADDED] in cancelled_ids(http)


def test_a_refused_padded_limit_buy_is_its_answer_and_the_run_goes_on(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, answers={PADDED: refusal(REFUSED_FIELD)})

    assert ran.outcome(PADDED) == REFUSED
    assert ran.after(PADDED) == masked_reason(REFUSED_FIELD)
    assert ran.outcome("limit sell") == RESTED
    assert ran.outcome(SPREAD) == SPREAD_RESTED
    assert ran.scenario.order_ids[PADDED] not in cancelled_ids(http)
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

    assert ran.outcome(QUANTITY) == XSP_RESTED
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
    assert ran.scenario.order_ids[QUANTITY] in cancelled_ids(http)


def test_a_refused_quantity_string_buy_is_its_answer_and_the_next_xsp_order_goes_on(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, answers={QUANTITY: refusal(REFUSED_FIELD)})

    assert ran.outcome(QUANTITY) == REFUSED
    assert ran.after(QUANTITY) == masked_reason(REFUSED_FIELD)
    assert ran.outcome(STOP_LIMIT) == XSP_RESTED
    assert len(placed(http, STOP_LIMIT)) == 1
    assert ran.code == 0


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
    rested = {LIMIT_BUY: RESTED, SPREAD: SPREAD_RESTED, PADDED: RESTED, QUANTITY: XSP_RESTED}
    for name, shape in expected.items():
        at = outside.index(f"{name}: {rested[name]}")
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
    rested = [line.split(": ", 1)[0] for line in ran.outside if "cancel confirmed" in line]
    assert replies == [f"cancel reply of {name}: none" for name in rested]
    assert len(replies) == len(cancelled_ids(http))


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
        f"stopped at {LIMIT_BUY}: UnexpectedResponseError, status 200, the reply can't be read "
        "as an order (it has no id); the cancel may have been accepted, so read the order back "
        "before cancelling it again",
        f"still open: {LIMIT_BUY}",
    ]
