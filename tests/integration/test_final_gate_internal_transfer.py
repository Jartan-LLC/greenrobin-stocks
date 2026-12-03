"""The final gate's $1 internal transfer, offline: the second account it names and its label.

The parts that need no library transfer method run here: which listed account receives the
$1, its ``A<n>`` label, and the confirmation screen's line naming it. Account numbers are the
scenario's planted ones; no screen or line may show them.
"""

import dataclasses
from typing import Any

import pytest

from greenrobin_stocks import Account, FullLoginRequiredError
from greenrobin_stocks._models.base import build
from tests.integration.final_gate.confirmation import TRANSFERS_PREFIX
from tests.integration.final_gate.internal_transfer import (
    DEFAULT_WHY,
    OTHER_WHY,
    listing_labels,
    second_account,
)
from tests.integration.final_gate.run import STOP_EXIT, run
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.steps import GateSection
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FinalGateAccount,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenarioFactory,
)
from tests.integration.live_login import SETUP_MESSAGE

pytestmark = pytest.mark.unit

GATE = "5QR42257"
TRANSFERS_ONLY = selecting({GateSection.TRANSFERS}, "--only")


def account(number: str, **fields: object) -> Account:
    record: dict[str, object] = {
        "account_number": number,
        "brokerage_account_type": "individual",
        "is_default": False,
        "deactivated": False,
        **fields,
    }
    return build(Account, record)


def test_each_listed_account_is_labelled_by_its_place_in_the_listing() -> None:
    listed = [account("5QR71113"), account(GATE), account("5QR90364")]

    assert listing_labels(listed) == {"5QR71113": "A0", GATE: "A1", "5QR90364": "A2"}


def test_the_listings_default_receives_the_transfer_when_it_passes_the_check() -> None:
    listed = [account(GATE), account("5QR90364"), account("5QR71113", is_default=True)]

    found = second_account(listed, GATE)

    assert found is not None
    assert (found.number, found.label, found.why) == ("5QR71113", "A2", DEFAULT_WHY)


@pytest.mark.parametrize(
    "default",
    [
        pytest.param({"account_number": GATE}, id="the-default-is-the-gate-account"),
        pytest.param({"brokerage_account_type": "ira_roth"}, id="the-default-is-an-ira"),
        pytest.param({"brokerage_account_type": "joint"}, id="the-default-is-joint"),
        pytest.param({"deactivated": True}, id="the-default-is-deactivated"),
    ],
)
def test_otherwise_the_first_other_passing_account_receives_it(default: dict[str, Any]) -> None:
    fields = {"account_number": "5QR00001", "is_default": True, **default}
    number = str(fields.pop("account_number"))
    listed = [
        account(number, **fields),
        account("5QR00002", deactivated=True),
        account(GATE),
        account("5QR00003", brokerage_account_type="ira_traditional"),
        account("5QR00004"),
    ]

    found = second_account(listed, GATE)

    assert found is not None
    assert (found.number, found.label, found.why) == ("5QR00004", "A4", OTHER_WHY)


def test_without_a_passing_account_none_receives_it() -> None:
    listed = [account(GATE, is_default=True), account("5QR00009", brokerage_account_type="joint")]

    assert second_account(listed, GATE) is None


