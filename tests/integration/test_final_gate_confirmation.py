"""The final-gate tool's confirmation screen, shown once before any order, offline.

Each run takes ``final_gate_scenario``'s answers with every role named; the fake clock's
date in UTC, ``TODAY``, is the day the transfers listing is read for.
"""

import dataclasses
import datetime
import sys
from typing import Any

import pytest

from greenrobin_stocks import BankTransfer, UnifiedTransfer
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.integration.final_gate.confirmation import (
    BANK_DEFAULT_PREFIX,
    CONFIRMATION_DECLINED,
    CONFIRMATION_PROMPT,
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
    FINAL_GATE_OPTION_ID,
    FINAL_GATE_STOCK,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenarioFactory,
    non_gets,
)

pytestmark = pytest.mark.unit

GATE = FINAL_GATE_ACCOUNTS[1]
APPROVE_ALL = f"{APPROVAL_WORD}\n" * 20
TODAY = "2023-11-14"
WITH_TRANSFERS = selecting(
    {GateSection.STOCK_ORDERS, GateSection.TRANSFERS}, "the sections the tests choose"
)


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


@pytest.mark.parametrize("created_at", [None, "yesterday"])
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
