"""The final gate's $1 withdrawal, driven offline in a run of the transfers section alone.

The deposit's screen comes first and is declined, so each run's one transfer request is the
withdrawal's. The gate account is the default unless a test names another, so the withdrawal is
sent on it; the refusal check a gate account other than the default gets is in
``test_final_gate_deposit``. The transfers listing the read-back reads holds the withdrawal's
record, naming the default account, unless a test replaces it.
"""

import dataclasses
from typing import Any
from urllib.parse import parse_qsl

import httpx2
import pytest

from greenrobin_stocks import (
    Account,
    BankTransfer,
    Client,
    FullLoginRequiredError,
    UnexpectedResponseError,
)
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.integration.final_gate.bank_link import (
    ACCOUNT_DIFFERS,
    ACCOUNT_MATCHES,
    ACCOUNT_NOT_SHOWN,
    LINKS_NOT_READ,
    NO_SINGLE_LINK,
    ROUTING_NOTE,
    account_outcome,
    refused_for_another_account,
)
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.output import RAISED_BEFORE_SENDING, REASON_PREFIX
from tests.integration.final_gate.run import FAILED_EXIT, FAILED_STEP, run, run_ended
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.steps import INTERNAL_TRANSFER, WITHDRAWAL, GateSection
from tests.integration.final_gate.transfer_result import CHECK_HISTORY
from tests.integration.final_gate.withdrawal import (
    CASH_SHORT,
    NOT_FOUND,
    OTHER_ACCOUNT,
    withdrawable,
)
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FINAL_GATE_BANK_LINK,
    FINAL_GATE_ELSEWHERE_REFUSED,
    FINAL_GATE_GATE_NUMBER,
    FINAL_GATE_REASON,
    FINAL_GATE_TRANSFER_ACCOUNTS,
    FINAL_GATE_TRANSFERS,
    FINAL_GATE_WITHDRAWAL_ID,
    FinalGateDepositReply,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenarioFactory,
    masked_reason,
    refusal,
    with_gate,
)
from tests.integration.live_login import SETUP_MESSAGE

pytestmark = pytest.mark.unit

API = "https://api.robinhood.com"
GATE = FINAL_GATE_ACCOUNTS[1]
OTHER = FINAL_GATE_ACCOUNTS[0]
NAME = WITHDRAWAL.name
DECLINE_DEPOSIT_THEN_APPROVE = f"no\n{APPROVAL_WORD}\n"
DEFAULT_ROW = f"{NAME} (default account)"
PERCENT_ENCODED_GATE = "".join(f"%{ord(character):02X}" for character in GATE.number)
"""The gate account's number with every character percent-encoded, which the library reads as
another account's, since it compares an account URL's segment as sent."""
ONLY_THE_DEFAULT_ROW = f"no\n{APPROVAL_WORD}\n{APPROVAL_WORD}\n"
"""With a gate account other than the default: decline the deposit's refusal check, so its
default-account row isn't offered, then approve the withdrawal's refusal check and the default
account's withdrawal."""
TRANSFERS_ONLY = selecting({GateSection.TRANSFERS}, "--only")
GATE_REASON = f"{REASON_PREFIX}detail: {FINAL_GATE_REASON} for {{A1}}"
"""A refusal's reason line on the default account's row: the planted reason names the gate
account, which that row's screen shows by its label."""


def record(**fields: object) -> dict[str, object]:
    """The withdrawal's record as the transfers listing gives it, ``fields`` changed."""
    found: dict[str, object] = {
        "id": FINAL_GATE_WITHDRAWAL_ID,
        "state": "pending",
        "amount": "1.00",
        "direction": "withdraw",
        "account": f"{API}/accounts/{GATE.number}/",
        "account_id": GATE.number,
        "created_at": "2023-11-01T15:00:00Z",
    }
    return {key: value for key, value in {**found, **fields}.items() if value is not None}


