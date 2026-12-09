"""The final-gate tool's $1 deposit step, driven offline on the harness client through the gate.

Every run takes ``final_gate_setup``'s collaborators and ``final_gate_scenario``'s answers with
every order step skipped for want of a quote, so the deposit's approval screen is the run's
first and only one. "No deposit sent" means ``http.calls`` holds no POST to the transfers URL.
Each test asserts the deposit's own line, row, requests and screen, and its row's place
beside its neighbours only.
"""

import dataclasses
import io
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl

import httpx2
import pytest

from greenrobin_stocks import BankAccount, BankTransfer, Client, FullLoginRequiredError
from greenrobin_stocks._models.base import build
from tests.conftest import API, HttpMock
from tests.integration.final_gate.bank_link import (
    ACCOUNT_DIFFERS,
    ACCOUNT_MATCHES,
    ACCOUNT_NOT_SHOWN,
    LINKED_ACCOUNT_NOT_SHOWN,
    LINKED_TO_GATE_ACCOUNT,
    LINKS_NOT_READ,
    NO_RECORD,
    NO_SINGLE_LINK,
    linked_account_number,
    usable_link,
)
from tests.integration.final_gate.deposit import (
    DEPOSIT_AMOUNT,
    deposit_outcome,
)
from tests.integration.final_gate.gate import APPROVAL_WORD, Gate, Refused
from tests.integration.final_gate.output import (
    CANCEL_NOTE,
    REASON_PREFIX,
    SCREEN_OPEN,
    Ending,
    GateAccount,
    Screen,
)
from tests.integration.final_gate.run import (
    EVERY_STEP_SKIPPED,
    STOP_EXIT,
    RunArguments,
    run_ended,
)
from tests.integration.final_gate.safeguards import (
    Session,
)
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.steps import STEPS, GateSection, Section
from tests.integration.final_gate.transfer_result import CHECK_HISTORY
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FINAL_GATE_BANK_ID,
    FINAL_GATE_BANK_LINK,
    FINAL_GATE_FRACTIONAL,
    FINAL_GATE_OPTION_ID,
    FINAL_GATE_REASON,
    FINAL_GATE_STOCK,
    FINAL_GATE_TRANSFER_ID,
    FINAL_GATE_TRANSFER_STATE,
    FINAL_GATE_TRANSFERS,
    FINAL_GATE_XSP_ID,
    SCENARIO_SECTIONS,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenario,
    FinalGateScenarioFactory,
    masked_reason,
    refusal,
    screen_blocks,
)
from tests.integration.live_login import SETUP_MESSAGE

pytestmark = pytest.mark.unit

REFUSED_FIELD = "detail"
"""The field a planted refusal's reason is under."""

LINKED = FINAL_GATE_ACCOUNTS[0]
"""The account the scenario's bank link is linked to."""
GATE = FINAL_GATE_ACCOUNTS[1]
NAMED = FINAL_GATE_ACCOUNTS[2]
"""A listed account other than the default, for a run that names it."""
STEP_NAME = "$1 deposit"
XSP_NAME = "XSP buy limit"
WITHDRAWAL_NAME = "$1 withdrawal"
PRODUCT_NAME = "product order"
APPROVE = f"{APPROVAL_WORD}\n"
NO_QUOTE = (None, None)
SECOND_ID = "0b000002-0000-4000-8000-0000000000b2"
SECOND_LINK: Mapping[str, object] = {
    **FINAL_GATE_BANK_LINK,
    "id": SECOND_ID,
    "url": f"https://api.robinhood.com/ach/relationships/{SECOND_ID}/",
}


def link(**changes: object) -> Mapping[str, object]:
    """The scenario's usable bank link with some of its fields changed."""
    return {**FINAL_GATE_BANK_LINK, **changes}


@dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run: its collaborators and exit code, the scenario it ran, its deposit calls and
    the steps it didn't run."""

    scenario: FinalGateScenario
    deposit_calls: int
    not_run: tuple[str, ...]

    def index_of(self, name: str) -> int:
        return next(
            index for index, line in enumerate(self.outside) if line.startswith(f"{name}: ")
        )


