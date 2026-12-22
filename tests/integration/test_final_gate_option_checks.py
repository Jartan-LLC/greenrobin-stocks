"""The final gate's option checks, offline: the read-only option reads and the later XSP orders.

The read-only checks find options with their market data across a batch, check a finder's
results, read an index chain and read the order list's ``account_numbers`` filter. The XSP
orders after the buy limit by option id are the buy limit by contract, the buy limit with the
quantity ``"1.0"``, the stop-limit buy and the debit spread; the SPX spreads, the one off the
tick that the library refuses included, are ``test_final_gate_spreads.py``'s. Every run takes
``final_gate_setup``'s collaborators and ``final_gate_scenario``'s answers, as the run core's
tests do; each test asserts its own steps' lines only.
"""

import dataclasses
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, cast

import httpx2
import pytest

from greenrobin_stocks import Client, NoTradableChain, QuotedOption, UnknownSymbol
from greenrobin_stocks._models.base import build
from greenrobin_stocks._options._lookups.models import OptionInstrument
from greenrobin_stocks._options._quotes.models import OptionQuote
from tests.conftest import HttpMock
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.option_reads import (
    Contract,
    contract_of,
    finder_by_strike,
    market_data_batches,
)
from tests.integration.final_gate.output import SCREEN_CLOSE
from tests.integration.final_gate.picks import LEG_WHY
from tests.integration.final_gate.run import FAILED_EXIT, RunArguments, run
from tests.integration.final_gate.safeguards import (
    TOO_NEAR,
    PriceSide,
    Quote,
    Session,
    far_enough,
)
from tests.integration.final_gate.spread_prices import (
    NO_TICK,
    SpreadTicks,
    spread_price,
)
from tests.integration.final_gate.spreads import SPREAD_RULES
from tests.integration.final_gate.steps import (
    EQUITY_OPTION_BUY,
    INDEX_OPTION_STEPS,
    OPTION_READ_STEPS,
    STEPS,
    XSP_BUY,
    XSP_DEBIT_SPREAD,
)
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FINAL_GATE_READ_OUTCOMES,
    FINAL_GATE_REFUSED_KEYS,
    FINAL_GATE_SPX_MULTILEG,
    FINAL_GATE_XSP_CHAIN_ID,
    FINAL_GATE_XSP_EXPIRATION,
    FINAL_GATE_XSP_ID,
    FINAL_GATE_XSP_KEYS,
    FINAL_GATE_XSP_OTHER_IDS,
    FINAL_GATE_XSP_SPREAD_ID,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenario,
    FinalGateScenarioFactory,
    cancelled_ids,
    final_gate_order_keys,
)

pytestmark = pytest.mark.unit

API = "https://api.robinhood.com"
OPTION_ORDERS_URL = f"{API}/options/orders/"
MARKET_DATA_URL = f"{API}/marketdata/options/"
XSP_URL = f"{API}/options/instruments/{FINAL_GATE_XSP_ID}/"
SPREAD_URL = f"{API}/options/instruments/{FINAL_GATE_XSP_SPREAD_ID}/"
APPROVE = f"{APPROVAL_WORD}\n"
APPROVE_ALL = APPROVE * 30
RESTED = "rested, cancel confirmed"
XSP_RESTED = "rested (state confirmed), cancel confirmed"
SPREAD_RESTED = f"{XSP_RESTED}, price kept: yes"
HELD_NOTE = "it is held for 30 seconds after it rests, then cancelled"
CONTRACT_BUY, QUANTITY_BUY, STOP_LIMIT = FINAL_GATE_XSP_KEYS[:3]
SPREAD = "XSP debit spread"
RESTING_XSP = (CONTRACT_BUY, QUANTITY_BUY, STOP_LIMIT, SPREAD)
"""The later XSP orders; ``test_final_gate_spreads.py`` covers the SPX spreads among them."""
LINES = {
    CONTRACT_BUY: XSP_RESTED,
    QUANTITY_BUY: XSP_RESTED,
    STOP_LIMIT: XSP_RESTED,
    SPREAD: SPREAD_RESTED,
}
"""Each later XSP order's line when it rests."""
READS = tuple(FINAL_GATE_READ_OUTCOMES)
SCREENS_BEFORE_XSP = 9 + 4
"""A default run's screens before the XSP orders': the resting orders' and the round trips'
buys and sells. #90's check skips with no screen, and the deposit with no link."""

