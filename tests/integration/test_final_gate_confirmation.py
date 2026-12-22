"""The final-gate tool's confirmation screen, shown once before any order, offline.

Each run takes ``final_gate_scenario``'s answers with every role named; the fake clock's
date in UTC, ``TODAY``, is the day the transfers listing is read for. The planned figures are
the ones the scenario's quotes give: each is the figure the step's own screen then shows and its
order then sends. The whole-run tests choose the sections whose orders the shared scenario
answers; the official API's and the products' stand-ins live in their own test modules.
"""

import dataclasses
import datetime
import re
import sys
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import BankTransfer, UnifiedTransfer
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.integration.final_gate.confirmation import (
    BANK_DEFAULT_PREFIX,
    CONFIRMATION_DECLINED,
    CONFIRMATION_PROMPT,
    NO_FIGURE,
    PLANNED_NOTE,
    PLANNED_PREFIX,
    ROUND_TRIP_BUDGET_PREFIX,
    TRANSFERS_PREFIX,
    todays_transfers,
)
from tests.integration.final_gate.gate import APPROVAL_WORD, UNCLEARABLE, UnclearableTerminal
from tests.integration.final_gate.run import FAILED_EXIT, run
from tests.integration.final_gate.selection import Selection, selecting
from tests.integration.final_gate.steps import GateSection
from tests.integration.final_gate.transfer_day import day_window, in_window
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FINAL_GATE_CRYPTO_QUOTE,
    FINAL_GATE_OPTION_ID,
    FINAL_GATE_STOCK,
    FINAL_GATE_XSP_ID,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenarioFactory,
    non_gets,
    placed,
    with_gate,
)

pytestmark = pytest.mark.unit

GATE = FINAL_GATE_ACCOUNTS[1]
APPROVE_ALL = f"{APPROVAL_WORD}\n" * 40
"""More approvals than any run here shows screens, the crypto orders' included."""
TODAY = "2023-11-14"
WITH_TRANSFERS = selecting(
    {GateSection.STOCK_ORDERS, GateSection.TRANSFERS}, "the sections the tests choose"
)
STOCK_ONLY = selecting({GateSection.STOCK_ORDERS}, "the sections the tests choose")
OPTIONS_ONLY = selecting({GateSection.OPTION_ORDERS}, "the sections the tests choose")
PLANNED = [
    "planned limit buy: price 0.2134, cash need 0.2134",
    "planned limit buy with trailing zeros: price 0.2134, cash need 0.2134",
    "planned limit sell: price 57.93, cash need none",
    "planned stop-loss sell: price 19.23, cash need none",
    "planned stop-limit buy: price 0.6588, cash need 0.6588",
    "planned trailing-stop sell: price none, cash need none",
    "planned extended-hours limit buy: price 0.2134, cash need 0.2134",
    "planned tax-lot limit sell: price 57.93, cash need none",
    "planned equity option limit buy: price 0.35, cash need 35.000000",
    "planned penny round trip: price none, cash need 0.4392",
    "planned fractional round trip: price none, cash need 1.00021237",
    "planned XSP buy limit: price 0.06, cash need 6.000000",
    "planned XSP buy limit by contract: price 0.06, cash need 6.000000",
    "planned XSP buy limit with quantity 1.0: price 0.06, cash need 6.000000",
    "planned XSP stop-limit buy: price 0.29, cash need 29.000000",
    "planned SPX debit spread on the tick: price 0.05, cash need 5.000000",
    "planned SPX debit spread off the tick: price 3.03, cash need 310.000000",
    "planned XSP debit spread: price 0.03, cash need 3.000000",
    "planned SPX debit spread at $3.05: price 3.05, cash need 310.000000",
]
"""The scenario's planned lines, in table order: a limit buy's price half the bid of 0.4268, a
sell's 1.5 times the held stock's ask of 38.62 or half its bid of 38.46, each buy's cash need
the most its own screen shows."""