def start(
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    typed: str = DECLINE_DEPOSIT_THEN_APPROVE,
    *,
    account_number: str | None = None,
    **overrides: Any,
) -> FinalGateRun:
    overrides.setdefault("bank_links", [FINAL_GATE_BANK_LINK])
    scenario = scenario_factory(**overrides)
    arguments = dataclasses.replace(
        scenario.arguments, selection=TRANSFERS_ONLY, account_number=account_number
    )
    setup = setup_factory(typed, confirm=APPROVAL_WORD)
    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    return FinalGateRun(setup, code)


def withdrawals(http: HttpMock) -> list[httpx2.Request]:
    return [
        call.request
        for call in http.calls
        if call.request.method == "POST"
        and str(call.request.url) == FINAL_GATE_TRANSFERS
        and dict(parse_qsl(call.request.content.decode())).get("direction") == "withdraw"
    ]


MAY_HAVE_BEEN_MADE = "the transfer may have been made"
"""The library's clause, in a transfer error's message, that ends with the ref_id sent."""


def with_ref_id(outcome: str, posted: httpx2.Request) -> str:
    """``outcome`` with the ref_id ``posted`` sent, where the library's message names it."""
    head = outcome.removesuffix(f"; {CHECK_HISTORY}")
    assert MAY_HAVE_BEEN_MADE in head
    assert head != outcome
    ref_id = dict(parse_qsl(posted.content.decode()))["ref_id"]
    return f"{head}; its ref_id is {ref_id}; {CHECK_HISTORY}"


def test_an_approved_withdrawal_is_sent_once_from_the_gate_account_and_read_back(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    (sent,) = withdrawals(http)
    form = dict(parse_qsl(sent.content.decode()))
    assert (form["amount"], form["direction"], form["account_id"]) == ("1", "withdraw", GATE.number)
    assert form["ach_relationship"] == FINAL_GATE_BANK_LINK["url"]
    (screen,) = [block for block in ran.screens if f"step: {NAME}" in block]
    assert f"request: POST {FINAL_GATE_TRANSFERS}" in screen
    assert ROUTING_NOTE in screen
    after = http.calls[[call.request for call in http.calls].index(sent) + 1 :]
    urls = [str(call.request.url).split("?")[0] for call in after]
    assert urls[0] == FINAL_GATE_TRANSFERS
    assert urls.count(FINAL_GATE_TRANSFERS) == 1
    assert ran.outcome(NAME) == ACCOUNT_MATCHES
    assert ran.code == 0


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        pytest.param({"bank_links": []}, NO_SINGLE_LINK, id="no-link"),
        pytest.param(
            {"bank_links": FinalGateRefusal(500, "planted")}, LINKS_NOT_READ, id="listing-fails"
        ),
        pytest.param({"accounts": with_gate(withdrawable="0.99")}, CASH_SHORT, id="under-a-dollar"),
        pytest.param({"accounts": with_gate(withdrawable=None)}, CASH_SHORT, id="not-reported"),
        pytest.param(
            {"accounts": with_gate(cash="1.50", unsettled_funds="0.60")}, CASH_SHORT, id="unsettled"
        ),
    ],
)
def test_a_withdrawal_its_checks_refuse_is_skipped_with_nothing_sent_and_no_screen(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    overrides: dict[str, Any],
    reason: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, **overrides)

    assert ran.outcome(NAME) == f"skipped, {reason}"
    assert not ran.screened(NAME)
    assert withdrawals(http) == []


def test_a_declined_withdrawal_sends_nothing(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, "no\nno\n")

    assert ran.outcome(NAME) == "declined"
    assert withdrawals(http) == []


