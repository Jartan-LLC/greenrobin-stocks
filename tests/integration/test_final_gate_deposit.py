"""The final-gate tool's $1 deposit step, driven offline on the harness client through the gate.

Every run takes ``final_gate_setup``'s collaborators and ``final_gate_scenario``'s answers with
every order step skipped for want of a quote. The gate account is the default unless a test names
another, so the deposit's approval screen is the run's first and only one; with another gate
account, the refusal check's screen comes first and the default-account deposit's after it. "No
deposit sent" means ``http.calls`` holds no POST to the transfers URL.
Each test asserts the deposit's own line, row, requests and screen, and its row's place
beside its neighbours only.
"""

import dataclasses
import functools
import io
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl

import httpx2
import pytest

from greenrobin_stocks import (
    Account,
    BankAccount,
    BankTransfer,
    Client,
    DefaultAccountError,
    FullLoginRequiredError,
    RequestRefusedError,
    UnreadableFieldError,
)
from greenrobin_stocks._accounts import default_entry
from greenrobin_stocks._models.base import build
from greenrobin_stocks._request import JSONValue
from tests.conftest import API, HttpMock
from tests.integration.final_gate import transfer_section
from tests.integration.final_gate.bank_link import (
    ACCOUNT_MATCHES,
    ACCOUNT_NOT_SHOWN,
    ANSWERED,
    LINKS_NOT_READ,
    NO_DEFAULT_NUMBER,
    NO_SINGLE_DEFAULT,
    NO_SINGLE_LINK,
    NOT_DEFAULT_ANSWERED,
    ROUTING_NOTE,
    BankDefault,
    TransferCall,
    TransferMethod,
    bank_default,
    default_account,
    usable_link,
)
from tests.integration.final_gate.confirmation import BANK_DEFAULT_PREFIX
from tests.integration.final_gate.deposit import (
    DEPOSIT_AMOUNT,
    DEPOSITED_ELSEWHERE,
)
from tests.integration.final_gate.gate import APPROVAL_WORD, Gate, Refused
from tests.integration.final_gate.output import (
    CANCEL_NOTE,
    NO_REQUEST_NOTE,
    RAISED_BEFORE_SENDING,
    REASON_PREFIX,
    SCREEN_OPEN,
    Ending,
    GateAccount,
    Outcome,
    Ran as Answered,
    Screen,
)
from tests.integration.final_gate.run import (
    EVERY_STEP_SKIPPED,
    FAILED_EXIT,
    RunArguments,
    run_ended,
)
from tests.integration.final_gate.safeguards import (
    Session,
)
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.step_end import StepEnd
from tests.integration.final_gate.steps import STEPS, GateSection
from tests.integration.final_gate.transfer_result import CHECK_HISTORY, TransferSkip
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FINAL_GATE_BANK_ID,
    FINAL_GATE_BANK_LINK,
    FINAL_GATE_ELSEWHERE_REFUSED,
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
    http_of,
    masked_reason,
    refusal,
    screen_blocks,
)
from tests.integration.live_login import SETUP_MESSAGE

pytestmark = pytest.mark.unit

REFUSED_FIELD = "detail"
"""The field a planted refusal's reason is under."""

OTHER = FINAL_GATE_ACCOUNTS[0]
"""A listed account other than the default, marked not the default."""
GATE = FINAL_GATE_ACCOUNTS[1]
"""The listing's default, the gate account unless a run names another."""
NAMED = FINAL_GATE_ACCOUNTS[2]
"""A listed account other than the default, with no default marker, for a run that names it."""
NOT_DEFAULT = [pytest.param(OTHER, id="unmarked"), pytest.param(NAMED, id="marker-null")]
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


Double = Callable[[Client], Callable[..., object]]
"""Build a stand-in for a client method from the run's client."""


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
    doubles: Mapping[str, Double] | None = None,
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
    for method, double in (doubles or {}).items():
        monkeypatch.setattr(setup.client, method, double(setup.client))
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
    """Record each call of the client's deposit method, which still runs as it is.

    The wrapper keeps the method's name, since the approval screen shows the name of the method
    it calls.
    """
    calls: list[None] = []
    original: Callable[..., BankTransfer | None] = client.deposit_funds_to_robinhood_account

    @functools.wraps(original)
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


