"""The final gate's $1 internal transfer, offline: the second account, the step, the day's count.

Which listed account receives the $1 and its ``A<n>`` label; the step's two approval screens,
its line for each answer of the transfer's requests and of its record read back; and the
login's internal transfers today. Account numbers are the scenario's planted ones; no screen
or line may show them.
"""

import dataclasses
import json
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Account,
    ConnectionFailedError,
    FullLoginRequiredError,
    RequestRefusedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._banking._bank_reads.reads import UNIFIED_TRANSFERS_URL
from greenrobin_stocks._banking._internal_transfers.routine import CREATE_URL, PRE_CREATE_URL
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request.errors import mark_unsent
from tests.conftest import HttpMock
from tests.integration.final_gate.confirmation import TRANSFERS_PREFIX
from tests.integration.final_gate.gate import APPROVAL_WORD, Armed
from tests.integration.final_gate.internal_transfer import (
    CHECK_HISTORY,
    DEFAULT_DEACTIVATED,
    DEFAULT_IS_GATE,
    DEFAULT_NOT_INDIVIDUAL,
    DEFAULT_WHY,
    GATE_NOT_INDIVIDUAL,
    HISTORY_UNREADABLE,
    NO_SINGLE_DEFAULT,
    NOT_GATE_TO_SECOND,
    NOT_ONE_DOLLAR,
    READ_BACK_SECONDS,
    failed_transfer,
    second_account,
)
from tests.integration.final_gate.output import GateAccount, listing_labels
from tests.integration.final_gate.run import FAILED_EXIT, FAILED_STEP, Ended, run, run_ended
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.steps import INTERNAL_TRANSFER, POLL_SECONDS, GateSection
from tests.integration.final_gate.transfer_result import FailedSend, TransferSkip, failed_send
from tests.integration.final_gate_crypto_support import full_run
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FINAL_GATE_TRANSFER_ACCOUNTS,
    FinalGateAccount,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenarioFactory,
    masked_reason,
    non_gets,
    refusal,
)
from tests.integration.live_login import SETUP_MESSAGE

pytestmark = pytest.mark.unit

GATE = "5QR42257"
TRANSFER_ACCOUNTS = FINAL_GATE_TRANSFER_ACCOUNTS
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

    assert not isinstance(found, TransferSkip)
    assert (found.number, found.label, found.described) == ("5QR71113", "A2", f"A2 ({DEFAULT_WHY})")


@pytest.mark.parametrize(
    ("default", "reason"),
    [
        pytest.param({"account_number": GATE}, DEFAULT_IS_GATE, id="the-default-is-the-gate"),
        pytest.param({"brokerage_account_type": "ira_roth"}, DEFAULT_NOT_INDIVIDUAL, id="an-ira"),
        pytest.param({"brokerage_account_type": "joint"}, DEFAULT_NOT_INDIVIDUAL, id="joint"),
        pytest.param({"deactivated": True}, DEFAULT_DEACTIVATED, id="deactivated"),
    ],
)
def test_a_default_that_doesnt_qualify_sends_to_no_other_account(
    default: dict[str, Any], reason: str
) -> None:
    # Another individual account is listed, but only the default may receive the transfer
    fields = {"account_number": "5QR00001", "is_default": True, **default}
    number = str(fields.pop("account_number"))
    listed = [account(number, **fields), account(GATE), account("5QR00004")]

    assert second_account(listed, GATE) == TransferSkip(reason)


@pytest.mark.parametrize(
    "gate",
    [
        pytest.param(account(GATE, brokerage_account_type="ira_roth"), id="ira_roth"),
        pytest.param(account(GATE, brokerage_account_type="joint"), id="joint"),
        # The run never gets here without the gate account listed; unshown counts as not
        pytest.param(None, id="not-listed"),
    ],
)
def test_a_gate_account_not_shown_individual_sends_to_no_account(gate: Account | None) -> None:
    # The library refuses a sender that isn't individual; the confirmation names it first
    listed = [account("5QR00001", is_default=True), *([gate] if gate else [])]

    assert second_account(listed, GATE) == TransferSkip(GATE_NOT_INDIVIDUAL)


