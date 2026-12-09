"""The final-gate tool's picks: the rule on built chains, and a run that picks, offline.

The rule's functions run on options built from planted records. The runs take
``final_gate_scenario``'s XSP chain, whose market data carries a delta only where a test
plants one, with the XSP roles left unnamed.
"""

import dataclasses
import datetime
import types
from collections.abc import Sequence
from decimal import Decimal
from typing import Any, cast

import pytest

from greenrobin_stocks import (
    Client,
    FullLoginRequiredError,
    OptionTickSchedule,
    QuotedOption,
    RequestRefusedError,
)
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options._lookups.models import OptionInstrument
from greenrobin_stocks._options._quotes.models import OptionQuote
from tests.conftest import HttpMock
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.picks import (
    CALL_WHY,
    COST_CAP,
    DAYS_OUT,
    LEG_WHY,
    MIN_BID,
    NO_BOUGHT_QUOTE,
    NO_CALL,
    NO_EXPIRATION,
    SCHEDULE_COST_CAP,
    far_call,
    nearest_expiration,
    off_tick_pair,
    pick_call,
    pick_leg,
    pick_spx_legs,
    schedule_pair,
    schedule_price,
    spread_leg,
    tradable_on_both,
)
from tests.integration.final_gate.run import NO_XSP_OPTION, RunArguments, run
from tests.integration.final_gate.safeguards import (
    Quote,
    most_option,
)
from tests.integration.final_gate.spread_prices import (
    SCHEDULE_HELD_PRICE,
    SCHEDULE_PRICE,
    SPREAD_TICK,
)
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
            quoted("610", "0.90", str(ASK_AT_CAP), multiplier="100.0100"),
            False,
            id="cost-a-cent-over-the-cap",
        ),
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
        quoted("610", "0.20", "0.21"),
    ]

    # 605 leaves a spread bid of 0.01, half of which is under a cent; 610 leaves 0.09, and 0.05
    # with each leg's quote moved against the spread by its width
    assert strike_of(spread_leg(found, bought)) == Decimal(610)


@pytest.mark.parametrize(
    ("sold", "picked"),
    [
        pytest.param(quoted("755", "0.17", "0.18"), False, id="no-bid-once-moved"),
        pytest.param(quoted("755", "0.16", "0.17"), False, id="a-cent-short-once-moved"),
        pytest.param(quoted("755", "0.15", "0.16"), True, id="a-cent-once-moved"),
    ],
)
def test_spread_leg_needs_a_price_with_each_legs_quote_moved_against_it_by_its_width(
    sold: QuotedOption, picked: bool
) -> None:
    # 754 and 755 as a live run picked them: a spread bid of 0.02, a price of 0.01
    bought = quoted("754", "0.20", "0.21")

    assert (spread_leg([bought, sold], bought) is sold) is picked


def test_spread_leg_moves_a_locked_legs_quote_by_a_cent() -> None:
    # A spread bid of 0.03 prices at 0.01, but once each quote moves a cent the bid is 0.01 and
    # its price under a cent
    bought = quoted("600", "0.20", "0.20")

    assert spread_leg([bought, quoted("605", "0.17", "0.17")], bought) is None


def test_spread_leg_passes_over_a_thin_spread_for_a_further_strike_with_headroom() -> None:
    bought = quoted("754", "0.20", "0.21")
    found = [bought, quoted("755", "0.17", "0.18"), quoted("757", "0.12", "0.13")]

    assert strike_of(spread_leg(found, bought)) == Decimal(757)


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
    found = [bought, unquoted("605"), quoted("610", "0.20", "0.21")]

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


SPX_TICKS = {"above_tick": "0.10", "below_tick": "0.05", "cutoff_price": "3.00"}
MULTILEG = build(
    OptionTickSchedule, {"above_tick": "0.05", "below_tick": "0.05", "cutoff_price": "3.00"}
)