MAY_HAVE_BEEN_MADE = "the transfer may have been made"
"""The library's clause, in a transfer error's message, that ends with the ref_id sent."""


def with_ref_id(outcome: str, posted: httpx2.Request) -> str:
    """``outcome`` with the ref_id ``posted`` sent, where the library's message names it."""
    head = outcome.removesuffix(f"; {CHECK_HISTORY}")
    assert MAY_HAVE_BEEN_MADE in head
    assert head != outcome
    ref_id = dict(parse_qsl(posted.content.decode()))["ref_id"]
    return f"{head}; its ref_id is {ref_id}; {CHECK_HISTORY}"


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


def test_armed_refuses_its_identical_resend_by_default() -> None:
    stdout = io.StringIO()
    gate = Gate(io.StringIO(f"{APPROVE}{APPROVE}"), stdout)

    with gate.armed(deposit_screen()):
        gate.check(deposit_post())
        with pytest.raises(Refused):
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


def test_an_approved_deposit_sends_one_post_to_the_gate_account_as_its_screen_shows(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    account = GATE
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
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
    assert ROUTING_NOTE in screen
    assert not any(line.startswith("most it can cost") for line in screen)
    assert CANCEL_NOTE not in screen
    assert ran.outcome(STEP_NAME) == ACCOUNT_MATCHES
    assert ran.deposit_calls == 1
    assert ran.code == 0


@pytest.mark.parametrize(
    ("reply", "outcome"),
    [
        pytest.param({}, ACCOUNT_MATCHES, id="matches"),
        pytest.param({"account_id": NAMED.number}, FINAL_GATE_ELSEWHERE_REFUSED, id="differs"),
        pytest.param({"account_id": None}, ACCOUNT_MATCHES, id="account-url-only"),
        pytest.param({"account_id": GATE.number.lower()}, ACCOUNT_MATCHES, id="lower-case-id"),
        pytest.param(
            {"account_id": None, "account": None},
            f"{ACCOUNT_NOT_SHOWN}; {CHECK_HISTORY}",
            id="null",
        ),
        # An empty reply raises: the deposit may have been made
        pytest.param(
            "",
            "unconfirmed, UnexpectedResponseError, status 201, the reply can't be read as a "
            "BankTransfer (it has no body); the transfer may have been made: read the bank "
            f"transfers before trying again; {CHECK_HISTORY}",
            id="empty-body",
        ),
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

    (sent,) = deposits(http)
    expected = with_ref_id(outcome, sent) if MAY_HAVE_BEEN_MADE in outcome else outcome
    assert ran.outcome(STEP_NAME) == expected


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
    # A refusal doesn't count as run: the run sheet's $1 deposit entry says why.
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

    assert ran.code == FAILED_EXIT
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
    assert ran.code == FAILED_EXIT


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
    assert (row.section, row.session) == (GateSection.TRANSFERS, Session.NONE)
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

    assert ran.code == FAILED_EXIT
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


# A gate account other than the default: the library's refusal is checked, nothing is sent

DEPOSIT_METHOD = "deposit_funds_to_robinhood_account"
WITHDRAWAL_METHOD = "withdraw_funds_to_bank_account"
CHECKED = [
    pytest.param(STEP_NAME, DEPOSIT_METHOD, APPROVE, id="deposit"),
    pytest.param(WITHDRAWAL_NAME, WITHDRAWAL_METHOD, f"no\n{APPROVE}", id="withdrawal"),
]
"""Each transfer step, its method, and the input that approves its refusal check's screen
alone: every other screen, the default account's transfers included, is declined, and a
declined refusal check offers no default-account row."""
DEFAULT_ROW = f"{STEP_NAME} (default account)"


def raising(exc: Exception) -> Double:
    def call(*_args: Any, **_kwargs: Any) -> BankTransfer | None:
        raise exc

    return lambda _client: call


def answering(_client: Client) -> Callable[..., object]:
    """Stand in for a library that answers a transfer it should have refused."""

    def answers(*_args: Any, **_kwargs: Any) -> BankTransfer | None:
        return build(BankTransfer, {"id": FINAL_GATE_TRANSFER_ID})

    return answers


def sending(client: Client) -> Callable[..., object]:
    """Stand in for a library that sends the transfer's POST instead of refusing it."""

    def sends(*_args: Any, **_kwargs: Any) -> BankTransfer | None:
        http_of(client).post(FINAL_GATE_TRANSFERS, data={"amount": "1"})
        return None

    return sends


def posts(http: HttpMock) -> list[httpx2.Request]:
    return [call.request for call in http.calls if call.request.method != "GET"]


def without_individuals(**changes: Any) -> tuple[Any, ...]:
    """The listing as ``start`` gives it, nothing individual, ``changes`` on each account."""
    return tuple(
        dataclasses.replace(account, withdrawable=None, brokerage_account_type="joint", **changes)
        for account in FINAL_GATE_ACCOUNTS
    )


@pytest.mark.parametrize(("name", "method", "typed"), CHECKED)
@pytest.mark.parametrize("account", NOT_DEFAULT)
def test_a_gate_account_other_than_the_default_shows_the_call_and_the_library_raises_before_sending(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    account: Any,
    name: str,
    method: str,
    typed: str,
) -> None:
    ran = start(
        final_gate_setup, final_gate_scenario, monkeypatch, typed, account_number=account.number
    )

    [screen] = [block for block in screen_blocks(ran.lines) if f"step: {name}" in block]
    assert screen[:4] == [
        f"step: {name}",
        f"account type: {account.type}",
        f"call: {method}({FINAL_GATE_BANK_LINK['url']}, 1, account_number={{id}})",
        NO_REQUEST_NOTE,
    ]
    assert ran.outcome(name) == RAISED_BEFORE_SENDING
    assert posts(http) == []
    # Nothing can move, so the withdrawal reads no cash: the gate account's own record is
    # never read.
    assert f"{API}/accounts/{account.number}/" not in [str(c.request.url) for c in http.calls]
    assert ran.code == 0


class Transfers:
    """Stands in for ``Client``'s bank transfer methods, recording which one is made."""

    def __init__(self) -> None:
        self.made: list[str] = []

    def deposit_funds_to_robinhood_account(
        self, ach_relationship: str, amount: Decimal | str | int, *, account_number: str | None
    ) -> BankTransfer | None:
        del ach_relationship, amount, account_number
        self.made.append("deposit_funds_to_robinhood_account")
        return None

    def withdraw_funds_to_bank_account(
        self, ach_relationship: str, amount: Decimal | str | int, *, account_number: str | None
    ) -> BankTransfer | None:
        del ach_relationship, amount, account_number
        self.made.append("withdraw_funds_to_bank_account")
        return None


def deposit_of(transfers: Transfers) -> TransferMethod:
    return transfers.deposit_funds_to_robinhood_account


def withdrawal_of(transfers: Transfers) -> TransferMethod:
    return transfers.withdraw_funds_to_bank_account


@pytest.mark.parametrize("method", [deposit_of, withdrawal_of], ids=["deposit", "withdrawal"])
def test_a_transfer_call_shows_the_method_it_makes(
    method: Callable[[Transfers], TransferMethod],
) -> None:
    transfers = Transfers()
    call = TransferCall(method(transfers), Decimal(1))

    call.make("link", "12345")

    [made] = transfers.made
    assert call.shown("link") == f"call: {made}(link, 1, account_number={{id}})"


@pytest.mark.parametrize("name", [STEP_NAME, WITHDRAWAL_NAME])
def test_a_declined_refusal_check_calls_nothing(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, monkeypatch, "", account_number=OTHER.number)

    assert ran.outcome(name) == "declined"
    assert posts(http) == []
    assert ran.deposit_calls == 0


REFUSED_500 = RequestRefusedError(
    method="POST",
    url=FINAL_GATE_TRANSFERS,
    status=500,
    body={"detail": "planted"},
    detail="planted",
)


@pytest.mark.parametrize(("name", "method", "typed"), CHECKED)
def test_another_error_in_a_refusal_check_stops_the_run_on_its_kind(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    method: str,
    typed: str,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        typed,
        account_number=OTHER.number,
        doubles={method: raising(REFUSED_500)},
    )

    assert ran.outcome(name) == "rejected, RequestRefusedError, status 500"
    assert ran.outside[-1] == f"stopped at {name}: RequestRefusedError, status 500"
    assert posts(http) == []
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize(("name", "method", "typed"), CHECKED)
def test_an_ira_gate_account_other_than_the_default_stops_on_the_librarys_ira_refusal(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    method: str,
    typed: str,
) -> None:
    accounts = without_individuals()
    accounts = (dataclasses.replace(accounts[0], brokerage_account_type="ira_roth"), *accounts[1:])

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        typed,
        account_number=OTHER.number,
        accounts=accounts,
    )

    assert ran.outcome(name) == "rejected, ValueError, no status"
    assert ran.outside[-1] == f"stopped at {name}: ValueError, no status"
    assert posts(http) == []
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize(("name", "method", "typed"), CHECKED)
def test_a_refusal_check_whose_call_answers_stops_the_run_as_a_library_finding(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    method: str,
    typed: str,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        typed,
        account_number=OTHER.number,
        doubles={method: answering},
    )

    assert ran.outside[-2:] == [f"{name}: {ANSWERED}", f"stopped at {name}: {NOT_DEFAULT_ANSWERED}"]
    assert posts(http) == []
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize(("name", "method", "typed"), CHECKED)
def test_a_refusal_check_whose_call_tries_to_send_is_refused_by_the_gate_and_stops_the_run(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    method: str,
    typed: str,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        typed,
        account_number=OTHER.number,
        doubles={method: sending},
    )

    assert ran.outside[-2:] == [
        f"{name}: rejected, Refused, no status",
        f"stopped at {name}: Refused, no status",
    ]
    assert posts(http) == []
    assert ran.code == FAILED_EXIT


# A gate account other than the default: the $1 deposit is also sent on the default account


def test_after_the_refusal_check_the_deposit_is_sent_once_on_the_default_account_as_its_screen_shows(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        f"{APPROVE}{APPROVE}",
        account_number=OTHER.number,
    )

    [sent] = deposits(http)
    assert form_of(sent)["account_id"] == GATE.number
    [screen] = [block for block in screen_blocks(ran.lines) if f"step: {DEFAULT_ROW}" in block]
    assert screen[:3] == [
        f"step: {DEFAULT_ROW}",
        f"account type: {GATE.type}",
        f"request: POST {FINAL_GATE_TRANSFERS}",
    ]
    assert screen[3].removeprefix("body: ").replace("{id}", GATE.number) == sent.content.decode()
    assert ROUTING_NOTE in screen
    assert ran.outcome(STEP_NAME) == RAISED_BEFORE_SENDING
    assert ran.outcome(DEFAULT_ROW) == ACCOUNT_MATCHES
    assert ran.index_of(STEP_NAME) < ran.index_of(DEFAULT_ROW) < ran.index_of(WITHDRAWAL_NAME)
    assert not any(n in line for line in ran.lines for n in (OTHER.number, GATE.number))
    assert ran.deposit_calls == 2
    assert ran.code == 0


def test_a_declined_default_account_deposit_sends_nothing(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        f"{APPROVE}no\n",
        account_number=OTHER.number,
    )

    assert ran.outcome(STEP_NAME) == RAISED_BEFORE_SENDING
    assert ran.outcome(DEFAULT_ROW) == "declined"
    assert deposits(http) == []
    assert ran.code == 0


def test_a_refused_default_account_deposit_is_rejected_with_its_reason(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        f"{APPROVE}{APPROVE}",
        account_number=OTHER.number,
        deposit_reply=refusal(REFUSED_FIELD),
    )

    assert ran.outcome(DEFAULT_ROW) == "rejected, RequestRefusedError, status 400"
    assert ran.outside[ran.index_of(DEFAULT_ROW) + 1] == masked_reason(REFUSED_FIELD)
    assert len(deposits(http)) == 1
    assert DEFAULT_ROW in ran.not_run
    assert ran.code == 0


def test_a_default_account_deposit_recorded_against_another_account_stops_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        f"{APPROVE}{APPROVE}",
        account_number=OTHER.number,
        deposit_reply={"account_id": OTHER.number},
    )

    assert ran.outside[-2:] == [
        f"{DEFAULT_ROW}: {with_ref_id(FINAL_GATE_ELSEWHERE_REFUSED, deposits(http)[-1])}",
        f"stopped at {DEFAULT_ROW}: {DEPOSITED_ELSEWHERE}",
    ]
    assert ran.outcome(WITHDRAWAL_NAME) is None
    assert ran.code == FAILED_EXIT


def test_a_default_account_deposit_the_library_refuses_reads_not_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a default account the library refuses before sending, an IRA
    accounts = without_individuals()
    accounts = (
        accounts[0],
        dataclasses.replace(accounts[1], brokerage_account_type="ira_roth"),
        accounts[2],
    )

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        f"{APPROVE}{APPROVE}",
        account_number=OTHER.number,
        accounts=accounts,
    )

    assert ran.outcome(STEP_NAME) == RAISED_BEFORE_SENDING
    assert ran.outcome(DEFAULT_ROW) == "skipped, not sent, ValueError, no status"
    assert not ran.screened(DEFAULT_ROW)
    assert DEFAULT_ROW in ran.not_run
    assert posts(http) == []
    assert ran.code == 0