@dataclasses.dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run, answered ``confirm`` at its confirmation screen."""


def start(
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    confirm: str = APPROVAL_WORD,
    *,
    account_number: str | None = None,
    selection: Selection | None = None,
    **overrides: Any,
) -> Ran:
    scenario = scenario_factory(**overrides)
    arguments = dataclasses.replace(
        scenario.arguments,
        account_number=account_number,
        selection=selection or scenario.arguments.selection,
    )
    setup = setup_factory(APPROVE_ALL, confirm=confirm)
    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    return Ran(setup, code)


NOON = datetime.datetime(2023, 11, 14, 12, tzinfo=datetime.UTC).timestamp()
"""A run at noon UTC on 2023-11-14, the New York day 2023-11-14."""


def transfer(amount: str, created_at: str | None, direction: str = "deposit") -> dict[str, object]:
    return {"amount": amount, "direction": direction, "state": "pending", "created_at": created_at}


def test_the_screen_shows_the_masked_account_its_day_trades_and_each_pick_before_any_order(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    screen = ran.confirmation
    assert screen[:2] == [
        "gate account: margin, option_level_3, {id}, the listing's default",
        "day trades: 1",
    ]
    assert f"resting and penny stock: {FINAL_GATE_STOCK} (given by --stock)" in screen
    assert f"equity option: {FINAL_GATE_OPTION_ID} (given by --option-id)" in screen
    assert screen[-1] == CONFIRMATION_PROMPT
    assert not any(GATE.number in line for line in screen)
    assert ran.lines.index(ran.confirmation[0]) < ran.lines.index("step: limit buy")
    assert ran.outside[0] == "account reads: margin, option_level_3, 1 day trades"


def test_a_gate_account_named_by_flag_is_shown_so(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, account_number=GATE.number)

    assert ran.confirmation[0] == "gate account: margin, option_level_3, {id}, named by --account"


def test_a_gate_account_other_than_the_default_names_the_default_the_bank_transfers_also_use(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    other = FINAL_GATE_ACCOUNTS[0]

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        account_number=other.number,
        selection=WITH_TRANSFERS,
    )

    assert (
        f"{BANK_DEFAULT_PREFIX}A1 (the listing's default); which account the money moves "
        "through isn't verified"
    ) in ran.confirmation


def test_a_default_gate_account_says_the_bank_transfers_use_it_and_their_routing_is_unverified(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, selection=WITH_TRANSFERS)

    assert (
        f"{BANK_DEFAULT_PREFIX}the gate account (the listing's default); which account the money "
        "moves through isn't verified"
    ) in ran.confirmation


def test_the_screen_has_no_bank_transfers_line_when_the_transfers_dont_run(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, account_number=FINAL_GATE_ACCOUNTS[0].number)

    assert not any(line.startswith(BANK_DEFAULT_PREFIX) for line in ran.confirmation)


@pytest.mark.parametrize("answer", ["no", "", " approved"])
def test_any_answer_but_approve_stops_the_run_with_nothing_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    answer: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, answer)

    assert ran.outside == [
        "account reads: margin, option_level_3, 1 day trades",
        f"stopped at confirmation: {CONFIRMATION_DECLINED}",
    ]
    assert ran.screens == []
    assert non_gets(http) == []
    assert ran.code == FAILED_EXIT


def test_a_windows_terminal_stops_the_run_at_the_confirmation_with_nothing_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a terminal on Windows, which can't drop input typed before a screen
    scenario = final_gate_scenario()
    setup = final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD)
    monkeypatch.setattr(setup.stdin, "fileno", lambda: 0)
    monkeypatch.setattr(sys, "platform", "win32")

    try:
        code = run(scenario.arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    except UnclearableTerminal:
        pytest.fail("the run raised instead of stopping")

    ran = Ran(setup, code)
    assert ran.outside[-1] == f"stopped at confirmation: {UNCLEARABLE}"
    assert ran.screens == []
    assert non_gets(http) == []
    assert ran.code == FAILED_EXIT


def test_todays_dollar_transfers_are_listed_and_others_left_out(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        selection=WITH_TRANSFERS,
        transfers=[
            transfer("1.00", f"{TODAY}T15:02:11.123456Z"),
            transfer("1.00", "2023-11-13T23:59:59Z", "withdraw"),
            transfer("5.00", f"{TODAY}T15:02:11Z"),
            transfer("1.00", f"{TODAY}T16:00:00Z", "withdraw"),
        ],
    )

    assert f"{TRANSFERS_PREFIX}deposit pending, withdraw pending" in ran.confirmation


def test_without_a_dollar_transfer_today_the_screen_has_no_transfers_line(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    assert not any(line.startswith(TRANSFERS_PREFIX) for line in ran.confirmation)


def test_a_failed_transfers_read_is_shown_by_its_error_kind(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        selection=WITH_TRANSFERS,
        transfers=FinalGateRefusal(404, {}),
    )

    assert f"{TRANSFERS_PREFIX}not read, RequestRefusedError, status 404" in ran.confirmation
    assert ran.outcome("limit buy") == "rested, cancel confirmed"


@pytest.mark.parametrize("created_at", [None])
def test_a_dollar_transfer_without_a_readable_time_counts_as_todays(created_at: str | None) -> None:
    found = build(BankTransfer, transfer("1.00", created_at))

    window = day_window(NOON)

    assert todays_transfers([found], [], {}, window) == "deposit pending"


# The run's day: from 04:00Z on its date at UTC-5, for 25 hours


@pytest.mark.parametrize(
    ("created_at", "inside"),
    [
        pytest.param("2023-11-14T03:59:59Z", False, id="before-04z"),
        pytest.param("2023-11-14T04:00:00Z", True, id="at-04z"),
        pytest.param("2023-11-15T04:59:59Z", True, id="the-next-day-before-05z"),
        pytest.param("2023-11-15T05:00:00Z", False, id="the-next-day-at-05z"),
        pytest.param("2023-11-14T04:30:00", True, id="zoneless-read-as-utc"),
        pytest.param("2023-11-13T04:30:00", False, id="zoneless-a-day-earlier"),
        pytest.param("2023-11-14T00:30:00-04:00", True, id="an-offset-converted"),
        pytest.param(None, True, id="absent-counts"),
        pytest.param("yesterday", True, id="unreadable-counts"),
    ],
)
def test_a_record_falls_in_the_runs_day_by_its_creation_time(
    created_at: str | None, inside: bool
) -> None:
    assert in_window(created_at, day_window(NOON)) is inside


def test_a_run_between_midnight_and_1am_new_york_summer_time_counts_the_day_before() -> None:
    # 04:30Z on 2023-07-11 is 00:30 EDT; the run's UTC-5 date is 2023-07-10
    late = datetime.datetime(2023, 7, 11, 4, 30, tzinfo=datetime.UTC).timestamp()

    start, end = day_window(late)

    assert (start.isoformat(), end.isoformat()) == (
        "2023-07-10T04:00:00+00:00",
        "2023-07-11T05:00:00+00:00",
    )


def unified(amount: str, created_at: str | None, **fields: object) -> UnifiedTransfer:
    record: dict[str, object] = {
        "transfer_type": "internal",
        "amount": amount,
        "state": "completed",
        "originating_account_id": GATE.number,
        "receiving_account_id": FINAL_GATE_ACCOUNTS[0].number,
        "created_at": created_at,
        **fields,
    }
    return build(UnifiedTransfer, record)


def test_todays_dollar_internal_transfers_follow_the_bank_ones_named_by_their_labels() -> None:
    labels = {account.number: f"A{index}" for index, account in enumerate(FINAL_GATE_ACCOUNTS)}
    bank = [build(BankTransfer, transfer("1.00", f"{TODAY}T15:00:00Z"))]
    internal = [
        unified("1.00", f"{TODAY}T15:30:00Z"),
        unified("1.00", f"{TODAY}T16:00:00Z", receiving_account_id="5QR00000", state=None),
        unified("2.00", f"{TODAY}T15:30:00Z"),
        unified("1.00", "2023-11-13T15:30:00Z"),
        unified("1.00", f"{TODAY}T15:30:00Z", transfer_type="deposit"),
    ]

    line = todays_transfers(bank, internal, labels, day_window(NOON))

    assert line == "deposit pending, internal completed, A1 to A0, internal unknown, A1 to unlisted"
    assert not any(account.number in str(line) for account in FINAL_GATE_ACCOUNTS)


def planned(screen: list[str]) -> list[str]:
    return [line for line in screen if line.startswith(PLANNED_PREFIX)]


def test_the_screen_plans_each_chosen_order_step_with_its_price_and_cash_need(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    screen = ran.confirmation
    note = screen.index(PLANNED_NOTE)
    assert screen[note + 1 : -1] == PLANNED
    assert ran.lines.index(screen[-1]) < ran.lines.index("step: limit buy")
    assert not any(GATE.number in line for line in screen)


def test_each_step_still_sends_what_its_own_screen_shows_after_the_plan(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    assert ran.outcome("limit buy") == "rested, cancel confirmed"
    assert ran.outcome("equity option limit buy") == "rested, cancel confirmed"
    assert ran.code == 0


@pytest.mark.parametrize(
    ("day_trades", "budget", "fractional"),
    [
        pytest.param(
            (1, 0),
            "2 stock round trips",
            "planned fractional round trip: price none, cash need 1.00021237",
            id="one-day-trade",
        ),
        pytest.param(
            (2, 0), "1 stock round trip", "planned fractional round trip: held", id="two-day-trades"
        ),
    ],
)
def test_the_round_trip_budget_is_what_the_day_trades_allow_and_a_trip_past_it_plans_as_held(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    day_trades: tuple[int, int],
    budget: str,
    fractional: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, accounts=with_gate(day_trades=day_trades))

    assert f"{ROUND_TRIP_BUDGET_PREFIX}{budget}" in ran.confirmation
    assert "planned penny round trip: price none, cash need 0.4392" in ran.confirmation
    assert fractional in ran.confirmation


def test_without_the_stock_orders_the_screen_has_no_round_trip_budget_and_no_stock_plan(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, selection=OPTIONS_ONLY)

    assert not any(line.startswith(ROUND_TRIP_BUDGET_PREFIX) for line in ran.confirmation)
    assert planned(ran.confirmation) == PLANNED[8:9] + PLANNED[11:]
    assert not any(FINAL_GATE_STOCK in str(call.request.url) for call in http.calls)


def test_a_section_not_chosen_has_no_planned_line_and_none_of_its_reads(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, selection=STOCK_ONLY)

    assert planned(ran.confirmation) == PLANNED[:8] + PLANNED[9:11]
    assert not any(FINAL_GATE_OPTION_ID in str(call.request.url) for call in http.calls)
    # The read-only option checks, which every run makes, read the XSP option's chain only.
    assert not any(
        f"marketdata/options/{FINAL_GATE_XSP_ID}" in str(call.request.url) for call in http.calls
    )


def test_a_refused_quote_read_is_the_steps_planned_line_and_the_run_goes_on(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        quotes={FINAL_GATE_STOCK: FinalGateRefusal(404, {})},
    )

    not_read = "stock quote not read, RequestRefusedError, status 404"
    assert f"planned limit buy: {not_read}" in ran.confirmation
    assert "planned limit sell: price 57.93, cash need none" in ran.confirmation
    assert ran.outcome("limit buy") == f"skipped, {not_read}"
    assert ran.outcome("limit sell") == "rested, cancel confirmed"


# A whole run: the planned figures against what each step then shows and sends.

EVERY_HARNESS_SECTION = selecting(
    {GateSection.STOCK_ORDERS, GateSection.OPTION_ORDERS, GateSection.CRYPTO},
    "the sections the tests choose",
)
PLANNED_CRYPTO = [
    "planned crypto limit buy: price 0.040867, cash need 0.50961149",
    "planned crypto round trip: price none, cash need 1.01000454",
]
"""The crypto orders' planned lines, which the table puts after the stock round trips."""
FIGURES = re.compile(r"planned (?P<step>.+): price (?P<price>\S+), cash need (?P<cash>\S+)")
MOST_PREFIX = "most it can cost: "
STEP_PREFIX = "step: "
REFUSED_SPREAD = "SPX debit spread off the tick"
"""The spread the library refuses before sending: its screen names the call it makes."""