@pytest.mark.parametrize(
    "defaults",
    [pytest.param((False, False), id="none"), pytest.param((True, True), id="two")],
)
def test_without_a_single_default_no_account_receives_it(defaults: tuple[bool, bool]) -> None:
    listed = [
        account("5QR00001", is_default=defaults[0]),
        account(GATE),
        account("5QR00004", is_default=defaults[1]),
    ]

    assert second_account(listed, GATE) == TransferSkip(NO_SINGLE_DEFAULT)


@dataclasses.dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run of the transfers section alone."""


def start(
    setup_factory: FinalGateFactory, scenario_factory: FinalGateScenarioFactory, **overrides: Any
) -> Ran:
    overrides.setdefault("accounts", TRANSFER_ACCOUNTS)
    overrides.setdefault("named_account", GATE)
    scenario = scenario_factory(**overrides)
    arguments = dataclasses.replace(scenario.arguments, selection=TRANSFERS_ONLY)
    setup = setup_factory("", confirm="no")
    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    return Ran(setup, code)


def test_the_confirmation_names_the_second_account_by_its_label_never_its_number(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN the transfer listing: the gate account is named, and the default, A0, receives it
    ran = start(final_gate_setup, final_gate_scenario)

    assert f"$1 internal transfer to: A0 ({DEFAULT_WHY})" in ran.confirmation
    assert not any(other.number in line for other in FINAL_GATE_ACCOUNTS for line in ran.lines)


def test_without_a_second_individual_account_the_confirmation_says_so(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    first, gate, last = TRANSFER_ACCOUNTS
    accounts = (dataclasses.replace(first, brokerage_account_type="ira_roth"), gate, last)

    ran = start(final_gate_setup, final_gate_scenario, accounts=accounts)

    assert f"$1 internal transfer to: none ({DEFAULT_NOT_INDIVIDUAL})" in ran.confirmation


def test_without_the_transfers_section_the_confirmation_names_no_second_account(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    scenario = final_gate_scenario()
    setup = final_gate_setup("", confirm="no")
    run(scenario.arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    ran = Ran(setup, 1)
    assert not any(line.startswith("$1 internal transfer to:") for line in ran.confirmation)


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
    assert ran.code == FAILED_EXIT


def test_with_ten_internal_transfers_today_and_no_second_account_the_run_goes_on(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN no second individual account, so the internal transfer would only skip
    first, gate, last = TRANSFER_ACCOUNTS
    accounts = (dataclasses.replace(first, brokerage_account_type="ira_roth"), gate, last)

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        accounts=accounts,
        unified_transfers=[internal_record()] * 10,
    )

    assert ran.lines[0].startswith("account reads: ")
    assert f"$1 internal transfer to: none ({DEFAULT_NOT_INDIVIDUAL})" in ran.confirmation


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
        pytest.param(TRANSFER_ACCOUNTS, id="with-a-second-account"),
        pytest.param(
            (
                dataclasses.replace(TRANSFER_ACCOUNTS[0], brokerage_account_type="ira_roth"),
                *TRANSFER_ACCOUNTS[1:],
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

    assert ran.code == FAILED_EXIT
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
    first, gate, last = TRANSFER_ACCOUNTS
    accounts = (dataclasses.replace(first, brokerage_account_type="ira_roth"), gate, last)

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


APPROVE_BOTH = f"{APPROVAL_WORD}\n{APPROVAL_WORD}\n"
SECOND = TRANSFER_ACCOUNTS[0]
"""The transfer listing's second account: its default, ``A0``."""
SECOND_NOTE = f"to: A0 ({DEFAULT_WHY})"
COMPLETED = "sent, read back, state completed"
PLANTED = "PLANTED-internal-value-qz"