def test_without_a_usable_link_the_default_account_deposit_is_not_tried(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        account_number=OTHER.number,
        bank_links=[],
    )

    assert ran.outcome(STEP_NAME) == f"skipped, {NO_SINGLE_LINK}"
    assert ran.outcome(DEFAULT_ROW) is None
    assert screen_blocks(ran.lines) == []
    assert ran.deposit_calls == 0


def test_without_a_single_default_the_check_is_skipped_and_no_default_account_deposit_is_tried(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        f"{APPROVE}{APPROVE}",
        account_number=OTHER.number,
        accounts=without_individuals(is_default=False),
    )

    assert (
        f"{BANK_DEFAULT_PREFIX}none ({NO_SINGLE_DEFAULT}); which account the money moves "
        "through isn't verified"
    ) in ran.confirmation
    assert ran.outcome(STEP_NAME) == f"skipped, {NO_SINGLE_DEFAULT}"
    assert ran.outcome(DEFAULT_ROW) is None
    assert posts(http) == []


def test_a_default_with_no_number_skips_the_default_account_deposit_after_the_check(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, default, last = FINAL_GATE_ACCOUNTS
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        f"{APPROVE}{APPROVE}",
        account_number=OTHER.number,
        accounts=(first, last, dataclasses.replace(default, number="")),
    )

    assert ran.outcome(STEP_NAME) == RAISED_BEFORE_SENDING
    assert ran.outcome(DEFAULT_ROW) == f"skipped, {NO_DEFAULT_NUMBER}"
    assert posts(http) == []


