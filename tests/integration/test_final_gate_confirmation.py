"""The final-gate tool's confirmation screen, shown once before any order, offline.

Each run takes ``final_gate_scenario``'s answers with every role named; the fake clock's
date in UTC, ``TODAY``, is the day the transfers listing is read for.
"""

import dataclasses
import datetime
from typing import Any

import pytest

from greenrobin_stocks import BankTransfer
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.integration.final_gate.confirmation import (
    CONFIRMATION_DECLINED,
    CONFIRMATION_PROMPT,
    TRANSFERS_PREFIX,
    todays_transfers,
)
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.run import STOP_EXIT, run
from tests.integration.final_gate.selection import Selection, selecting
from tests.integration.final_gate.steps import GateSection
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
    assert ran.code == STOP_EXIT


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

    assert todays_transfers([found], datetime.date(2023, 11, 14)) == "deposit pending"