@pytest.mark.parametrize(
    ("reply", "outcome", "reason"),
    [
        pytest.param(
            refusal("detail"),
            "rejected, RequestRefusedError, status 400",
            GATE_REASON,
            id="refused",
        ),
        pytest.param(
            httpx2.ReadTimeout("planted"),
            f"unconfirmed, RequestTimeoutError, no status; {CHECK_HISTORY}",
            None,
            id="timeout",
        ),
        # A 408 or 409 may answer a request Robinhood took: the withdrawal may have been made
        pytest.param(
            refusal("detail", 409),
            f"unconfirmed, RequestRefusedError, status 409; {CHECK_HISTORY}",
            GATE_REASON,
            id="409",
        ),
        pytest.param(
            "<html>planted, not json</html>",
            f"unconfirmed, UnexpectedResponseError, status 201, body is not JSON; {CHECK_HISTORY}",
            None,
            id="unreadable",
        ),
        # Refused for another reason, by a record naming this account: the run goes on
        pytest.param(
            {"id": None},
            "unconfirmed, UnexpectedResponseError, status 200, the reply can't be read as a "
            "BankTransfer (it has no id); the transfer may have been made: read the bank transfers "
            f"before trying again; {CHECK_HISTORY}",
            None,
            id="no-id",
        ),
    ],
)
def test_a_failed_withdrawal_is_sent_once_and_never_counts_as_run(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    reply: FinalGateDepositReply,
    outcome: str,
    reason: str | None,
) -> None:
    scenario = final_gate_scenario(
        accounts=FINAL_GATE_TRANSFER_ACCOUNTS,
        named_account=FINAL_GATE_GATE_NUMBER,
        bank_links=[FINAL_GATE_BANK_LINK],
        withdrawal_reply=reply,
    )
    arguments = dataclasses.replace(scenario.arguments, selection=TRANSFERS_ONLY)
    setup = final_gate_setup(ONLY_THE_DEFAULT_ROW, confirm=APPROVAL_WORD)

    ended = run_ended(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    ran = FinalGateRun(setup, ended.code)
    (sent,) = withdrawals(http)
    expected = with_ref_id(outcome, sent) if MAY_HAVE_BEEN_MADE in outcome else outcome
    assert ran.outcome(DEFAULT_ROW) == expected
    following = ran.outside[ran.outside.index(f"{DEFAULT_ROW}: {expected}") + 1 :]
    assert following[:1] == ([reason] if reason else [f"{INTERNAL_TRANSFER.name}: declined"])
    assert ended.code == 0
    # A refusal doesn't count as run: the run sheet's $1 withdrawal entry says why.
    assert DEFAULT_ROW in ended.not_run


def test_another_withdrawals_record_isnt_read_as_this_ones(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN only an earlier $1 withdrawal from the gate account listed, not this run's
    earlier = record(id="0c0000ee-0000-4000-8000-0000000000ef")

    ran = start(final_gate_setup, final_gate_scenario, transfers=[earlier])

    assert ran.outcome(NAME) == f"{NOT_FOUND}; {CHECK_HISTORY}"
    assert ran.outside[-1] == f"{FAILED_STEP}{NAME}"


@pytest.mark.parametrize(
    "listed",
    [
        pytest.param([record(account_id=OTHER.number)], id="account-id"),
        pytest.param(
            [record(account_id=None, account=f"{API}/accounts/{OTHER.number}/")], id="account-url"
        ),
        pytest.param(
            [record(account_id=None, account=f"{API}/accounts/{PERCENT_ENCODED_GATE}/")],
            id="gate-account-url-percent-encoded",
        ),
        pytest.param([record(account_id=12345)], id="account-id-not-text"),
    ],
)
def test_a_withdrawal_read_back_from_another_account_stops_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    listed: list[dict[str, object]],
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, transfers=listed)

    assert ran.outside[-2:] == [
        f"{NAME}: {ACCOUNT_DIFFERS}; {CHECK_HISTORY}",
        f"stopped at {NAME}: {OTHER_ACCOUNT}",
    ]
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize(
    "reply",
    [
        pytest.param({"account_id": OTHER.number}, id="account-id"),
        pytest.param({"account": f"{API}/accounts/{OTHER.number}/"}, id="account-url"),
    ],
)
def test_a_withdrawal_the_library_refuses_for_naming_another_account_stops_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    reply: dict[str, object],
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, withdrawal_reply=reply)

    (sent,) = withdrawals(http)
    assert ran.outside[-2:] == [
        f"{NAME}: {with_ref_id(FINAL_GATE_ELSEWHERE_REFUSED, sent)}",
        f"stopped at {NAME}: {OTHER_ACCOUNT}",
    ]
    assert ran.outcome(INTERNAL_TRANSFER.name) is None
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize(
    ("reply", "another"),
    [
        pytest.param({"account_id": "5qr771113"}, False, id="account-id-in-lower-case"),
        pytest.param(
            {"account": f"{API}/accounts/5QR%3771113/"}, True, id="account-url-percent-encoded"
        ),
    ],
)
def test_a_refused_reply_names_another_account_as_the_library_counts_it(
    reply: dict[str, object], another: bool
) -> None:
    # GIVEN a 2xx reply the library refused, naming the account 5QR771113 in another form
    error = UnexpectedResponseError(method="POST", url=FINAL_GATE_TRANSFERS, status=200, body=reply)

    # THEN it names another account only where the library's rule says so: letter case
    # ignored, an account URL's segment compared as sent
    assert refused_for_another_account(error, "5QR771113") is another