XSP_STOP = "0.29"
"""One and a half times the XSP contract's 0.19 ask, 0.285, ceiled to its 0.01 tick."""
XSP_MOST = {
    CONTRACT_BUY: "6.000000",
    QUANTITY_BUY: "6.000000",
    STOP_LIMIT: "29.000000",
    SPREAD: "3.000000",
}
"""The most each order can cost: its price times the multiplier of 100."""


@dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run: its collaborators and exit code, and the scenario it ran."""

    scenario: FinalGateScenario

    def screen(self, name: str) -> list[str]:
        """The approval screen of ``name``'s order, from its step line to its close."""
        rest = self.lines[self.lines.index(f"step: {name}") :]
        return rest[: rest.index(SCREEN_CLOSE)]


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


def option_orders(http: HttpMock) -> dict[str, list[Mapping[str, Any]]]:
    """Each option order request's body, by the order the scenario answers it as."""
    sent = [
        call.request
        for call in http.calls
        if call.request.method == "POST"
        and str(call.request.url).split("?", 1)[0] == OPTION_ORDERS_URL
    ]
    found: dict[str, list[Mapping[str, Any]]] = {}
    for request, key in zip(sent, final_gate_order_keys(sent), strict=True):
        found.setdefault(key, []).append(json.loads(request.content))
    return found


def read_checks_requests(http: HttpMock) -> list[httpx2.Request]:
    """The read-only checks' requests: from the market-data check's first, its ``indexes/``
    read, to the account-filter check's last, its history read naming the gate account.

    The picks read ``indexes/`` too, before any order, so the checks' first read is the first
    ``indexes/`` read after the first request that isn't a GET, a resting order's.
    """
    requests = [call.request for call in http.calls]
    ordered = next(index for index, r in enumerate(requests) if r.method != "GET")
    first = next(
        index for index, r in enumerate(requests) if index > ordered and r.url.path == "/indexes/"
    )
    last = next(
        index
        for index, r in enumerate(requests)
        if r.method == "GET"
        and r.url.path == "/options/orders/"
        and "," not in r.url.params.get("account_numbers", ",")
        and r.url.params.get("account_numbers", "") != ""
    )
    return requests[first : last + 1]


def test_the_read_only_checks_come_after_the_tax_lot_sell_right_before_the_equity_option() -> None:
    reads = [step for step in STEPS if step in OPTION_READ_STEPS]
    names = [step.name for step in STEPS]

    assert tuple(step.name for step in reads) == READS
    assert names[names.index(READS[-1]) + 1] == EQUITY_OPTION_BUY.name
    assert names[names.index(READS[0]) - 1] == "tax-lot limit sell"
    assert all(step.session is Session.NONE for step in reads)


def test_the_later_xsp_orders_follow_the_xsp_buy_limit_in_regular_hours_and_end_the_table() -> None:
    names = [step.name for step in STEPS]

    assert names[names.index(XSP_BUY.name) :] == [XSP_BUY.name, *FINAL_GATE_XSP_KEYS]
    later = [step for step in STEPS if step.name in FINAL_GATE_XSP_KEYS]
    assert all(step in INDEX_OPTION_STEPS for step in later)
    assert all(step.session is Session.REGULAR for step in later)