def spx(strike: str, bid: str | None, ask: str | None, **fields: object) -> QuotedOption:
    """An SPX call at ``strike``, with SPX's leg ticks, tradable on both fields."""
    option = build(
        OptionInstrument,
        {
            "id": f"5f{int(Decimal(strike)):06x}-0000-4000-8000-000000000000",
            "chain_symbol": "SPX",
            "expiration_date": FINAL_GATE_XSP_EXPIRATION,
            "strike_price": strike,
            "type": "call",
            "trade_value_multiplier": "100.0000",
            "tradability": "tradable",
            "rhs_tradability": "tradable",
            "min_ticks": SPX_TICKS,
            **fields,
        },
    )
    return QuotedOption(option, build(OptionQuote, {"bid_price": bid, "ask_price": ask}))


def test_the_off_tick_pair_is_the_narrowest_gap_off_and_above_every_tick() -> None:
    # 5800/5805 bids 0.18, so 0.09, and 0.14 once moved, so 0.07; 5805/5810 bids 0.05, under
    # every tick's cent above it
    found = [spx("5800", "0.30", "0.32"), spx("5805", "0.10", "0.12"), spx("5810", "0.04", "0.05")]

    assert pair_strikes(off_tick_pair(found, MULTILEG)) == (Decimal(5800), Decimal(5805))


def test_the_off_tick_pair_passes_over_a_pair_above_the_cost_cap() -> None:
    # 5800/5805 prices 1.19, $119 a spread; 5795/5805 bids 0.28, so 0.14, $14
    found = [spx("5795", "0.40", "0.45"), spx("5800", "2.50", "2.60"), spx("5805", "0.10", "0.12")]

    assert pair_strikes(off_tick_pair(found, MULTILEG)) == (Decimal(5795), Decimal(5805))


@pytest.mark.parametrize(
    ("multiplier", "picked"),
    [
        pytest.param("100.0000", (Decimal(5800), Decimal(5805)), id="at-the-cap"),
        pytest.param("100.0100", (), id="a-cent-over"),
    ],
)
def test_the_off_tick_pair_holds_its_cost_cap_to_the_cent(
    multiplier: str, picked: tuple[Decimal, ...]
) -> None:
    # 5800/5805 bids 1.92, so 0.96, held to 1.00: $100 a spread, $100.01 at a multiplier of 100.01
    found = [
        spx("5800", "2.10", "2.12", trade_value_multiplier=multiplier),
        spx("5805", "0.16", "0.18"),
    ]

    assert pair_strikes(off_tick_pair(found, MULTILEG)) == picked


def test_of_equal_gaps_the_off_tick_pair_is_the_lowest_net_price() -> None:
    # 5800/5805 prices at 0.09 and 5805/5810 at 0.07; with the quotes moved, at 0.08 and 0.06
    found = [spx("5800", "0.40", "0.41"), spx("5805", "0.20", "0.21"), spx("5810", "0.05", "0.06")]

    assert pair_strikes(off_tick_pair(found, MULTILEG)) == (Decimal(5805), Decimal(5810))


def test_of_equal_gaps_and_prices_the_off_tick_pair_is_the_one_listed_first() -> None:
    # 5810/5815 and 5800/5805 each bid 0.18, so 0.09; 5805/5810 has no debit
    found = [
        spx("5810", "0.30", "0.32"),
        spx("5815", "0.10", "0.12"),
        spx("5800", "0.30", "0.32"),
        spx("5805", "0.10", "0.12"),
    ]

    assert pair_strikes(off_tick_pair(found, MULTILEG)) == (Decimal(5810), Decimal(5815))


def test_the_off_tick_pair_widens_past_the_adjacent_strike_when_no_adjacent_pair_prices() -> None:
    # 5800/5805 and 5805/5810 leave no debit or under a cent; 5800/5810 bids 0.18, so 0.09
    found = [spx("5800", "0.30", "0.32"), spx("5805", "0.13", "0.31"), spx("5810", "0.10", "0.12")]

    assert pair_strikes(off_tick_pair(found, MULTILEG)) == (Decimal(5800), Decimal(5810))


def test_the_off_tick_pair_passes_over_wide_legs_for_a_pair_with_headroom() -> None:
    # 5870/5875 as a live run picked them, deep in the money with markets 4.80 wide: a bid of
    # 0.20, so 0.09, but none once moved; 5900/5905 bids 0.27, so 0.13, and 0.19 moved, so 0.09
    found = [
        spx("5870", "1382.80", "1387.60"),
        spx("5875", "1377.80", "1382.60"),
        spx("5900", "0.60", "0.65"),
        spx("5905", "0.30", "0.33"),
    ]

    assert pair_strikes(off_tick_pair(found, MULTILEG)) == (Decimal(5900), Decimal(5905))