def test_an_unexpected_refusal_check_outcome_runs_no_default_account_transfer(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected(*_args: Any, **_kwargs: Any) -> StepEnd:
        return StepEnd(Outcome("planted", Answered.UNANSWERED))

    monkeypatch.setattr(transfer_section, "check_deposit", unexpected)

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        f"{APPROVE}{APPROVE}",
        account_number=OTHER.number,
    )

    assert ran.outcome(STEP_NAME) == "planted"
    assert ran.outcome(DEFAULT_ROW) is None
    assert deposits(http) == []


def test_a_declined_refusal_check_offers_no_default_account_transfer(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        f"no\n{APPROVE}",
        account_number=OTHER.number,
    )

    assert ran.outcome(STEP_NAME) == "declined"
    assert ran.outcome(DEFAULT_ROW) is None
    assert not ran.screened(DEFAULT_ROW)
    assert deposits(http) == []


def test_a_default_gate_accounts_deposit_recorded_against_another_account_stops_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        deposit_reply={"account_id": OTHER.number},
    )

    assert ran.outside[-2:] == [
        f"{STEP_NAME}: {with_ref_id(FINAL_GATE_ELSEWHERE_REFUSED, deposits(http)[-1])}",
        f"stopped at {STEP_NAME}: {DEPOSITED_ELSEWHERE}",
    ]
    assert ran.outcome(WITHDRAWAL_NAME) is None
    assert len(deposits(http)) == 1
    assert ran.code == FAILED_EXIT