@pytest.mark.parametrize(
    ("listed", "outcome"),
    [
        pytest.param(
            [record(account_id=None, account=None)],
            f"{ACCOUNT_NOT_SHOWN}; {CHECK_HISTORY}",
            id="no-account",
        ),
        pytest.param(
            [record(account_id=None, account=f"{API}/positions/1/")],
            f"{ACCOUNT_NOT_SHOWN}; {CHECK_HISTORY}",
            id="unknown-forms",
        ),
        pytest.param([], f"{NOT_FOUND}; {CHECK_HISTORY}", id="not-listed"),
        pytest.param(
            FinalGateRefusal(404, {}),
            f"sent, not read back, RequestRefusedError, status 404; {CHECK_HISTORY}",
            id="read-refused",
        ),
    ],
)
def test_a_withdrawal_whose_account_isnt_shown_fails_the_step_and_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    listed: object,
    outcome: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, transfers=listed)

    assert ran.outcome(NAME) == outcome
    assert ran.outside[-1] == f"{FAILED_STEP}{NAME}"
    assert len(withdrawals(http)) == 1
    assert ran.code == FAILED_EXIT


def transfer(**fields: object) -> BankTransfer:
    return build(BankTransfer, record(**fields))


@pytest.mark.parametrize(
    ("fields", "words"),
    [
        pytest.param({}, ACCOUNT_MATCHES, id="both-forms"),
        pytest.param({"account_id": None}, ACCOUNT_MATCHES, id="account-url-only"),
        pytest.param({"account": None}, ACCOUNT_MATCHES, id="account-id-only"),
        pytest.param({"account_id": GATE.number.lower()}, ACCOUNT_MATCHES, id="lower-case-id"),
        pytest.param(
            {"account": f"{API}/accounts/{OTHER.number}/"}, ACCOUNT_DIFFERS, id="other-account-url"
        ),
        pytest.param({"account_id": OTHER.number}, ACCOUNT_DIFFERS, id="other-account-id"),
        pytest.param(
            {"account_id": None, "account": f"{API}/accounts/{PERCENT_ENCODED_GATE}/"},
            ACCOUNT_DIFFERS,
            id="percent-encoded-account-url",
        ),
        pytest.param({"account_id": ""}, ACCOUNT_DIFFERS, id="empty-account-id"),
        pytest.param({"account_id": 12345}, ACCOUNT_DIFFERS, id="account-id-not-text"),
        pytest.param({"account_id": None, "account": None}, ACCOUNT_NOT_SHOWN, id="neither"),
        pytest.param(
            {"account_id": None, "account": f"{API}/positions/1/"},
            ACCOUNT_NOT_SHOWN,
            id="url-not-an-accounts",
        ),
    ],
)
def test_a_records_account_is_worded_by_the_librarys_rule(
    fields: dict[str, object], words: str
) -> None:
    assert account_outcome(transfer(**fields), GATE.number) == words