def test_the_off_tick_pair_needs_a_price_off_every_tick_once_each_quote_moves() -> None:
    # A bid of 0.18 prices at 0.09; moved by the bought leg's 0.05 and the sold leg's 0.02 it
    # bids 0.11, whose 0.05 is on the tick and 0.04 under it
    found = [spx("5800", "0.30", "0.35"), spx("5805", "0.10", "0.12")]

    assert off_tick_pair(found, MULTILEG) is None


def test_the_off_tick_pair_is_none_when_no_spread_prices_above_every_tick() -> None:
    found = [spx("5800", "0.15", "0.20"), spx("5805", "0.05", "0.06")]

    assert off_tick_pair(found, MULTILEG) is None


def test_the_off_tick_pair_skips_unquoted_legs() -> None:
    found = [spx("5800", "0.30", "0.32"), spx("5805", None, None), spx("5810", "0.10", "0.12")]
    found[1] = QuotedOption(found[1].option, None)

    assert pair_strikes(off_tick_pair(found, MULTILEG)) == (Decimal(5800), Decimal(5810))


def test_the_schedule_pair_is_the_narrowest_gap_whose_moved_spread_bids_twice_the_price() -> None:
    # 5700/5710 bids 9.80 and 9.40 once moved, at least 6.20; 5800/5805 bids 0.18; 5710/5800
    # bids more but at a wider gap
    found = [
        spx("5700", "110.00", "110.20"),
        spx("5710", "100.00", "100.20"),
        spx("5800", "0.30", "0.32"),
        spx("5805", "0.10", "0.12"),
    ]

    assert pair_strikes(schedule_pair(found, MULTILEG)) == (Decimal(5700), Decimal(5710))


def test_the_schedule_pair_passes_over_a_pair_that_prices_only_with_the_quotes_unmoved() -> None:
    # 5700/5705 bids 6.20, but 5.60 once each leg moves its 0.30; 5700/5710 bids 9.90, 9.50 moved
    found = [
        spx("5700", "110.00", "110.30"),
        spx("5705", "103.50", "103.80"),
        spx("5710", "100.00", "100.10"),
    ]

    assert pair_strikes(schedule_pair(found, MULTILEG)) == (Decimal(5700), Decimal(5710))


def test_the_schedule_pair_passes_over_a_pair_above_its_cost_cap() -> None:
    # A multiplier of 101 makes a $3.10 hold cost $313.10, over the $310 cap; 5710/5720's legs
    # have 100
    found = [
        spx("5700", "110.00", "110.20", trade_value_multiplier="101.0000"),
        spx("5710", "100.00", "100.20"),
        spx("5720", "90.00", "90.20"),
    ]

    assert pair_strikes(schedule_pair(found, MULTILEG)) == (Decimal(5710), Decimal(5720))


def test_of_equal_gaps_the_schedule_pair_has_the_highest_moved_bid() -> None:
    # 5700/5710 bids 9.40 moved and 5710/5720 bids 9.50 moved
    found = [
        spx("5700", "110.00", "110.20"),
        spx("5710", "100.00", "100.20"),
        spx("5720", "90.10", "90.20"),
    ]

    assert pair_strikes(schedule_pair(found, MULTILEG)) == (Decimal(5710), Decimal(5720))


def test_the_schedule_pair_is_none_when_no_spread_bids_twice_the_price() -> None:
    found = [spx("5800", "0.30", "0.32"), spx("5805", "0.10", "0.12")]

    assert schedule_pair(found, MULTILEG) is None


def test_the_schedule_cap_takes_the_held_price_at_a_multiplier_of_100_not_a_cent_more() -> None:
    hundred = Decimal(100)

    assert most_option(SCHEDULE_HELD_PRICE, Decimal(1), hundred) <= SCHEDULE_COST_CAP
    assert most_option(SCHEDULE_HELD_PRICE + SPREAD_TICK, Decimal(1), hundred) > SCHEDULE_COST_CAP
    assert SCHEDULE_PRICE < SCHEDULE_HELD_PRICE