def test_a_deposit_whose_account_url_names_another_account_stops_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a record whose account_id is the gate account's and whose account URL names another
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        monkeypatch,
        deposit_reply={"account": f"{API}/accounts/{OTHER.number}/"},
    )

    assert ran.outside[-2:] == [
        f"{STEP_NAME}: {with_ref_id(FINAL_GATE_ELSEWHERE_REFUSED, deposits(http)[-1])}",
        f"stopped at {STEP_NAME}: {DEPOSITED_ELSEWHERE}",
    ]
    assert ran.outcome(WITHDRAWAL_NAME) is None
    assert len(deposits(http)) == 1
    assert ran.code == FAILED_EXIT


# The gate's default rule against the library's


def listing_entry(number: str | None, marker: JSONValue) -> dict[str, JSONValue]:
    return {"account_number": number, "is_default": marker, "type": "margin"}


@pytest.mark.parametrize(
    "markers",
    [
        pytest.param((False,), id="one-unmarked"),
        pytest.param((None,), id="one-null"),
        pytest.param((False, True, None), id="one-marked"),
        pytest.param((False, False, None), id="none-marked"),
        pytest.param((True, True, False), id="two-marked"),
        pytest.param(("", True, ""), id="empty-markers-and-one-marked"),
        pytest.param(("", "", None), id="empty-markers-only"),
    ],
)
def test_the_gate_picks_the_default_the_library_picks(markers: tuple[JSONValue, ...]) -> None:
    entries: list[JSONValue] = [
        listing_entry(f"5QR0000{i}", marker) for i, marker in enumerate(markers)
    ]
    accounts = [build(Account, entry) for entry in entries]

    try:
        picked = default_entry(entries)
    except DefaultAccountError:
        expected = None
    else:
        assert isinstance(picked, dict)
        expected = picked["account_number"]

    found = default_account(accounts)
    assert (None if found is None else found.account_number) == expected


def test_an_unreadable_marker_stops_the_library_rule_and_the_gates_account_build() -> None:
    entries: list[JSONValue] = [listing_entry("5QR00001", True), listing_entry("5QR00002", "yes")]

    with pytest.raises(UnreadableFieldError):
        default_entry(entries)
    # The gate builds the listing's accounts first, so the marker stops it before its rule runs.
    with pytest.raises(UnreadableFieldError):
        build(Account, entries[1])


def test_bank_default_names_the_default_or_why_there_is_none() -> None:
    gate = build(Account, listing_entry("5QR00001", False))
    marked = build(Account, listing_entry("5QR00002", True))
    unnumbered = build(Account, listing_entry(None, True))
    other = build(Account, listing_entry("5QR00003", False))

    assert bank_default([gate, marked, other], "5QR00001") == BankDefault(
        GateAccount("5QR00002", "margin", {"5QR00001": "A0", "5QR00003": "A2"}), "A1"
    )
    assert bank_default([gate, marked], "5QR00002") is None
    assert bank_default([gate, unnumbered], "5QR00001") == TransferSkip(NO_DEFAULT_NUMBER)
    assert bank_default([gate, other], "5QR00001") == TransferSkip(NO_SINGLE_DEFAULT)