def start(  # noqa: PLR0913 -- the run's knobs a test varies
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    monkeypatch: pytest.MonkeyPatch,
    typed: str = APPROVE,
    *,
    terminal: bool = True,
    account_number: str | None = None,
    sections: frozenset[GateSection] = frozenset({GateSection.TRANSFERS}),
    **overrides: Any,
) -> Ran:
    """Run the transfers, the deposit's link and reply given, other sections' steps unscreened."""
    overrides.setdefault("bank_links", [FINAL_GATE_BANK_LINK])
    # No withdrawable cash, so the withdrawal after the deposit skips unscreened, and no
    # account typed individual, so the internal transfer after it finds no second account.
    overrides.setdefault(
        "accounts",
        tuple(
            dataclasses.replace(account, withdrawable=None, brokerage_account_type="joint")
            for account in FINAL_GATE_ACCOUNTS
        ),
    )
    symbols = (
        FINAL_GATE_STOCK,
        FINAL_GATE_FRACTIONAL,
        *(account.held for account in FINAL_GATE_ACCOUNTS),
    )
    every_symbol: dict[str, tuple[str | None, str | None]] = dict.fromkeys(symbols, NO_QUOTE)
    scenario = scenario_factory(
        positions=[],
        quotes=every_symbol,
        option_quotes={FINAL_GATE_OPTION_ID: NO_QUOTE, FINAL_GATE_XSP_ID: NO_QUOTE},
        **overrides,
    )
    setup = setup_factory(typed, terminal=terminal, confirm=APPROVAL_WORD)
    calls = count_deposits(setup.client, monkeypatch)
    arguments: RunArguments = dataclasses.replace(
        scenario.arguments,
        account_number=account_number,
        selection=selecting(sections, SCENARIO_SECTIONS),
    )
    ended = run_ended(
        arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
    )
    return Ran(setup, ended.code, scenario, len(calls), ended.not_run)


def count_deposits(client: Client, monkeypatch: pytest.MonkeyPatch) -> list[None]:
    """Record each call of the client's deposit method, which still runs as it is."""
    calls: list[None] = []
    original: Callable[..., BankTransfer | None] = client.deposit_funds_to_robinhood_account

    def counted(*args: Any, **kwargs: Any) -> BankTransfer | None:
        calls.append(None)
        return original(*args, **kwargs)

    monkeypatch.setattr(client, "deposit_funds_to_robinhood_account", counted)
    return calls


def deposits(http: HttpMock) -> list[httpx2.Request]:
    return [
        call.request
        for call in http.calls
        if call.request.method == "POST" and str(call.request.url) == FINAL_GATE_TRANSFERS
    ]


def form_of(request: httpx2.Request) -> dict[str, str]:
    return dict(parse_qsl(request.content.decode()))


def deposit_screen() -> Screen:
    return Screen(
        STEP_NAME, GateAccount(GATE.number, GATE.type or "", {}), None, ending=Ending.NO_CANCEL
    )


def deposit_post(ref_id: str = "a") -> httpx2.Request:
    return httpx2.Request("POST", FINAL_GATE_TRANSFERS, data={"amount": "1", "ref_id": ref_id})


def test_armed_without_resend_passes_the_approved_request_once_and_refuses_its_resend() -> None:
    stdout = io.StringIO()
    gate = Gate(io.StringIO(f"{APPROVE}{APPROVE}"), stdout)

    with gate.armed(deposit_screen(), resend=False):
        gate.check(deposit_post())
        with pytest.raises(Refused):
            gate.check(deposit_post())

    assert stdout.getvalue().splitlines().count(SCREEN_OPEN) == 1


def test_armed_keeps_its_identical_resend_by_default() -> None:
    stdout = io.StringIO()
    gate = Gate(io.StringIO(APPROVE), stdout)

    with gate.armed(deposit_screen()):
        gate.check(deposit_post())
        gate.check(deposit_post())

    assert stdout.getvalue().splitlines().count(SCREEN_OPEN) == 1


def test_a_401_resend_of_the_deposit_is_refused_and_nothing_more_is_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    final_gate_scenario(deposit_reply=refusal(REFUSED_FIELD, 401))
    setup = final_gate_setup(APPROVE)
    link_url = str(FINAL_GATE_BANK_LINK["url"])

    with (
        pytest.raises(Refused),
        setup.gate.armed(deposit_screen(), resend=False),
    ):
        setup.client.deposit_funds_to_robinhood_account(
            link_url, DEPOSIT_AMOUNT, account_number=GATE.number
        )

    assert len(deposits(http)) == 1