@pytest.mark.parametrize(
    ("bought_multiplier", "sold_multiplier", "expected"),
    [
        pytest.param("100.0000", "100.0000", Decimal("3.05"), id="at-the-cap"),
        pytest.param("101.0000", "100.0000", "costs more than $310.00", id="bought-over"),
        # The $3.10 hold costs $310.00992 at a multiplier of 100.0032, less than a cent over
        pytest.param("100.0032", "100.0000", "costs more than $310.00", id="under-a-cent-over"),
        pytest.param("100.0000", "101.0000", "costs more than $310.00", id="sold-over"),
    ],
)
def test_the_schedule_price_is_refused_over_its_cost_cap(
    bought_multiplier: str, sold_multiplier: str, expected: Decimal | str
) -> None:
    bought = spx("5700", "110.00", "110.20", trade_value_multiplier=bought_multiplier).option
    sold = spx("5710", "100.00", "100.20", trade_value_multiplier=sold_multiplier).option
    quote = Quote(Decimal("9.80"), Decimal("10.20"))

    assert schedule_price(quote, bought, sold, MULTILEG) == expected


@pytest.mark.parametrize(
    ("fields", "tradable"),
    [
        pytest.param({}, True, id="both-tradable"),
        pytest.param({"rhs_tradability": "untradable"}, False, id="not-on-robinhood"),
        pytest.param({"tradability": "position_closing_only"}, False, id="closing-only"),
        pytest.param({"rhs_tradability": None}, False, id="unknown"),
    ],
)
def test_an_spx_leg_must_be_tradable_on_both_fields(
    fields: dict[str, object], tradable: bool
) -> None:
    assert tradable_on_both(spx("5800", "0.30", "0.35", **fields).option) is tradable


def test_a_failed_chain_read_picks_no_contract_with_its_error_kind() -> None:
    error = RequestRefusedError(method="GET", url=f"{API}/indexes/", status=404, body="")

    pick = pick_call(cast("Client", FailingChains(error)), "XSP option", "XSP", TODAY)

    assert (pick.value, pick.why) == (
        None,
        "no usable contract: read failed, RequestRefusedError, status 404",
    )


def test_a_failed_chain_read_picks_no_spx_leg_with_its_error_kind() -> None:
    error = RequestRefusedError(method="GET", url=f"{API}/options/", status=404, body="")
    off_tick = ("bought leg", "sold leg")
    at_schedule = ("$3.05 bought leg", "$3.05 sold leg")

    legs = pick_spx_legs(cast("Client", FailingChains(error)), off_tick, at_schedule, TODAY)

    assert legs.multileg is None
    assert [(pick.role, pick.value, pick.why) for pick in (*legs.pair, *legs.schedule)] == [
        (role, None, "no usable contract: read failed, RequestRefusedError, status 404")
        for role in (*off_tick, *at_schedule)
    ]


class NearChain:
    """A client stand-in whose SPX chain lists only an expiration under the days-out floor."""

    def get_chains(self, symbol: str) -> Any:
        return types.SimpleNamespace(
            symbol=symbol, expiration_dates=[TODAY], min_ticks_multileg=None
        )

    def find_options_by_expiration(self, *args: object, **kwargs: object) -> Any:
        raise AssertionError("no expiration qualifies, so no options are read")


def test_with_no_expiration_far_enough_no_spx_leg_is_picked() -> None:
    roles = ("bought leg", "sold leg")
    at_schedule = ("$3.05 bought leg", "$3.05 sold leg")

    legs = pick_spx_legs(cast("Client", NearChain()), roles, at_schedule, TODAY)

    assert legs.multileg is None
    assert [(pick.value, pick.why) for pick in (*legs.pair, *legs.schedule)] == [
        (None, f"no usable contract: {NO_EXPIRATION}")
    ] * 4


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
        outcome = ran.outcome(name)
        assert outcome is not None, name
        assert outcome.startswith("rested (state confirmed), cancel confirmed"), name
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
    assert not any(FINAL_GATE_XSP_ID in str(r.content) for r in option_posts)