def account(**fields: str | None) -> Account:
    found = {"cash": "5.00", "unsettled_funds": "0.00", "cash_available_for_withdrawal": "5.00"}
    return build(Account, {**found, **fields})


def test_withdrawable_needs_both_cash_figures_to_cover_a_dollar() -> None:
    assert withdrawable(account(cash_available_for_withdrawal="1.00"))
    assert withdrawable(account(cash="1.40", unsettled_funds="0.40"))
    assert not withdrawable(account(cash_available_for_withdrawal="0.99"))
    assert not withdrawable(account(cash="1.40", unsettled_funds="0.41"))
    assert not withdrawable(account(cash_available_for_withdrawal=None))
    assert not withdrawable(account(unsettled_funds=None))


def test_a_withdrawal_answered_with_an_empty_body_is_unconfirmed(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, withdrawal_reply="")

    (sent,) = withdrawals(http)
    assert ran.outcome(NAME) == with_ref_id(
        "unconfirmed, UnexpectedResponseError, status 201, the reply can't be read as a "
        "BankTransfer (it has no body); the transfer may have been made: read the bank "
        f"transfers before trying again; {CHECK_HISTORY}",
        sent,
    )


def test_a_full_login_needed_at_the_withdrawal_stops_with_the_setup_message(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, withdrawal_reply=FullLoginRequiredError())

    assert ran.code == FAILED_EXIT
    assert ran.outside[-1] == SETUP_MESSAGE
    assert ran.outcome(NAME) is None
    assert len(withdrawals(http)) == 1


def test_a_full_login_needed_at_the_withdrawals_read_back_says_the_dollar_may_have_moved(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN the bank transfers read once for the confirmation screen, then a lost session at
    # the withdrawal's read-back
    scenario = final_gate_scenario(bank_links=[FINAL_GATE_BANK_LINK])
    arguments = dataclasses.replace(scenario.arguments, selection=TRANSFERS_ONLY)
    setup = final_gate_setup(DECLINE_DEPOSIT_THEN_APPROVE, confirm=APPROVAL_WORD)
    real = setup.client.get_bank_transfers
    reads: list[int] = []

    def lost_on_the_second_read() -> Any:
        reads.append(1)
        if len(reads) > 1:
            raise FullLoginRequiredError
        return real()

    monkeypatch.setattr(setup.client, "get_bank_transfers", lost_on_the_second_read)

    # WHEN the run sends the withdrawal and reads it back
    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    # THEN the step's line says it was sent, and the stop lists it as possibly moved
    ran = FinalGateRun(setup, code)
    assert (
        ran.outcome(NAME)
        == "sent, not read back, FullLoginRequiredError, no status; check the app's history"
    )
    assert ran.outside[-2:] == [SETUP_MESSAGE, f"money may have moved: {NAME}"]
    assert len(withdrawals(http)) == 1
    assert code == FAILED_EXIT


def test_a_withdrawal_that_never_connected_reads_not_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, withdrawal_reply=httpx2.ConnectError("x"))

    assert ran.outcome(NAME) == "skipped, not sent, ConnectionFailedError, no status"
    assert len(withdrawals(http)) == 1


def test_a_withdrawal_that_fails_before_its_approval_reads_not_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refused_before_any_request(*args: object, **kwargs: object) -> object:
        raise ValueError("planted")

    monkeypatch.setattr(Client, "withdraw_funds_to_bank_account", refused_before_any_request)

    ran = start(final_gate_setup, final_gate_scenario)

    assert ran.outcome(NAME) == "skipped, not sent, ValueError, no status"
    assert withdrawals(http) == []