@pytest.mark.parametrize(
    ("account_number", "account"), [(None, GATE), (NAMED.number, NAMED)], ids=["default", "named"]
)
def test_an_approved_deposit_sends_one_post_to_the_gate_account_as_its_screen_shows(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    account_number: str | None,
    account: Any,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        account_number=account_number,
        deposit_reply={"account_id": account.number},
    )

    sent = deposits(http)
    assert len(sent) == 1
    assert form_of(sent[0]) == {
        "amount": "1",
        "direction": "deposit",
        "ach_relationship": FINAL_GATE_BANK_LINK["url"],
        "ref_id": form_of(sent[0])["ref_id"],
        "account_id": account.number,
    }
    [screen] = screen_blocks(ran.lines)
    assert screen[:3] == [
        f"step: {STEP_NAME}",
        f"account type: {account.type}",
        f"request: POST {FINAL_GATE_TRANSFERS}",
    ]
    body = screen[3].removeprefix("body: ")
    assert "account_id={id}" in body
    assert body.replace("{id}", account.number) == sent[0].content.decode()
    assert not any(line.startswith("most it can cost") for line in screen)
    assert CANCEL_NOTE not in screen
    assert ran.outcome(STEP_NAME) == ACCOUNT_MATCHES
    assert ran.deposit_calls == 1
    assert ran.code == 0


@pytest.mark.parametrize(
    ("reply", "outcome"),
    [
        pytest.param({}, ACCOUNT_MATCHES, id="matches"),
        pytest.param(
            {"account_id": NAMED.number}, f"{ACCOUNT_DIFFERS}; {CHECK_HISTORY}", id="differs"
        ),
        pytest.param({"account_id": None}, f"{ACCOUNT_NOT_SHOWN}; {CHECK_HISTORY}", id="null"),
        pytest.param("", f"{NO_RECORD}; {CHECK_HISTORY}", id="empty-body"),
    ],
)
def test_the_deposit_record_gives_its_outcome(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    reply: Mapping[str, object] | str,
    outcome: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, monkeypatch, deposit_reply=reply)

    assert ran.outcome(STEP_NAME) == outcome
    assert len(deposits(http)) == 1


def test_deposit_outcome_reads_account_id_from_the_record() -> None:
    def record(**fields: object) -> BankTransfer:
        return build(BankTransfer, {"id": FINAL_GATE_TRANSFER_ID, **fields})

    assert deposit_outcome(record(account_id=GATE.number), GATE.number) == ACCOUNT_MATCHES
    assert deposit_outcome(record(account_id=NAMED.number), GATE.number) == ACCOUNT_DIFFERS
    assert deposit_outcome(record(account_id=None), GATE.number) == ACCOUNT_NOT_SHOWN
    assert deposit_outcome(record(), GATE.number) == ACCOUNT_NOT_SHOWN
    assert deposit_outcome(None, GATE.number) == NO_RECORD


def test_the_deposit_amount_is_one_dollar() -> None:
    assert Decimal(1) == DEPOSIT_AMOUNT


@pytest.mark.parametrize("typed", ["no\n", "\n", f" {APPROVAL_WORD}x\n", ""])
def test_a_declined_deposit_sends_nothing_and_the_run_goes_on_to_the_withdrawal(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    typed: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, monkeypatch, typed)

    assert ran.outcome(STEP_NAME) == "declined"
    assert deposits(http) == []
    assert ran.outcome(WITHDRAWAL_NAME) is not None
    assert ran.index_of(STEP_NAME) < ran.index_of(WITHDRAWAL_NAME)
    assert ran.code == 0


@pytest.mark.parametrize(
    ("reply", "outcome", "reason"),
    [
        pytest.param(
            refusal(REFUSED_FIELD),
            "rejected, RequestRefusedError, status 400",
            masked_reason(REFUSED_FIELD),
            id="refused",
        ),
        pytest.param(
            refusal(REFUSED_FIELD, 500),
            f"unconfirmed, RequestRefusedError, status 500; {CHECK_HISTORY}",
            masked_reason(REFUSED_FIELD),
            id="5xx",
        ),
        # A 408 or 409 may answer a request Robinhood took: the deposit may have been made
        pytest.param(
            refusal(REFUSED_FIELD, 408),
            f"unconfirmed, RequestRefusedError, status 408; {CHECK_HISTORY}",
            masked_reason(REFUSED_FIELD),
            id="408",
        ),
        pytest.param(
            refusal(REFUSED_FIELD, 409),
            f"unconfirmed, RequestRefusedError, status 409; {CHECK_HISTORY}",
            masked_reason(REFUSED_FIELD),
            id="409",
        ),
        pytest.param(
            httpx2.ReadTimeout("planted"),
            f"unconfirmed, RequestTimeoutError, no status; {CHECK_HISTORY}",
            None,
            id="timeout",
        ),
        pytest.param(
            "<html>planted, not json</html>",
            f"unconfirmed, UnexpectedResponseError, status 201, body is not JSON; {CHECK_HISTORY}",
            None,
            id="unreadable",
        ),
        pytest.param(
            refusal(REFUSED_FIELD, 401),
            f"unconfirmed, Refused, no status; {CHECK_HISTORY}",
            None,
            id="401-resend",
        ),
    ],
)
def test_a_failed_deposit_is_sent_once_never_again_and_the_run_goes_on(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    reply: object,
    outcome: str,
    reason: str | None,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, monkeypatch, deposit_reply=reply)

    assert ran.outcome(STEP_NAME) == outcome
    following = ran.outside[ran.index_of(STEP_NAME) + 1]
    if reason is None:
        assert not following.startswith(REASON_PREFIX)
    else:
        assert following == reason
    assert len(deposits(http)) == 1
    assert ran.deposit_calls == 1
    assert ran.outcome(WITHDRAWAL_NAME) is not None
    assert ran.index_of(STEP_NAME) < ran.index_of(WITHDRAWAL_NAME)
    assert ran.code == 0
    # A refusal reads unanswered, as the internal transfer's does: it doesn't show which
    # account Robinhood routes the money to, so it mustn't move the passing tag.
    assert STEP_NAME in ran.not_run