def transfer(
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    typed: str = APPROVE_BOTH,
    **overrides: Any,
) -> tuple[Ran, Ended]:
    """Run the transfers section alone, no bank link, so the internal transfer is its one step
    with a screen."""
    overrides.setdefault("accounts", TRANSFER_ACCOUNTS)
    overrides.setdefault("named_account", GATE)
    scenario = scenario_factory(**overrides)
    arguments = dataclasses.replace(scenario.arguments, selection=TRANSFERS_ONLY)
    setup = setup_factory(typed, confirm=APPROVAL_WORD)
    ended = run_ended(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    return Ran(setup, ended.code), ended


def internal_posts(http: HttpMock) -> list[httpx2.Request]:
    return [r for r in non_gets(http) if str(r.url) in {PRE_CREATE_URL, CREATE_URL}]


def test_an_approved_transfer_sends_both_posts_once_and_reads_its_record_back_completed(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran, ended = transfer(final_gate_setup, final_gate_scenario)

    assert ran.outcome(INTERNAL_TRANSFER.name) == COMPLETED
    pre_create, create = internal_posts(http)
    assert [str(pre_create.url), str(create.url)] == [PRE_CREATE_URL, CREATE_URL]
    assert pre_create.content == create.content
    body = json.loads(create.content)
    assert (body["amount"], body["source"]["id"], body["sink"]["id"]) == (
        "1.00",
        GATE,
        SECOND.number,
    )
    screens = [s for s in ran.screens if f"step: {INTERNAL_TRANSFER.name}" in s]
    assert [f"request: POST {PRE_CREATE_URL}" in s for s in screens] == [True, False]
    assert [f"request: POST {CREATE_URL}" in s for s in screens] == [False, True]
    assert all(SECOND_NOTE in s for s in screens)
    assert not any(account.number in line for account in FINAL_GATE_ACCOUNTS for line in ran.lines)
    assert INTERNAL_TRANSFER.name not in ended.not_run
    assert ended.code == 0


def test_the_screens_name_the_default_by_its_label_wherever_it_is_listed(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    first, gate, last = TRANSFER_ACCOUNTS
    accounts = (
        dataclasses.replace(first, is_default=False),
        gate,
        dataclasses.replace(last, is_default=True),
    )

    ran, _ = transfer(final_gate_setup, final_gate_scenario, accounts=accounts)

    screens = [s for s in ran.screens if f"step: {INTERNAL_TRANSFER.name}" in s]
    assert [f"to: A2 ({DEFAULT_WHY})" in s for s in screens] == [True, True]
    assert "{A2}" in "\n".join(screens[0])
    assert ran.outcome(INTERNAL_TRANSFER.name) == COMPLETED


@pytest.mark.parametrize(
    ("settled", "sent"),
    [pytest.param("0.99", False, id="a-cent-short"), pytest.param("1.00", True, id="exactly")],
)
def test_the_settled_dollar_check_holds_at_its_boundary(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    settled: str,
    sent: bool,
) -> None:
    gate = dataclasses.replace(TRANSFER_ACCOUNTS[1], cash=settled, unsettled_funds="0.00")
    accounts = (TRANSFER_ACCOUNTS[0], gate, TRANSFER_ACCOUNTS[2])

    ran, _ = transfer(final_gate_setup, final_gate_scenario, accounts=accounts)

    if sent:
        assert ran.outcome(INTERNAL_TRANSFER.name) == COMPLETED
        assert len(internal_posts(http)) == 2
    else:
        assert ran.outcome(INTERNAL_TRANSFER.name) == "skipped, settled cash short"
        assert internal_posts(http) == []


@pytest.mark.parametrize(
    ("overrides", "outcome"),
    [
        pytest.param(
            {
                "accounts": (
                    dataclasses.replace(SECOND, deactivated=True),
                    *TRANSFER_ACCOUNTS[1:],
                )
            },
            f"skipped, {DEFAULT_DEACTIVATED}",
            id="the-default-is-deactivated",
        ),
        pytest.param(
            {
                "accounts": (
                    SECOND,
                    dataclasses.replace(TRANSFER_ACCOUNTS[1], cash="0.50", unsettled_funds="0.00"),
                    TRANSFER_ACCOUNTS[2],
                )
            },
            "skipped, settled cash short",
            id="cash-short",
        ),
    ],
)
def test_without_a_second_account_or_a_settled_dollar_nothing_is_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    overrides: dict[str, Any],
    outcome: str,
) -> None:
    ran, ended = transfer(final_gate_setup, final_gate_scenario, **overrides)

    assert ran.outcome(INTERNAL_TRANSFER.name) == outcome
    assert not any(f"step: {INTERNAL_TRANSFER.name}" in s for s in ran.screens)
    assert internal_posts(http) == []
    assert INTERNAL_TRANSFER.name in ended.not_run


@pytest.mark.parametrize(
    ("overrides", "outcome"),
    [
        pytest.param(
            {"transfer_accounts": FinalGateRefusal(500, {"detail": PLANTED})},
            "skipped, not sent, RequestRefusedError, status 500",
            id="a-failed-read",
        ),
        pytest.param(
            {"transfer_validation": {"isSuccess": False, "message": PLANTED}},
            "skipped, not sent, UnexpectedResponseError, body keys isSuccess, message",
            id="an-unusable-validation-answer",
        ),
        pytest.param(
            {
                "transfer_accounts": [
                    {
                        "account_number": SECOND.number,
                        "account_id": SECOND.number,
                        "type": "ira_roth",
                    },
                    {"account_number": GATE, "account_id": GATE, "type": "rhs"},
                ]
            },
            "skipped, not sent, ValueError",
            id="a-retirement-account",
        ),
    ],
)
def test_a_failure_before_any_post_skips_with_nothing_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    overrides: dict[str, Any],
    outcome: str,
) -> None:
    ran, ended = transfer(final_gate_setup, final_gate_scenario, **overrides)

    assert ran.outcome(INTERNAL_TRANSFER.name) == outcome
    assert internal_posts(http) == []
    assert not any(PLANTED in line for line in ran.lines)
    assert INTERNAL_TRANSFER.name in ended.not_run


@pytest.mark.parametrize(
    ("overrides", "typed", "posts"),
    [
        pytest.param(
            {"transfer_validation": refusal("detail")}, APPROVE_BOTH, 0, id="at-the-validation-read"
        ),
        pytest.param({"pre_create_reply": refusal("detail")}, APPROVE_BOTH, 1, id="at-pre-create"),
        pytest.param({"create_reply": refusal("detail")}, APPROVE_BOTH, 2, id="at-create"),
    ],
)
def test_a_4xx_refusal_is_a_line_with_its_reason_that_leaves_the_question_open(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    overrides: dict[str, Any],
    typed: str,
    posts: int,
) -> None:
    ran, ended = transfer(final_gate_setup, final_gate_scenario, typed, **overrides)

    outcome = "rejected, RequestRefusedError, status 400"
    assert ran.outcome(INTERNAL_TRANSFER.name) == outcome
    following = ran.outside[ran.outside.index(f"{INTERNAL_TRANSFER.name}: {outcome}") + 1]
    assert following == masked_reason("detail")
    assert len(internal_posts(http)) == posts
    assert INTERNAL_TRANSFER.name in ended.not_run
    assert ended.code == 0


@pytest.mark.parametrize(
    ("overrides", "outcome"),
    [
        pytest.param(
            {"create_reply": FinalGateRefusal(500, {"detail": PLANTED})},
            f"unconfirmed, RequestRefusedError, status 500; {CHECK_HISTORY}",
            id="a-5xx-at-create",
        ),
        # A 408 or 409 may answer a create Robinhood took: the $1 may have moved
        pytest.param(
            {"create_reply": refusal("detail", 408)},
            f"unconfirmed, RequestRefusedError, status 408; {CHECK_HISTORY}",
            id="a-408-at-create",
        ),
        pytest.param(
            {"create_reply": refusal("detail", 409)},
            f"unconfirmed, RequestRefusedError, status 409; {CHECK_HISTORY}",
            id="a-409-at-create",
        ),
        pytest.param(
            {"create_reply": httpx2.ReadTimeout("planted")},
            f"unconfirmed, RequestTimeoutError; {CHECK_HISTORY}",
            id="a-timeout-at-create",
        ),
        pytest.param(
            {"create_reply": {"transfer_id": None, "note": PLANTED}},
            "unconfirmed, UnexpectedResponseError, status 200, body keys transfer_id, "
            f"post_transfer_action, note; {CHECK_HISTORY}",
            id="a-2xx-without-a-transfer-id",
        ),
    ],
)
def test_any_other_failure_after_an_approval_is_unconfirmed_and_shows_no_value(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    overrides: dict[str, Any],
    outcome: str,
) -> None:
    ran, ended = transfer(final_gate_setup, final_gate_scenario, **overrides)

    assert ran.outcome(INTERNAL_TRANSFER.name) == outcome
    assert not any(PLANTED in line for line in ran.lines)
    assert INTERNAL_TRANSFER.name in ended.not_run
    assert ended.code == 0


def test_a_decline_at_the_first_screen_sends_nothing(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran, ended = transfer(final_gate_setup, final_gate_scenario, "no\n")

    assert ran.outcome(INTERNAL_TRANSFER.name) == "declined"
    assert internal_posts(http) == []
    assert INTERNAL_TRANSFER.name in ended.not_run


def test_a_decline_at_the_second_screen_is_declined_after_pre_create_and_sends_no_create(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran, ended = transfer(final_gate_setup, final_gate_scenario, f"{APPROVAL_WORD}\nno\n")

    assert ran.outcome(INTERNAL_TRANSFER.name) == "declined after pre_create"
    assert [str(r.url) for r in non_gets(http)] == [PRE_CREATE_URL]
    assert INTERNAL_TRANSFER.name in ended.not_run
    assert ended.code == 0


@pytest.mark.parametrize(
    ("readback", "outcome", "reads"),
    [
        pytest.param([{"state": "pending"}, {}], COMPLETED, 2, id="pending-then-completed"),
        # read at once, then every POLL_SECONDS until READ_BACK_SECONDS have passed
        pytest.param(
            [{"state": "pending"}],
            f"sent, read back, state pending; {CHECK_HISTORY}",
            1 + READ_BACK_SECONDS // POLL_SECONDS,
            id="pending-too-long",
        ),
        pytest.param(
            [{"state": "frozen"}], f"sent, read back, state frozen; {CHECK_HISTORY}", 1, id="unseen"
        ),
        pytest.param(
            [{"state": None}], f"sent, read back, state none; {CHECK_HISTORY}", 1, id="no-state"
        ),
    ],
)
def test_the_record_read_back_answers_only_when_completed(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    readback: list[dict[str, object]],
    outcome: str,
    reads: int,
) -> None:
    ran, ended = transfer(final_gate_setup, final_gate_scenario, internal_readback=readback)

    assert ran.outcome(INTERNAL_TRANSFER.name) == outcome
    history = [c for c in http.calls if str(c.request.url).split("?")[0] == UNIFIED_TRANSFERS_URL]
    # the account reads' read comes first
    assert len(history) == 1 + reads
    assert (INTERNAL_TRANSFER.name in ended.not_run) is (outcome != COMPLETED)
    assert ended.code == 0


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param(
            {"receiving_account_id": FINAL_GATE_ACCOUNTS[2].number}, id="another-receiver"
        ),
        pytest.param(
            {"originating_account_id": FINAL_GATE_ACCOUNTS[2].number}, id="another-sender"
        ),
        # Wrong in both: the account check comes first, so the line names the accounts
        pytest.param(
            {"receiving_account_id": FINAL_GATE_ACCOUNTS[2].number, "amount": "2.00"},
            id="another-receiver-and-another-amount",
        ),
        pytest.param(
            {
                "originating_account_id": FINAL_GATE_ACCOUNTS[0].number,
                "receiving_account_id": FINAL_GATE_ACCOUNTS[1].number,
            },
            id="swapped",
        ),
        pytest.param(
            {"receiving_account_id": f"{FINAL_GATE_ACCOUNTS[0].number}7"},
            id="a-receiver-whose-number-extends-the-seconds",
        ),
        # A record that names neither account doesn't show where the money went
        pytest.param(
            {"originating_account_id": None, "receiving_account_id": None}, id="no-account-ids"
        ),
    ],
)
def test_a_record_not_naming_the_gate_then_the_second_account_stops_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    fields: dict[str, object],
) -> None:
    ran, ended = transfer(final_gate_setup, final_gate_scenario, internal_readback=[fields])

    assert ran.outside[-2:] == [
        f"{INTERNAL_TRANSFER.name}: sent, accounts differ; check the app's history",
        f"stopped at {INTERNAL_TRANSFER.name}: {NOT_GATE_TO_SECOND}",
    ]
    assert not any(account.number in line for account in FINAL_GATE_ACCOUNTS for line in ran.lines)
    assert ended.code == FAILED_EXIT