@dataclasses.dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run of the transfers section alone."""


def start(
    setup_factory: FinalGateFactory, scenario_factory: FinalGateScenarioFactory, **overrides: Any
) -> Ran:
    scenario = scenario_factory(**overrides)
    arguments = dataclasses.replace(scenario.arguments, selection=TRANSFERS_ONLY)
    setup = setup_factory("", confirm="no")
    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    return Ran(setup, code)


def test_the_confirmation_names_the_second_account_by_its_label_never_its_number(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN the default listing: the gate account is the default, so the first other
    # individual account, A0, receives the transfer
    ran = start(final_gate_setup, final_gate_scenario)

    assert f"$1 internal transfer to: A0 ({OTHER_WHY})" in ran.confirmation
    assert not any(other.number in line for other in FINAL_GATE_ACCOUNTS for line in ran.lines)


def test_without_a_second_individual_account_the_confirmation_says_so(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    first, gate, last = FINAL_GATE_ACCOUNTS
    accounts = (
        dataclasses.replace(first, brokerage_account_type="ira_roth"),
        gate,
        dataclasses.replace(last, brokerage_account_type="joint"),
    )

    ran = start(final_gate_setup, final_gate_scenario, accounts=accounts)

    assert "$1 internal transfer to: none (no second individual account)" in ran.confirmation


def test_without_the_transfers_section_the_confirmation_names_no_second_account(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    scenario = final_gate_scenario()
    setup = final_gate_setup("", confirm="no")
    run(scenario.arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    ran = Ran(setup, 1)
    assert not any(line.startswith("$1 internal transfer to:") for line in ran.confirmation)


# Today's internal transfers: at most INTERNAL_TRANSFERS_A_DAY a day for the login


def internal_record(created_at: str = "2023-11-14T15:00:00Z") -> dict[str, object]:
    return {
        "id": "0c0000ff-0000-4000-8000-0000000000ff",
        "transfer_type": "internal",
        "amount": "5.00",
        "state": "completed",
        "originating_account_id": FINAL_GATE_ACCOUNTS[0].number,
        "receiving_account_id": GATE,
        "created_at": created_at,
    }


def test_with_ten_internal_transfers_today_the_run_stops_at_the_account_reads(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, unified_transfers=[internal_record()] * 10)

    assert ran.lines == ["stopped at account reads: no internal transfer left today"]
    assert ran.code == STOP_EXIT


def test_with_ten_internal_transfers_today_and_no_second_account_the_run_goes_on(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN no second individual account, so the internal transfer would only skip
    first, gate, last = FINAL_GATE_ACCOUNTS
    accounts = (
        dataclasses.replace(first, brokerage_account_type="ira_roth"),
        gate,
        dataclasses.replace(last, brokerage_account_type="joint"),
    )

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        accounts=accounts,
        unified_transfers=[internal_record()] * 10,
    )

    assert ran.lines[0].startswith("account reads: ")
    assert "$1 internal transfer to: none (no second individual account)" in ran.confirmation


def test_yesterdays_and_other_transfers_dont_count(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN $1 records, so the confirmation's transfers line lists each one counted
    dollar = {**internal_record(), "amount": "1.00"}
    records = [
        *[dollar] * 9,
        *[{**dollar, "created_at": "2023-11-13T15:00:00Z"}] * 3,
        *[{**dollar, "transfer_type": "deposit"}] * 3,
    ]

    ran = start(final_gate_setup, final_gate_scenario, unified_transfers=records)

    assert ran.lines[0].startswith("account reads: ")
    assert ran.confirmation
    transfers = [line for line in ran.confirmation if line.startswith(TRANSFERS_PREFIX)]
    assert transfers == [TRANSFERS_PREFIX + ", ".join(["internal completed, A0 to A1"] * 9)]


def test_a_failed_transfer_history_read_stops_the_run_at_the_account_reads(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        unified_transfers=FinalGateRefusal(500, {"detail": "planted"}),
    )

    assert ran.lines == ["stopped at account reads: RequestRefusedError, status 500"]


@pytest.mark.parametrize(
    "accounts",
    [
        pytest.param(FINAL_GATE_ACCOUNTS, id="with-a-second-account"),
        pytest.param(
            (
                dataclasses.replace(FINAL_GATE_ACCOUNTS[0], brokerage_account_type="ira_roth"),
                FINAL_GATE_ACCOUNTS[1],
                dataclasses.replace(FINAL_GATE_ACCOUNTS[2], brokerage_account_type="joint"),
            ),
            id="without-one",
        ),
    ],
)
def test_a_full_login_needed_at_the_history_read_stops_with_the_setup_message(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    accounts: tuple[FinalGateAccount, ...],
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        accounts=accounts,
        unified_transfers=FullLoginRequiredError(),
    )

    assert ran.code == STOP_EXIT
    assert ran.outside[-1] == SETUP_MESSAGE
    assert not ran.confirmation


UNREADABLE_HISTORY = [{**internal_record(), "amount": "PLANTED-abc"}]


def test_a_history_the_library_cant_read_stops_the_run_with_a_second_account(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, unified_transfers=UNREADABLE_HISTORY)

    assert len(ran.lines) == 1
    assert ran.lines[0].startswith("stopped at account reads: UnreadableFieldError")
    assert "PLANTED" not in ran.lines[0]


@pytest.mark.parametrize(
    ("history", "words"),
    [
        pytest.param(
            FinalGateRefusal(500, {"detail": "planted"}),
            "not read, RequestRefusedError, status 500",
            id="refused",
        ),
        pytest.param(
            UNREADABLE_HISTORY,
            "not read, UnreadableFieldError, no status, UnifiedTransfer.amount: expected a decimal"
            " number",
            id="unreadable",
        ),
    ],
)
def test_without_a_second_account_a_failed_history_read_is_the_screens_not_read_line(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    history: object,
    words: str,
) -> None:
    # GIVEN no second individual account, so no internal transfer can run
    first, gate, last = FINAL_GATE_ACCOUNTS
    accounts = (
        dataclasses.replace(first, brokerage_account_type="ira_roth"),
        gate,
        dataclasses.replace(last, brokerage_account_type="joint"),
    )

    ran = start(final_gate_setup, final_gate_scenario, accounts=accounts, unified_transfers=history)

    assert ran.lines[0].startswith("account reads: ")
    transfers = [line for line in ran.confirmation if line.startswith(TRANSFERS_PREFIX)]
    assert transfers == [TRANSFERS_PREFIX + words]
    assert not any("PLANTED" in line or "planted" in line for line in ran.lines)


def test_without_the_transfers_section_the_history_isnt_read(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    scenario = final_gate_scenario(unified_transfers=FinalGateRefusal(500, {}))
    setup = final_gate_setup("", confirm="no")

    run(scenario.arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    assert Ran(setup, 1).lines[0].startswith("account reads: ")


def test_the_confirmation_lists_todays_dollar_internal_transfer_by_its_labels(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    dollar = {**internal_record(), "amount": "1.00"}

    ran = start(final_gate_setup, final_gate_scenario, unified_transfers=[dollar])

    assert "today's $1 transfers: internal completed, A0 to A1" in ran.confirmation