def test_a_full_login_needed_at_the_deposit_stops_with_the_setup_message(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = start(
        final_gate_setup, final_gate_scenario, monkeypatch, deposit_reply=FullLoginRequiredError()
    )

    assert ran.code == STOP_EXIT
    assert ran.outside[-1] == SETUP_MESSAGE
    assert ran.outcome(STEP_NAME) is None
    assert ran.outcome(XSP_NAME) is None
    assert len(deposits(http)) == 1


@pytest.mark.parametrize(
    ("links", "reason"),
    [
        pytest.param([], NO_SINGLE_LINK, id="none"),
        pytest.param([FINAL_GATE_BANK_LINK, SECOND_LINK], NO_SINGLE_LINK, id="two-usable"),
        pytest.param(
            [link(unlinked_at="2026-01-02T03:04:05Z")], NO_SINGLE_LINK, id="only-unlinked"
        ),
        pytest.param([link(verified=False)], NO_SINGLE_LINK, id="unverified"),
        pytest.param([link(verified=None)], NO_SINGLE_LINK, id="verified-unknown"),
        pytest.param([link(url=None)], NO_SINGLE_LINK, id="no-url"),
        pytest.param(FinalGateRefusal(500, "planted"), LINKS_NOT_READ, id="listing-fails"),
        pytest.param(
            [link(account=f"{API}/accounts/{GATE.number}/")],
            LINKED_TO_GATE_ACCOUNT,
            id="linked-to-the-gate-account",
        ),
        pytest.param([link(account=None)], LINKED_ACCOUNT_NOT_SHOWN, id="no-linked-account"),
        pytest.param(
            [link(account=f"{API}/positions/{LINKED.number}/")],
            LINKED_ACCOUNT_NOT_SHOWN,
            id="linked-account-unreadable",
        ),
    ],
)
def test_without_a_single_usable_link_the_deposit_is_skipped_with_nothing_sent(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    links: object,
    reason: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, monkeypatch, typed=APPROVE, bank_links=links)

    assert ran.outcome(STEP_NAME) == f"skipped, {reason}"
    assert screen_blocks(ran.lines) == []
    assert ran.setup.stdin.read() == APPROVE
    assert deposits(http) == []
    assert ran.deposit_calls == 0
    assert ran.outside[-1].startswith(f"{EVERY_STEP_SKIPPED}transfers: ")
    assert ran.code == STOP_EXIT


def test_a_gate_account_that_the_bank_link_is_linked_to_skips_the_deposit_with_nothing_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, monkeypatch, account_number=LINKED.number)

    assert ran.outcome(STEP_NAME) == f"skipped, {LINKED_TO_GATE_ACCOUNT}"
    assert screen_blocks(ran.lines) == []
    assert deposits(http) == []
    assert ran.deposit_calls == 0
    assert ran.outside[-1].startswith(f"{EVERY_STEP_SKIPPED}transfers: ")
    assert ran.code == STOP_EXIT


def test_linked_account_number_reads_the_number_in_an_account_url() -> None:
    def bank(account: object) -> BankAccount:
        return build(BankAccount, link(account=account))

    assert linked_account_number(bank(f"{API}/accounts/{LINKED.number}/")) == LINKED.number
    assert linked_account_number(bank(f"{API}/accounts/{LINKED.number}")) == LINKED.number
    assert linked_account_number(bank(None)) is None
    assert linked_account_number(bank(f"{API}/accounts/")) is None
    assert linked_account_number(bank(f"{API}/accounts/{LINKED.number}/positions/")) is None
    assert linked_account_number(bank("http://[")) is None


