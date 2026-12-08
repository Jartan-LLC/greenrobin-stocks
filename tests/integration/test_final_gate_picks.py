"""The final-gate tool's picks: the rule on built chains, and a run that picks, offline.

The rule's functions run on options built from planted records. The runs take
``final_gate_scenario``'s XSP chain, whose market data carries a delta only where a test
plants one, with the XSP roles left unnamed.
"""

import dataclasses
import datetime
from collections.abc import Sequence
from decimal import Decimal
from typing import Any, cast

import pytest

from greenrobin_stocks import (
    Client,
    FullLoginRequiredError,
    QuotedOption,
    RequestRefusedError,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options._lookups.models import OptionInstrument
from greenrobin_stocks._options._quotes.models import OptionQuote
from tests.conftest import HttpMock
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.option_reads import contract_of
from tests.integration.final_gate.picks import (
    CALL_WHY,
    COST_CAP,
    DAYS_OUT,
    LEG_WHY,
    MIN_BID,
    NO_BOUGHT_QUOTE,
    NO_CALL,
    far_call,
    nearest_expiration,
    off_tick_pair,
    pick_call,
    pick_leg,
    pick_off_tick_pair,
    spread_leg,
)
from tests.integration.final_gate.run import NO_XSP_OPTION, RunArguments, run
from tests.integration.final_gate_offline import (
    FINAL_GATE_XSP_EXPIRATION,
    FINAL_GATE_XSP_ID,
    FINAL_GATE_XSP_OTHER_IDS,
    FINAL_GATE_XSP_SPREAD_ID,
    FinalGateFactory,
    FinalGateRun,
    FinalGateScenarioFactory,
    non_gets,
)

pytestmark = pytest.mark.unit

API = "https://api.robinhood.com"
TODAY = datetime.date(2026, 1, 2)
APPROVE_ALL = f"{APPROVAL_WORD}\n" * 20
CENT = Decimal("0.01")
ASK_AT_CAP = COST_CAP / 100
"""The ask at which one contract of multiplier 100 costs the cap."""
XSP_ORDERS = (
    "XSP buy limit",
    "XSP buy limit by contract",
    "XSP stop-limit buy",
    "XSP debit spread",
)
XSP_READS = ("option market data batches", "option finder by strike and type", "index chain")


def quoted(  # noqa: PLR0913 -- one keyword per field a test varies
    strike: str,
    bid: str | None,
    ask: str | None,
    delta: str | None = "0.30",
    *,
    option_type: str = "call",
    multiplier: str = "100.0000",
    expiration: str = FINAL_GATE_XSP_EXPIRATION,
) -> QuotedOption:
    """An XSP option of one expiration at ``strike``, its id named after the strike.

    Its ``min_ticks`` are XSP's: a cent below the 3.00 cutoff, five cents at or above it.
    """
    option_id = f"0f{int(Decimal(strike)):06x}-0000-4000-8000-000000000000"
    option = build(
        OptionInstrument,
        {
            "id": option_id,
            "chain_symbol": "XSP",
            "expiration_date": expiration,
            "strike_price": strike,
            "type": option_type,
            "trade_value_multiplier": multiplier,
            "min_ticks": {"above_tick": "0.05", "below_tick": "0.01", "cutoff_price": "3.00"},
        },
    )
    quote = build(OptionQuote, {"bid_price": bid, "ask_price": ask, "delta": delta})
    return QuotedOption(option, quote)


def unquoted(strike: str, *, option_type: str = "call") -> QuotedOption:
    """An XSP option as :func:`quoted` builds it, with no market data yet."""
    return QuotedOption(quoted(strike, None, None, option_type=option_type).option, None)


def strike_of(found: QuotedOption | None) -> Decimal | None:
    return None if found is None else found.option.strike_price


def test_the_nearest_expiration_is_the_first_at_least_days_out_away() -> None:
    six, seven = (TODAY + datetime.timedelta(days=days) for days in (DAYS_OUT - 1, DAYS_OUT))
    later = TODAY + datetime.timedelta(days=30)

    assert nearest_expiration([later, six, seven], TODAY) == seven
    assert nearest_expiration([six], TODAY) is None


def test_far_call_takes_the_furthest_strike_the_rule_allows() -> None:
    found = [
        quoted("600", "0.80", "0.85", "0.45"),
        quoted("610", "0.30", "0.33", "0.25"),
        quoted("620", "0.19", "0.21", "0.15"),
    ]

    assert strike_of(far_call(found)) == Decimal(610)


@pytest.mark.parametrize(
    ("option", "allowed"),
    [
        pytest.param(quoted("610", str(MIN_BID), "0.25"), True, id="bid-at-the-floor"),
        pytest.param(quoted("610", "0.19", "0.25"), False, id="bid-under-the-floor"),
        pytest.param(quoted("610", "0.90", str(ASK_AT_CAP)), True, id="cost-at-the-cap"),
        pytest.param(quoted("610", "0.90", str(ASK_AT_CAP + CENT)), False, id="cost-over-the-cap"),
        pytest.param(
            quoted("610", "0.90", "1.50", multiplier="10.0000"), True, id="cost-by-its-multiplier"
        ),
        pytest.param(quoted("610", "0.30", None), False, id="no-ask"),
        pytest.param(quoted("610", "0.30", "0.33", "0.49"), True, id="delta-just-out"),
        pytest.param(quoted("610", "0.30", "0.33", "0.5"), False, id="delta-at-the-money"),
        pytest.param(quoted("610", "0.30", "0.33", None), False, id="no-delta"),
        pytest.param(quoted("610", "0.30", "0.33", option_type="put"), False, id="a-put"),
    ],
)
def test_far_call_allows_only_an_out_of_the_money_call_within_the_bid_floor_and_cost_cap(
    option: QuotedOption, allowed: bool
) -> None:
    assert (far_call([option]) is option) is allowed


def test_far_call_skips_a_call_with_no_market_data() -> None:
    assert strike_of(far_call([quoted("600", "0.80", "0.85", "0.45"), unquoted("610")])) == 600
    assert far_call([unquoted("610")]) is None


def test_spread_leg_is_the_nearest_further_strike_that_prices_the_spread() -> None:
    bought = quoted("600", "0.30", "0.33")
    found = [
        quoted("595", "0.40", "0.10"),
        bought,
        quoted("605", "0.25", "0.29"),
        quoted("615", "0.05", "0.10"),
        quoted("610", "0.20", "0.28"),
    ]

    # 605 leaves a spread bid of 0.01, half of which is under a cent; 610 leaves 0.02
    assert strike_of(spread_leg(found, bought)) == Decimal(610)


def test_spread_leg_of_a_put_is_further_down() -> None:
    bought = quoted("600", "0.30", "0.33", option_type="put")
    found = [
        quoted("605", "0.10", "0.12", option_type="put"),
        quoted("595", "0.10", "0.12", option_type="put"),
    ]

    assert strike_of(spread_leg(found, bought)) == Decimal(595)


def test_spread_leg_is_none_when_no_further_strike_prices_the_spread() -> None:
    bought = quoted("600", "0.30", "0.33")

    assert spread_leg([bought, quoted("605", "0.29", "0.29")], bought) is None


def test_spread_leg_skips_a_further_strike_with_no_market_data() -> None:
    bought = quoted("600", "0.30", "0.33")
    found = [bought, unquoted("605"), quoted("610", "0.20", "0.28")]

    assert strike_of(spread_leg(found, bought)) == Decimal(610)


class FoundOptions:
    """A client stand-in whose options-by-expiration read answers ``found``."""

    def __init__(self, found: Sequence[QuotedOption]) -> None:
        self.found = found

    def find_options_by_expiration(self, *args: Any, **kwargs: Any) -> list[QuotedOption]:
        return list(self.found)


def test_a_spread_whose_bought_leg_has_no_market_data_picks_no_leg_with_the_reason() -> None:
    bought = unquoted("600")
    found = [bought, quoted("610", "0.20", "0.28")]

    pick = pick_leg(cast("Client", FoundOptions(found)), "XSP spread option", bought.option)

    assert (pick.value, pick.why) == (None, f"no usable contract: {NO_BOUGHT_QUOTE}")
    assert spread_leg(found, bought) is None


class FailingChains:
    """A client stand-in whose chain and options reads raise ``error``."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def get_chains(self, symbol: str) -> Any:
        raise self.error

    def find_options_by_expiration(self, *args: object, **kwargs: object) -> Any:
        raise self.error


def pair_strikes(found: tuple[QuotedOption, QuotedOption] | None) -> tuple[Decimal | None, ...]:
    return () if found is None else tuple(strike_of(leg) for leg in found)


def test_the_off_tick_pair_is_the_narrowest_gap_whose_spread_prices_off_the_tick() -> None:
    # 600/601 bids 7.90, half 3.95 on the tick, so 3.94; 600/605 bids 8.40, also off the tick;
    # 601/605 bids 0.40, below the cutoff
    found = [
        quoted("600", "9.00", "9.20"),
        quoted("601", "1.00", "1.10"),
        quoted("605", "0.50", "0.60"),
    ]
    contract = contract_of(found[0].option)
    assert contract is not None

    assert pair_strikes(off_tick_pair(found, contract)) == (Decimal(600), Decimal(601))


def test_the_off_tick_pair_is_none_when_every_spread_prices_below_the_cutoff() -> None:
    found = [quoted("600", "0.80", "0.85"), quoted("605", "0.30", "0.33")]
    contract = contract_of(found[0].option)
    assert contract is not None

    assert off_tick_pair(found, contract) is None


def test_the_off_tick_pair_keeps_to_the_expiration_and_skips_unquoted_legs() -> None:
    # GIVEN the only qualifying 1-strike gap on another expiration, and 601 with no quote
    found = [
        quoted("600", "9.00", "9.20"),
        unquoted("601"),
        quoted("603", "1.00", "1.10"),
        quoted("700", "9.00", "9.20", expiration="2026-02-20"),
        quoted("701", "1.00", "1.10", expiration="2026-02-20"),
    ]
    contract = contract_of(found[0].option)
    assert contract is not None

    assert pair_strikes(off_tick_pair(found, contract)) == (Decimal(600), Decimal(603))


def test_a_failed_chain_read_picks_no_contract_with_its_error_kind() -> None:
    error = RequestRefusedError(method="GET", url=f"{API}/indexes/", status=404, body="")

    pick = pick_call(cast("Client", FailingChains(error)), "XSP option", "XSP", TODAY)

    assert (pick.value, pick.why) == (
        None,
        "no usable contract: read failed, RequestRefusedError, status 404",
    )


def test_a_failed_options_read_picks_neither_off_tick_leg_with_its_error_kind() -> None:
    error = RequestRefusedError(method="GET", url=f"{API}/options/", status=404, body="")
    roles = ("bought leg", "sold leg")

    picks = pick_off_tick_pair(
        cast("Client", FailingChains(error)), roles, quoted("600", "9.00", "9.20").option
    )

    assert [(pick.role, pick.value, pick.why) for pick in picks] == [
        (role, None, "no usable contract: read failed, RequestRefusedError, status 404")
        for role in roles
    ]


def test_a_session_that_cant_be_renewed_during_a_pick_is_raised() -> None:
    with pytest.raises(FullLoginRequiredError):
        pick_call(
            cast("Client", FailingChains(FullLoginRequiredError())), "XSP option", "XSP", TODAY
        )


@dataclasses.dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run of the scenario with the XSP roles unnamed."""


def start_unnamed(
    setup_factory: FinalGateFactory, scenario_factory: FinalGateScenarioFactory, **overrides: Any
) -> Ran:
    scenario = scenario_factory(**overrides)
    arguments: RunArguments = dataclasses.replace(
        scenario.arguments, xsp_option_id=None, xsp_spread_option_id=None
    )
    setup = setup_factory(APPROVE_ALL, confirm=APPROVAL_WORD)
    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    return Ran(setup, code)


def deltas(ids: Sequence[str], delta: str) -> dict[str, str]:
    return dict.fromkeys(ids, delta)


def test_an_unnamed_xsp_option_and_its_spread_leg_are_picked_and_traded(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN 600 the one call with a bid of at least 0.20; 605 and up bid 0.03 and less
    ran = start_unnamed(
        final_gate_setup,
        final_gate_scenario,
        option_quotes={FINAL_GATE_XSP_ID: ("0.24", "0.27")},
        option_deltas=deltas(
            (FINAL_GATE_XSP_ID, FINAL_GATE_XSP_SPREAD_ID, *FINAL_GATE_XSP_OTHER_IDS), "0.30"
        ),
    )

    contract = f"XSP {FINAL_GATE_XSP_EXPIRATION} call"
    assert f"XSP option: {contract} 600, bid 0.24, ask 0.27 ({CALL_WHY})" in ran.confirmation
    assert f"XSP spread option: {contract} 605, bid 0.03, ask 0.05 ({LEG_WHY})" in ran.confirmation
    for name in XSP_ORDERS:
        assert ran.outcome(name) == "rested, cancel confirmed", name
    sent = [str(request.content) for request in non_gets(http)]
    assert any(FINAL_GATE_XSP_ID in body and FINAL_GATE_XSP_SPREAD_ID in body for body in sent)
    assert ran.code == 0


def test_with_no_call_meeting_the_rule_the_xsp_steps_skip_with_the_reason(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN no option's market data with a delta, so none is known out of the money
    ran = start_unnamed(final_gate_setup, final_gate_scenario)

    reason = f"skipped, no usable contract: {NO_CALL}"
    assert f"XSP option: none (no usable contract: {NO_CALL})" in ran.confirmation
    assert f"XSP spread option: none (no usable contract: {NO_XSP_OPTION})" in ran.confirmation
    for name in (*XSP_ORDERS, *XSP_READS):
        assert ran.outcome(name) == reason, name
    option_posts = [r for r in non_gets(http) if r.url.path == "/options/orders/"]
    assert len(option_posts) == 1, "only the equity option limit buy"