def test_of_two_records_with_the_transfers_id_the_first_is_read_back(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN the history holding the transfer's id twice: first completed from the gate account
    # to the second account, then naming another receiver
    twice: list[dict[str, object]] = [{}, {"receiving_account_id": FINAL_GATE_ACCOUNTS[2].number}]

    ran, ended = transfer(final_gate_setup, final_gate_scenario, internal_readback=[twice])

    assert ran.outcome(INTERNAL_TRANSFER.name) == COMPLETED
    assert ended.code == 0


@pytest.mark.parametrize(
    ("readback", "outcome"),
    [
        pytest.param([None], "sent, no record; check the app's history", id="no-record"),
        pytest.param(
            FinalGateRefusal(500, {"detail": PLANTED}),
            "sent, not read back, RequestRefusedError, status 500; check the app's history",
            id="a-failed-read",
        ),
    ],
)
def test_a_transfer_not_read_back_fails_the_step_and_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    readback: object,
    outcome: str,
) -> None:
    ran, _ = transfer(final_gate_setup, final_gate_scenario, internal_readback=readback)

    assert ran.outcome(INTERNAL_TRANSFER.name) == outcome
    assert ran.outside[-1] == f"{FAILED_STEP}{INTERNAL_TRANSFER.name}"
    assert ran.code == FAILED_EXIT