def test_one_usable_link_among_unusable_ones_is_the_one_used(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unlinked = {**SECOND_LINK, "unlinked_at": "2026-01-02T03:04:05Z"}

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        bank_links=[unlinked, link(verified=False), FINAL_GATE_BANK_LINK],
    )

    assert ran.outcome(STEP_NAME) == ACCOUNT_MATCHES
    assert [form_of(request)["ach_relationship"] for request in deposits(http)] == [
        FINAL_GATE_BANK_LINK["url"]
    ]


def test_usable_link_needs_exactly_one_linked_verified_link_with_a_url() -> None:
    def bank(**changes: object) -> BankAccount:
        return build(BankAccount, link(**changes))

    good = bank()
    assert usable_link([good]) is good
    assert usable_link([]) is None
    assert usable_link([good, bank(id=SECOND_ID, url=SECOND_LINK["url"])]) is None
    assert usable_link([bank(verified=None)]) is None
    assert usable_link([bank(url=None)]) is None


def test_steps_hold_the_deposit_row_once_then_the_withdrawal_and_the_internal_transfer() -> None:
    names = [step.name for step in STEPS]

    assert names.count(STEP_NAME) == 1
    row = STEPS[names.index(STEP_NAME)]
    assert (row.section, row.session) == (Section.TRANSFERS, Session.NONE)
    assert names.index("$1 withdrawal") == names.index(STEP_NAME) + 1
    assert names.index("$1 internal transfer") == names.index(STEP_NAME) + 2
    assert names.index(XSP_NAME) == names.index(STEP_NAME) + 3


def test_the_deposit_line_follows_the_product_line_and_comes_before_the_xsp_buys(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sections = frozenset({GateSection.PRODUCTS, GateSection.TRANSFERS, GateSection.OPTION_ORDERS})
    ran = start(final_gate_setup, final_gate_scenario, monkeypatch, sections=sections)

    assert ran.index_of(PRODUCT_NAME) < ran.index_of(STEP_NAME) < ran.index_of(XSP_NAME)


def test_input_that_isnt_a_terminal_stops_before_the_deposits_screen(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, monkeypatch, terminal=False)

    assert ran.code == STOP_EXIT
    assert "stopped at confirmation: input is not a terminal" in ran.outside
    assert ran.outcome(STEP_NAME) is None
    assert screen_blocks(ran.lines) == []
    assert [call for call in http.calls if call.request.method != "GET"] == []
    assert ran.deposit_calls == 0


@pytest.mark.parametrize(
    "reply",
    [
        pytest.param(None, id="sent"),
        pytest.param(refusal(REFUSED_FIELD), id="refused"),
    ],
)
def test_no_planted_value_leaves_the_screen_or_the_reason_line(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    reply: object,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, monkeypatch, deposit_reply=reply)

    assert len(deposits(http)) == 1
    assert not any(GATE.number in line for line in ran.lines)
    deposit_plants = (
        FINAL_GATE_BANK_ID,
        str(FINAL_GATE_BANK_LINK["url"]),
        FINAL_GATE_TRANSFER_ID,
        FINAL_GATE_TRANSFER_STATE,
        FINAL_GATE_REASON,
    )
    assert set(deposit_plants) <= set(ran.scenario.planted) | {FINAL_GATE_REASON}
    for line in ran.outside:
        if line.startswith(REASON_PREFIX):
            continue
        for value in (*ran.scenario.planted, FINAL_GATE_REASON):
            assert value not in line, (value, line)


def test_a_deposit_that_never_connected_reads_not_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        deposit_reply=httpx2.ConnectError("planted"),
    )

    assert ran.outcome(STEP_NAME) == "skipped, not sent, ConnectionFailedError, no status"
    assert len(deposits(http)) == 1
    assert STEP_NAME in ran.not_run


def test_a_deposit_that_fails_before_its_approval_reads_not_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refused_before_any_request(*args: object, **kwargs: object) -> object:
        raise ValueError("planted")

    monkeypatch.setattr(Client, "deposit_funds_to_robinhood_account", refused_before_any_request)

    ran = start(final_gate_setup, final_gate_scenario, monkeypatch)

    assert ran.outcome(STEP_NAME) == "skipped, not sent, ValueError, no status"
    assert deposits(http) == []