# A gate account other than the default: the $1 withdrawal is also sent on the default account


def test_after_the_refusal_check_the_withdrawal_is_sent_once_on_the_default_account_and_read_back(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup, final_gate_scenario, ONLY_THE_DEFAULT_ROW, account_number=OTHER.number
    )

    (sent,) = withdrawals(http)
    form = dict(parse_qsl(sent.content.decode()))
    assert (form["amount"], form["account_id"]) == ("1", GATE.number)
    (screen,) = [block for block in ran.screens if f"step: {DEFAULT_ROW}" in block]
    assert ROUTING_NOTE in screen
    assert ran.outcome(NAME) == RAISED_BEFORE_SENDING
    assert ran.outcome(DEFAULT_ROW) == ACCOUNT_MATCHES
    assert not any(n in line for line in ran.lines for n in (OTHER.number, GATE.number))
    assert ran.code == 0


def test_a_declined_default_account_withdrawal_sends_nothing(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        f"no\n{APPROVAL_WORD}\nno\n",
        account_number=OTHER.number,
    )

    assert ran.outcome(DEFAULT_ROW) == "declined"
    assert withdrawals(http) == []


def test_a_refused_default_account_withdrawal_is_rejected_with_its_reason(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        ONLY_THE_DEFAULT_ROW,
        account_number=OTHER.number,
        withdrawal_reply=refusal("detail"),
    )

    outcome = "rejected, RequestRefusedError, status 400"
    assert ran.outcome(DEFAULT_ROW) == outcome
    assert ran.outside[ran.outside.index(f"{DEFAULT_ROW}: {outcome}") + 1] == masked_reason(
        "detail"
    )
    assert len(withdrawals(http)) == 1


def test_a_default_account_withdrawal_read_back_from_another_account_stops_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        ONLY_THE_DEFAULT_ROW,
        account_number=OTHER.number,
        transfers=[record(account_id=OTHER.number)],
    )

    assert ran.outside[-2:] == [
        f"{DEFAULT_ROW}: {ACCOUNT_DIFFERS}; {CHECK_HISTORY}",
        f"stopped at {DEFAULT_ROW}: {OTHER_ACCOUNT}",
    ]
    assert ran.code == FAILED_EXIT


def test_a_default_account_withdrawal_recorded_against_another_account_stops_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        ONLY_THE_DEFAULT_ROW,
        account_number=OTHER.number,
        withdrawal_reply={"account_id": OTHER.number},
    )

    (sent,) = withdrawals(http)
    assert ran.outside[-2:] == [
        f"{DEFAULT_ROW}: {with_ref_id(FINAL_GATE_ELSEWHERE_REFUSED, sent)}",
        f"stopped at {DEFAULT_ROW}: {OTHER_ACCOUNT}",
    ]
    assert ran.outcome(INTERNAL_TRANSFER.name) is None
    assert ran.code == FAILED_EXIT


def test_a_default_account_withdrawal_the_library_refuses_reads_not_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        ONLY_THE_DEFAULT_ROW,
        account_number=OTHER.number,
        accounts=with_gate(brokerage_account_type="ira_traditional"),
    )

    assert ran.outcome(DEFAULT_ROW) == "skipped, not sent, ValueError, no status"
    assert withdrawals(http) == []


def test_the_default_account_withdrawal_reads_the_default_accounts_cash(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN a gate account with cash to spare and a default short of $1
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        ONLY_THE_DEFAULT_ROW,
        account_number=OTHER.number,
        accounts=with_gate(withdrawable="0.99"),
    )

    assert ran.outcome(DEFAULT_ROW) == f"skipped, {CASH_SHORT}"
    assert not ran.screened(DEFAULT_ROW)
    assert withdrawals(http) == []