def test_the_read_only_checks_print_counts_only_with_no_screen_and_gets_only(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    for name, outcome in FINAL_GATE_READ_OUTCOMES.items():
        assert ran.outcome(name) == outcome, name
        assert not ran.screened(name), name
    assert {request.method for request in read_checks_requests(http)} == {"GET"}
    assert ran.code == 0


def test_the_market_data_check_crosses_one_batch_of_17(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    start(final_gate_setup, final_gate_scenario)

    batches = [
        len(call.request.url.params["instruments"].split(","))
        for call in http.calls
        if call.request.url.path == "/marketdata/options/"
        and any(
            option_id in call.request.url.params["instruments"]
            for option_id in FINAL_GATE_XSP_OTHER_IDS
        )
    ]
    # The check's two batches: every option of the contract's expiration and type; the SPX
    # pick's batch holds no XSP option
    assert batches[:2] == [17, 3]


def test_the_market_data_check_says_so_when_its_options_fit_in_one_batch(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    puts = {option_id: {"type": "put"} for option_id in FINAL_GATE_XSP_OTHER_IDS[:3]}

    ran = start(final_gate_setup, final_gate_scenario, options=puts)

    assert ran.outcome("option market data batches") == (
        "17 options in 1 market-data request, batch size not crossed"
    )


def test_a_read_only_check_that_fails_prints_its_failure_and_the_run_goes_on(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN the second XSP index read refused, which the market-data check sends after the
    # spread pick's chain read; the scenario's answer follows it
    index = {"symbol": "XSP", "tradable_chain_ids": [FINAL_GATE_XSP_CHAIN_ID]}
    http.get(f"{API}/indexes/", query={"symbol": "XSP"}, json={"results": [index], "next": None})
    http.get(f"{API}/indexes/", query={"symbol": "XSP"}, json={"detail": "x"}, status=400)

    ran = start(final_gate_setup, final_gate_scenario)

    assert ran.outcome("option market data batches") == "failed, RequestRefusedError, status 400"
    for name in READS[1:]:
        assert ran.outcome(name) == FINAL_GATE_READ_OUTCOMES[name], name
    assert ran.outcome(EQUITY_OPTION_BUY.name) == RESTED
    assert ran.code == 0


def test_the_account_filter_check_names_two_accounts_and_shows_a_refusal_by_status(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    http.get(OPTION_ORDERS_URL, query={"account_numbers": ""}, json={"detail": "x"}, status=400)

    ran = start(final_gate_setup, final_gate_scenario)

    assert ran.outcome("option orders account filter") == (
        "blank: refused, status 400; "
        "two named: 4 orders of 2 accounts, 0 of other accounts; history: 2 orders"
    )
    gate, other = FINAL_GATE_ACCOUNTS[1], FINAL_GATE_ACCOUNTS[0]
    filters = [
        call.request.url.params.get("account_numbers")
        for call in http.calls
        if call.request.url.path == "/options/orders/" and call.request.method == "GET"
    ]
    assert filters == ["", f"{gate.number},{other.number}", gate.number]


def test_with_one_account_the_account_filter_check_skips_its_two_account_read(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, accounts=(FINAL_GATE_ACCOUNTS[1],))

    assert ran.outcome("option orders account filter") == (
        "blank: 2 orders of 1 account; two named: skipped, fewer than two accounts; "
        "history: 2 orders"
    )


def test_the_finder_check_counts_each_result_off_the_strike_or_the_type() -> None:
    # GIVEN a finder answering one option on the strike asked and one off it
    def quoted(strike: str, option_type: str) -> QuotedOption:
        option = build(OptionInstrument, {"strike_price": strike, "type": option_type})
        return QuotedOption(option, build(OptionQuote, {}))

    class Finder:
        def find_options_by_strike(self, *_args: object, **_kwargs: object) -> list[QuotedOption]:
            return [quoted("600", "call"), quoted("605", "call"), quoted("600", "put")]

    contract = Contract("XSP", FINAL_GATE_XSP_EXPIRATION, Decimal(600), "call")

    assert finder_by_strike(cast("Client", Finder()), contract) == (
        "3 options, 2 off the strike or type"
    )


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        pytest.param(UnknownSymbol("XSP"), "symbol unknown", id="unknown-symbol"),
        pytest.param(NoTradableChain("XSP"), "no tradable chain", id="no-tradable-chain"),
    ],
)
@pytest.mark.parametrize("check", [market_data_batches, finder_by_strike])
def test_a_finder_entry_in_the_symbols_place_is_worded_as_what_it_marks(
    check: Callable[[Client, Contract], str],
    entry: UnknownSymbol | NoTradableChain,
    expected: str,
) -> None:
    # GIVEN finders that give the symbol's marker in place of its options
    class Finder:
        def find_options_by_expiration(self, *_args: object, **_kwargs: object) -> list[object]:
            return [entry]

        def find_options_by_strike(self, *_args: object, **_kwargs: object) -> list[object]:
            return [entry]

    contract = Contract("XSP", FINAL_GATE_XSP_EXPIRATION, Decimal(600), "call")

    assert check(cast("Client", Finder()), contract) == expected


def contract_record(option_type: str | None) -> OptionInstrument:
    fields = {
        "chain_symbol": "XSP",
        "expiration_date": FINAL_GATE_XSP_EXPIRATION,
        "strike_price": "600.0000",
        "type": option_type,
    }
    return build(OptionInstrument, fields)


@pytest.mark.parametrize("option_type", ["call", "put"])
def test_a_records_contract_takes_its_type_as_the_finders_name_it(
    option_type: Literal["call", "put"],
) -> None:
    contract = Contract("XSP", FINAL_GATE_XSP_EXPIRATION, Decimal(600), option_type)

    assert contract_of(contract_record(option_type)) == contract


@pytest.mark.parametrize("option_type", [None, "CALL", "straddle"])
def test_a_record_without_a_call_or_put_type_has_no_contract(option_type: str | None) -> None:
    assert contract_of(contract_record(option_type)) is None


def test_the_later_xsp_orders_each_rest_through_its_screen_and_are_cancelled_at_once(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    sent = option_orders(http)
    for name in RESTING_XSP:
        assert ran.outcome(name) == LINES[name], name
        screen = ran.screen(name)
        assert f"most it can cost: {XSP_MOST[name]}" in screen, name
        note = HELD_NOTE if name == SPREAD else "it is cancelled at once after it rests"
        assert note in screen, name
        assert len(sent[name]) == 1, name
    placed_keys = [key for key in FINAL_GATE_XSP_KEYS if key not in FINAL_GATE_REFUSED_KEYS]
    ids = [ran.scenario.order_ids[key] for key in ("XSP buy limit", *placed_keys)]
    assert cancelled_ids(http)[-len(ids) :] == ids
    assert ran.code == 0


def test_the_buy_limit_by_contract_looks_the_contract_up_and_sends_half_the_bid(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    (body,) = option_orders(http)[CONTRACT_BUY]
    assert body["legs"][0]["option"] == XSP_URL
    assert (body["price"], body["trigger"], body["type"]) == ("0.06", "immediate", "limit")
    searches = [
        dict(call.request.url.params)
        for call in http.calls
        if call.request.url.path == "/options/instruments/"
        and "strike_price" in str(call.request.url)
    ]
    assert {
        "expiration_dates": FINAL_GATE_XSP_EXPIRATION,
        "strike_price": "600",
        "type": "call",
    }.items() <= searches[-1].items()
    assert ran.outcome(CONTRACT_BUY) == XSP_RESTED


def test_the_stop_limit_buy_puts_its_stop_and_limit_at_one_and_a_half_times_the_ask(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    start(final_gate_setup, final_gate_scenario)

    (body,) = option_orders(http)[STOP_LIMIT]
    assert (body["trigger"], body["stop_price"], body["price"]) == ("stop", XSP_STOP, XSP_STOP)
    assert body["legs"][0]["option"] == XSP_URL
    quote = Quote(Decimal("0.12"), Decimal("0.19"))
    assert far_enough(PriceSide.ABOVE, Decimal(XSP_STOP), quote) is None


def test_the_debit_spread_buys_one_leg_sells_the_other_at_half_the_spreads_bid(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    start(final_gate_setup, final_gate_scenario)

    (body,) = option_orders(http)[SPREAD]
    legs = [(leg["side"], leg["position_effect"], leg["option"]) for leg in body["legs"]]
    assert legs == [("buy", "open", XSP_URL), ("sell", "open", SPREAD_URL)]
    # The spread's bid is 0.12 less 0.05; half of 0.07 floored to the cent
    assert (body["direction"], body["price"]) == ("debit", "0.03")


def test_the_debit_spread_is_priced_on_its_chains_coarser_multi_leg_tick(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN legs on a cent and a chain whose multi-leg tick is five cents, and a spread bid of
    # 0.32 less 0.05, 0.27, half of which floors to 0.13 in cents
    quotes = {FINAL_GATE_XSP_ID: ("0.32", "0.39"), FINAL_GATE_XSP_SPREAD_ID: ("0.03", "0.05")}

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        xsp_multileg=FINAL_GATE_SPX_MULTILEG,
        option_quotes=quotes,
    )

    # THEN the price floors to the multi-leg tick, which the library holds it to, and its most
    # cost counts no re-price above it
    (body,) = option_orders(http)[SPREAD]
    assert body["price"] == "0.10"
    assert "most it can cost: 10.000000" in ran.screen(SPREAD)


def test_a_debit_spread_whose_far_price_floors_to_zero_on_its_multi_leg_tick_is_skipped(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN the spread's far price 0.03, under the chain's five-cent multi-leg tick
    ran = start(final_gate_setup, final_gate_scenario, xsp_multileg=FINAL_GATE_SPX_MULTILEG)

    assert ran.outcome(SPREAD) == f"skipped, {TOO_NEAR}"
    assert not ran.screened(SPREAD)
    assert SPREAD not in option_orders(http)


def test_a_spread_priced_where_a_schedule_gives_no_tick_is_skipped_at_its_send(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN the XSP spread's rule pricing without its tick check, and a chain with no
    # multi-leg tick
    def unticked_price(quote: Quote, _ticks: SpreadTicks) -> Decimal | str:
        return spread_price(quote)

    unticked = dataclasses.replace(SPREAD_RULES[XSP_DEBIT_SPREAD], price=unticked_price)
    monkeypatch.setitem(SPREAD_RULES, XSP_DEBIT_SPREAD, unticked)

    ran = start(final_gate_setup, final_gate_scenario, xsp_multileg=None)

    # THEN its cost can't count a re-price, so it is skipped before its screen
    assert ran.outcome(SPREAD) == f"skipped, {NO_TICK}"
    assert not ran.screened(SPREAD)
    assert SPREAD not in option_orders(http)


def test_a_debit_spread_whose_chain_gives_no_multi_leg_tick_is_skipped_with_no_screen(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, xsp_multileg=None)

    assert ran.outcome(SPREAD) == "skipped, no quote"
    assert not ran.screened(SPREAD)
    assert SPREAD not in option_orders(http)
    assert ran.code == 0


@pytest.mark.parametrize(
    ("name", "option_quotes", "outcome"),
    [
        pytest.param(
            CONTRACT_BUY,
            {FINAL_GATE_XSP_ID: (None, "0.19")},
            "skipped, no quote",
            id="by-contract-no-bid",
        ),
        pytest.param(
            STOP_LIMIT,
            {FINAL_GATE_XSP_ID: ("0.12", None)},
            "skipped, no quote",
            id="stop-limit-no-ask",
        ),
        pytest.param(
            SPREAD,
            {FINAL_GATE_XSP_SPREAD_ID: ("0.10", "0.12")},
            "skipped, too near the market",
            id="spread-without-a-debit",
        ),
        pytest.param(
            SPREAD,
            {FINAL_GATE_XSP_SPREAD_ID: ("0.10", "0.11")},
            "skipped, too near the market",
            id="spread-bid-under-two-cents",
        ),
    ],
)
def test_a_later_xsp_order_its_safeguards_refuse_is_skipped_with_no_screen(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    name: str,
    option_quotes: dict[str, tuple[str | None, str | None]],
    outcome: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, option_quotes=option_quotes)

    assert ran.outcome(name) == outcome
    assert not ran.screened(name)
    assert name not in option_orders(http)
    assert ran.code == 0


@pytest.mark.parametrize("declined", RESTING_XSP)
def test_a_declined_later_xsp_order_sends_nothing_and_the_next_one_goes_on(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    declined: str,
) -> None:
    # GIVEN every screen approved but the declined order's
    position = FINAL_GATE_XSP_KEYS.index(declined)
    typed = APPROVE * (SCREENS_BEFORE_XSP + 1 + position) + "no\n" + APPROVE_ALL

    ran = start(final_gate_setup, final_gate_scenario, typed)

    assert ran.screened(declined)
    assert ran.outcome(declined) == "declined"
    assert declined not in option_orders(http)
    for name in RESTING_XSP:
        if name != declined:
            assert ran.outcome(name) == LINES[name], name
    assert ran.code == 0


def test_a_rejected_later_xsp_order_stops_the_run_and_places_no_later_one(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    refusal = FinalGateRefusal(400, {"detail": ["stop-limit refused"]})

    ran = start(final_gate_setup, final_gate_scenario, answers={STOP_LIMIT: refusal})

    assert ran.outcome(STOP_LIMIT) == "rejected, RequestRefusedError, status 400"
    assert ran.outside[-1] == f"stopped at {STOP_LIMIT}: RequestRefusedError, status 400"
    assert ran.outcome(CONTRACT_BUY) == XSP_RESTED
    assert SPREAD not in option_orders(http)
    assert ran.code == FAILED_EXIT


def test_the_later_xsp_orders_are_held_back_with_an_order_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN the fractional round trip's sell declined, so its bought quantity stays unsold
    typed = APPROVE * (SCREENS_BEFORE_XSP - 1) + "no\n" + APPROVE_ALL

    ran = start(final_gate_setup, final_gate_scenario, typed)

    assert ran.outcome("fractional round trip") == "declined"
    for name in ("XSP buy limit", *FINAL_GATE_XSP_KEYS):
        assert ran.outcome(name) == "skipped, round trip unfinished or order open", name
    assert option_orders(http).keys() == {"equity option limit buy"}


def test_an_xsp_spread_option_not_on_xsp_stops_before_any_order(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        options={FINAL_GATE_XSP_SPREAD_ID: {"chain_symbol": "SPY"}},
    )

    assert ran.outside[1] == "stopped at XSP buy limit: XSP spread option is not an option on XSP"
    assert [call for call in http.calls if call.request.method != "GET"] == []
    assert ran.code == FAILED_EXIT


def test_an_unnamed_spread_option_is_the_nearest_further_strike_that_prices_the_spread(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN the XSP option's 600 at 0.12/0.13, and the strikes past it: 605 (bid 0.03, ask
    # 0.05), then 610 and up
    narrow = {FINAL_GATE_XSP_ID: ("0.12", "0.13")}
    scenario = final_gate_scenario(option_quotes=narrow)
    arguments = dataclasses.replace(scenario.arguments, xsp_spread_option_id=None)

    ran = start(final_gate_setup, final_gate_scenario, arguments=arguments, option_quotes=narrow)

    # THEN 605 is picked: 0.12 less its ask of 0.05 leaves the spread a bid of 0.07, and 0.04
    # with each leg's quote moved against it by its width
    assert (
        f"XSP spread option: XSP {FINAL_GATE_XSP_EXPIRATION} call 605, bid 0.03, ask 0.05"
        f" ({LEG_WHY})"
    ) in ran.confirmation
    (body,) = option_orders(http)[SPREAD]
    assert [leg["option"] for leg in body["legs"]] == [XSP_URL, SPREAD_URL]
    assert ran.outcome(SPREAD) == SPREAD_RESTED
    assert ran.code == 0