def figure(text: str) -> Decimal | None:
    return None if text == NO_FIGURE else Decimal(text)


def screened_mosts(screens: list[list[str]], step: str) -> list[Decimal]:
    """The most each of ``step``'s screens shows, for each screen that shows one."""
    return [
        Decimal(line.removeprefix(MOST_PREFIX))
        for screen in screens
        if screen[0] == f"{STEP_PREFIX}{step}"
        for line in screen
        if line.startswith(MOST_PREFIX)
    ]


def screen_lines(screens: list[list[str]], step: str) -> list[str]:
    """Every line of ``step``'s screens."""
    return [line for screen in screens if screen[0] == f"{STEP_PREFIX}{step}" for line in screen]


def sent_price(body: Mapping[str, Any]) -> Decimal:
    """The price an order's POST sent: its limit price, or a stop order's stop price."""
    return Decimal(body["price"] if body.get("price") is not None else body["stop_price"])


def test_each_planned_figure_is_what_its_steps_screen_shows_and_its_order_sends(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN the stock, option and crypto orders chosen, every screen approved, no quote moving
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        selection=EVERY_HARNESS_SECTION,
        crypto_account=True,
        crypto_quote=FINAL_GATE_CRYPTO_QUOTE,
    )

    figured = [found for line in planned(ran.confirmation) if (found := FIGURES.fullmatch(line))]
    # THEN every order that reached its screen was planned with figures
    assert {found["step"] for found in figured} == {
        screen[0].removeprefix(STEP_PREFIX) for screen in ran.screens
    }
    for found in figured:
        step, price, cash = found["step"], figure(found["price"]), figure(found["cash"])
        # AND its cash need is the most its screen shows, and none where the screen shows none
        assert screened_mosts(ran.screens, step) == ([] if cash is None else [cash]), step
        if price is None:
            continue
        if step == REFUSED_SPREAD:
            # AND the spread the library refuses sends no POST: its call names the price
            assert placed(http, step) == [], step
            calls = [line for line in screen_lines(ran.screens, step) if line.startswith("call: ")]
            assert len(calls) == 1, step
            assert f", price {price}, " in calls[0], step
        else:
            # AND its price is the price its order's POST sent
            assert [sent_price(body) for body in placed(http, step)] == [price], step
    assert ran.code == 0


def test_a_whole_run_declined_at_the_screen_plans_each_chosen_order_and_sends_only_gets(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        "no",
        selection=EVERY_HARNESS_SECTION,
        crypto_account=True,
        crypto_quote=FINAL_GATE_CRYPTO_QUOTE,
    )

    # THEN each chosen order step has its planned line, in table order
    assert planned(ran.confirmation) == PLANNED[:11] + PLANNED_CRYPTO + PLANNED[11:]
    # AND the run stopped there, the plan's reads its only requests
    assert ran.outside == [
        "account reads: margin, option_level_3, 1 day trades",
        f"stopped at confirmation: {CONFIRMATION_DECLINED}",
    ]
    assert non_gets(http) == []