def test_a_full_offline_run_ends_with_exit_0_and_the_internal_transfer_read_back_completed(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
) -> None:
    # GIVEN the scenario's defaults: an empty history at the account reads, and create's
    # answer adding a completed record of the transfer it names
    ran = full_run(final_gate_setup, final_gate_scenario)

    assert ran.outcome(INTERNAL_TRANSFER.name) == COMPLETED
    # pre_create's screen, then create's
    assert len([s for s in ran.screens if f"step: {INTERNAL_TRANSFER.name}" in s]) == 2
    assert not any(line.startswith(TRANSFERS_PREFIX) for line in ran.confirmation)
    assert ran.code == 0


def test_a_record_of_another_transfer_between_the_same_accounts_isnt_read_as_this_one(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN an earlier completed $1 transfer from the gate account to the second one, and no
    # record of this run's transfer
    earlier = {
        "id": "0c0000ee-0000-4000-8000-0000000000ee",
        "transfer_type": "internal",
        "direction": "push",
        "state": "completed",
        "amount": "1.00",
        "originating_account_id": GATE,
        "receiving_account_id": FINAL_GATE_ACCOUNTS[0].number,
        "created_at": "2023-11-13T15:00:00Z",
    }

    ran, _ = transfer(
        final_gate_setup, final_gate_scenario, unified_transfers=[earlier], internal_readback=[None]
    )

    assert ran.outcome(INTERNAL_TRANSFER.name) == "sent, no record; check the app's history"
    assert ran.outside[-1] == f"{FAILED_STEP}{INTERNAL_TRANSFER.name}"


def test_a_401_at_create_sends_no_second_create(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN create answered 401: the library renews the session and would send create again
    ran, ended = transfer(
        final_gate_setup, final_gate_scenario, create_reply=refusal("detail", 401)
    )

    assert [str(r.url) for r in internal_posts(http)] == [PRE_CREATE_URL, CREATE_URL]
    assert ran.outcome(INTERNAL_TRANSFER.name) == f"unconfirmed, Refused; {CHECK_HISTORY}"
    assert INTERNAL_TRANSFER.name in ended.not_run


@pytest.mark.parametrize(
    ("overrides", "line", "closing"),
    [
        # create was refused with a 401 or never sent: nothing moved
        pytest.param(
            {"create_reply": FullLoginRequiredError()}, None, [SETUP_MESSAGE], id="at-create"
        ),
        # create was answered, so the $1 moved: the step's line and the closing lines say so
        pytest.param(
            {"internal_readback": FullLoginRequiredError()},
            f"sent, not read back, FullLoginRequiredError; {CHECK_HISTORY}",
            [SETUP_MESSAGE, f"money may have moved: {INTERNAL_TRANSFER.name}"],
            id="at-the-read-back",
        ),
    ],
)
def test_a_full_login_needed_stops_the_run_with_the_setup_message(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    overrides: dict[str, Any],
    line: str | None,
    closing: list[str],
) -> None:
    ran, ended = transfer(final_gate_setup, final_gate_scenario, **overrides)

    assert ended.code == FAILED_EXIT
    assert ran.outside[-len(closing) :] == closing
    assert ran.outcome(INTERNAL_TRANSFER.name) == line
    assert [str(r.url) for r in internal_posts(http)] == [PRE_CREATE_URL, CREATE_URL]


@pytest.mark.parametrize(
    "amount",
    [
        pytest.param("2.00", id="more"),
        pytest.param("0.99", id="less"),
        pytest.param(None, id="absent"),
    ],
)
def test_a_record_whose_amount_isnt_the_dollar_sent_stops_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    amount: str | None,
) -> None:
    ran, ended = transfer(
        final_gate_setup, final_gate_scenario, internal_readback=[{"amount": amount}]
    )

    assert ran.outside[-2:] == [
        f"{INTERNAL_TRANSFER.name}: sent, amount differs; check the app's history",
        f"stopped at {INTERNAL_TRANSFER.name}: {NOT_ONE_DOLLAR}",
    ]
    assert ended.code == FAILED_EXIT


@pytest.mark.parametrize("amount", ["1", "1.00", "1.000"])
def test_the_dollar_is_read_as_a_number_whatever_its_form(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    amount: str,
) -> None:
    ran, _ = transfer(final_gate_setup, final_gate_scenario, internal_readback=[{"amount": amount}])

    assert ran.outcome(INTERNAL_TRANSFER.name) == COMPLETED


def test_a_history_the_library_cant_read_after_the_transfer_stops_the_run(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN the transfer's record read back with an amount no decimal reads: the library
    # refuses the whole history, so the record can't be told apart from the others
    ran, ended = transfer(
        final_gate_setup, final_gate_scenario, internal_readback=[{"amount": "PLANTED-abc"}]
    )

    assert ran.outside[-2:] == [
        f"{INTERNAL_TRANSFER.name}: sent, not read back, UnreadableFieldError; {CHECK_HISTORY}",
        f"stopped at {INTERNAL_TRANSFER.name}: {HISTORY_UNREADABLE}",
    ]
    assert not any("PLANTED" in line for line in ran.lines)
    assert ended.code == FAILED_EXIT


def test_a_ctrl_c_once_the_transfer_is_approved_says_money_may_have_moved(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a Ctrl-C while the approved create request is being sent
    scenario = final_gate_scenario(accounts=TRANSFER_ACCOUNTS, named_account=GATE)
    answer = http.handle

    def interrupt_create(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST" and str(request.url) == CREATE_URL:
            raise KeyboardInterrupt
        return answer(request)

    monkeypatch.setattr(http, "handle", interrupt_create)
    arguments = dataclasses.replace(scenario.arguments, selection=TRANSFERS_ONLY)
    setup = final_gate_setup(APPROVE_BOTH, confirm=APPROVAL_WORD)

    # WHEN the run is interrupted
    with pytest.raises(KeyboardInterrupt):
        run_ended(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    # THEN the stop names the transfer as one that may have moved money
    assert setup.stdout.getvalue().splitlines()[-2:] == [
        f"stopped at {INTERNAL_TRANSFER.name}: KeyboardInterrupt",
        f"money may have moved: {INTERNAL_TRANSFER.name}",
    ]


@pytest.mark.parametrize(
    ("overrides", "outcome", "posts"),
    [
        pytest.param(
            {"pre_create_reply": httpx2.ConnectError("planted")},
            "skipped, not sent, ConnectionFailedError",
            1,
            id="pre-create-never-connected",
        ),
        # pre_create went out, which leaves no record; the request that moves money didn't
        pytest.param(
            {"create_reply": httpx2.ConnectError("planted")},
            "not sent after pre_create, ConnectionFailedError",
            2,
            id="create-never-connected",
        ),
    ],
)
def test_a_post_that_never_connected_reads_not_sent(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    overrides: dict[str, Any],
    outcome: str,
    posts: int,
) -> None:
    ran, ended = transfer(final_gate_setup, final_gate_scenario, **overrides)

    assert ran.outcome(INTERNAL_TRANSFER.name) == outcome
    assert len(internal_posts(http)) == posts
    assert INTERNAL_TRANSFER.name in ended.not_run


@pytest.mark.parametrize(
    ("reply", "keys"),
    [
        pytest.param(
            {"pre_transfer_actions": [{"kind": PLANTED}]},
            "pre_transfer_actions",
            id="asking-for-an-action",
        ),
        pytest.param({"note": PLANTED}, "note", id="of-another-shape"),
    ],
)
def test_a_pre_create_answer_the_library_stops_on_reads_not_sent_after_pre_create(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    reply: dict[str, Any],
    keys: str,
) -> None:
    ran, ended = transfer(final_gate_setup, final_gate_scenario, pre_create_reply=reply)

    assert ran.outcome(INTERNAL_TRANSFER.name) == (
        f"not sent after pre_create, UnexpectedResponseError, status 200, body keys {keys}"
    )
    assert len(internal_posts(http)) == 1
    assert INTERNAL_TRANSFER.name in ended.not_run


def test_a_gate_account_that_isnt_individual_skips_the_transfer_named_at_the_confirmation(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    first, gate, last = TRANSFER_ACCOUNTS
    accounts = (first, dataclasses.replace(gate, brokerage_account_type="ira_roth"), last)

    ran, _ = transfer(final_gate_setup, final_gate_scenario, accounts=accounts)

    assert f"$1 internal transfer to: none ({GATE_NOT_INDIVIDUAL})" in ran.confirmation
    assert ran.outcome(INTERNAL_TRANSFER.name) == f"skipped, {GATE_NOT_INDIVIDUAL}"


def connection_failed(*, unsent: bool) -> ConnectionFailedError:
    error = ConnectionFailedError(method="POST", url=CREATE_URL)
    if unsent:
        mark_unsent(error)
    return error


def stopped_at_pre_create(*, noted: bool) -> UnexpectedResponseError:
    error = UnexpectedResponseError(method="POST", url=PRE_CREATE_URL, status=200, body={})
    if noted:
        error.add_note("The transfer may have been made.")
    return error


def refused_at(status: int) -> RequestRefusedError:
    return RequestRefusedError(method="POST", url=CREATE_URL, status=status, body={})


def armed_window(given: int, approvals: int) -> Armed:
    window = Armed(GateAccount(GATE, "margin", {}).screen("a transfer"), resend=False)
    window.approvals = approvals
    window.given.extend([("POST", f"{CREATE_URL}{n}", b"{}") for n in range(given)])
    return window


@pytest.mark.parametrize(
    ("exc", "window", "kind"),
    [
        pytest.param(refused_at(400), armed_window(1, 1), FailedSend.REFUSED, id="4xx"),
        pytest.param(refused_at(409), armed_window(1, 1), FailedSend.POSSIBLY_SENT, id="409"),
        pytest.param(connection_failed(unsent=False), None, FailedSend.NOT_SENT, id="no-window"),
        pytest.param(
            connection_failed(unsent=False),
            armed_window(0, 2),
            FailedSend.NOT_SENT,
            id="unapproved",
        ),
        pytest.param(
            connection_failed(unsent=True),
            armed_window(1, 1),
            FailedSend.NOT_SENT,
            id="only-unsent",
        ),
        pytest.param(
            connection_failed(unsent=True),
            armed_window(1, 2),
            FailedSend.NOT_SENT,
            id="first-of-two",
        ),
        pytest.param(
            connection_failed(unsent=True),
            armed_window(2, 2),
            FailedSend.NOT_SENT_AFTER_EARLIER,
            id="second-of-two",
        ),
        pytest.param(
            connection_failed(unsent=False),
            armed_window(1, 1),
            FailedSend.POSSIBLY_SENT,
            id="broken-after-sending",
        ),
        pytest.param(
            stopped_at_pre_create(noted=False),
            armed_window(1, 2),
            FailedSend.NOT_SENT_AFTER_EARLIER,
            id="stopped-on-pre-creates-answer",
        ),
        # The note is the library's word that the transfer may have been made
        pytest.param(
            stopped_at_pre_create(noted=True),
            armed_window(1, 2),
            FailedSend.POSSIBLY_SENT,
            id="pre-create-answer-noted",
        ),
    ],
)
def test_a_failed_internal_transfer_send_is_classified_by_the_shared_rule_and_pre_create(
    exc: Exception, window: Armed | None, kind: FailedSend
) -> None:
    assert failed_transfer(exc, window) is kind


def test_the_shared_rule_knows_nothing_of_pre_create() -> None:
    # The bank transfers share it: only the internal transfer reads pre_create's answer
    window = armed_window(1, 2)

    assert failed_send(stopped_at_pre_create(noted=False), window) is FailedSend.POSSIBLY_SENT
