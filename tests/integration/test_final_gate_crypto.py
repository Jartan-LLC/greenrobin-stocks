"""The final-gate tool's crypto section, its crypto-only mode and the full runs, driven offline.

Every run takes ``final_gate_setup``'s collaborators, whose client sends each request through
the gate to the suite mock, and ``final_gate_scenario``'s answers, each value planted. The
crypto runs go through the account reads and the crypto section only, so "nothing sent" means
``http.calls`` holds no non-GET request at all. The full runs go through the whole step table,
with no product step and the $1 deposit approved on one usable bank link.
"""

import dataclasses
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import Client, CryptoOrder, RequestRefusedError
from greenrobin_stocks._banking._internal_transfers.routine import CREATE_URL, PRE_CREATE_URL
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.integration.final_gate.confirmation import CONFIRMATION_DECLINED, PLANNED_PREFIX
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.output import (
    APPROVAL_PROMPT,
    CANCEL_NOTE,
    CANCEL_REPLY_PREFIX,
    NO_REQUEST_NOTE,
    REASON_PREFIX,
)
from tests.integration.final_gate.picks import DEFAULT_CRYPTO_PAIR, PAIR_WHY
from tests.integration.final_gate.run import (
    EVERY_STEP_SKIPPED,
    FAILED_EXIT,
    RunArguments,
    run,
    run_ended,
)
from tests.integration.final_gate.safeguards import (
    Session,
)
from tests.integration.final_gate.selection import EVERY_SECTION, selecting
from tests.integration.final_gate.steps import (
    INTERNAL_TRANSFER,
    OPTION_READ_STEPS,
    STEPS,
    GateSection,
)
from tests.integration.final_gate.transfer_section import DEFAULT_ROW
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FINAL_GATE_BANK_LINK,
    FINAL_GATE_CRYPTO_KEYS,
    FINAL_GATE_CRYPTO_ORDERS,
    FINAL_GATE_CRYPTO_PAIR,
    FINAL_GATE_CRYPTO_QUOTE,
    FINAL_GATE_CRYPTO_SMALLEST,
    FINAL_GATE_GATE_NUMBER,
    FINAL_GATE_READ_OUTCOMES,
    FINAL_GATE_REASON,
    FINAL_GATE_RESTING_KEYS,
    FINAL_GATE_SPREAD_KEYS,
    FINAL_GATE_TRANSFERS,
    FINAL_GATE_TRIP_KEYS,
    FINAL_GATE_XSP_KEYS,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenario,
    FinalGateScenarioFactory,
    cancelled_ids,
    final_gate_order_key,
    http_of,
    masked_reason,
    non_gets,
    placed,
    refusal,
    with_gate,
    with_transfer_gate,
)

pytestmark = pytest.mark.unit

REFUSED_FIELD = "account_id"
"""The field a planted refusal's reason is under."""

CRYPTO_ONLY = selecting({GateSection.CRYPTO}, "--only")
"""The selection ``--only crypto`` gives."""

API = "https://api.robinhood.com"
NUMMUS = "https://nummus.robinhood.com"
ORDERS_URL = f"{API}/orders/"
OPTION_ORDERS_URL = f"{API}/options/orders/"
CRYPTO_ACCOUNTS_URL = f"{NUMMUS}/accounts/"
GATE = FINAL_GATE_ACCOUNTS[1]
APPROVE = f"{APPROVAL_WORD}\n"
NO_ACCOUNT_CHECK = "no crypto account check"
LIMIT = "crypto limit buy"
TRIP = "crypto round trip"
XSP = "XSP buy limit"
XSP_ORDERS = (
    "XSP buy limit",
    "XSP buy limit by contract",
    "XSP buy limit with quantity 1.0",
    "XSP stop-limit buy",
)
DEPOSIT = "$1 deposit"
WITHDRAWAL = "$1 withdrawal"
CRYPTO_ROWS = (NO_ACCOUNT_CHECK, LIMIT, TRIP)
RESTED = "rested, cancel confirmed"
PARKED = "parked"
FAR_PRICE = "0.040867"
"""Half the planted bid, 0.081734, on the pair's 0.000001 price increment."""
CHECK_MOST = "0.50961149"
"""The far price times the pair's smallest order, 12.47."""
TRIP_MOST = "1.00083196"
"""$1 and one 0.01 quantity step at the planted ask, 0.083196."""
CRYPTO_FILLED = "12.02"
"""The crypto round trip's filled quantity, as the scenario's re-read reports it."""


@dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run: its collaborators and exit code, and the scenario it ran."""

    scenario: FinalGateScenario

    def screen_of(self, name: str) -> list[str]:
        (found,) = [block for block in self.screens if f"step: {name}" in block]
        return found


def start(
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    typed: str = APPROVE * 3,
    *,
    terminal: bool = True,
    crypto_only: bool = True,
    **overrides: Any,
) -> Ran:
    """Run a scenario, by default for the crypto section alone, the pair priced."""
    overrides.setdefault("crypto_quote", FINAL_GATE_CRYPTO_QUOTE)
    scenario = scenario_factory(**overrides)
    setup = setup_factory(typed, terminal=terminal, confirm=APPROVAL_WORD)
    selection = CRYPTO_ONLY if crypto_only else scenario.arguments.selection
    arguments = dataclasses.replace(scenario.arguments, selection=selection)
    code = run(
        arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
        product_steps=(),
    )
    return Ran(setup, code, scenario)


def urls(http: HttpMock) -> list[str]:
    return [str(call.request.url).split("?", 1)[0] for call in http.calls]


def crypto_orders(http: HttpMock) -> list[Mapping[str, Any]]:
    return [
        json.loads(request.content)
        for request in non_gets(http)
        if str(request.url) == FINAL_GATE_CRYPTO_ORDERS
    ]


def test_the_crypto_rows_follow_the_stock_round_trips_and_come_before_the_official_api_rows() -> (
    None
):
    names = [step.name for step in STEPS]
    first = names.index(NO_ACCOUNT_CHECK)

    assert names[first - 1 : first + 4] == [
        "fractional round trip",
        NO_ACCOUNT_CHECK,
        LIMIT,
        TRIP,
        "crypto API limit buy",
    ]
    rows = STEPS[first : first + 3]
    assert all(step.section is GateSection.CRYPTO for step in rows)
    assert all(step.session is Session.NONE for step in rows)
    assert [step.name for step in STEPS if step.section is GateSection.CRYPTO] == list(CRYPTO_ROWS)


# #90's check: no crypto account.


def test_an_approved_90_check_raises_before_sending_and_parks_the_crypto_orders(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, APPROVE)

    assert ran.screen_of(NO_ACCOUNT_CHECK) == [
        f"step: {NO_ACCOUNT_CHECK}",
        f"account type: {GATE.type}",
        f"call: order_buy_crypto_limit({FINAL_GATE_CRYPTO_PAIR}, quantity "
        f"{FINAL_GATE_CRYPTO_SMALLEST}, limit price {FAR_PRICE})",
        NO_REQUEST_NOTE,
        f"most it can cost: {CHECK_MOST}",
        APPROVAL_PROMPT,
    ]
    assert ran.outcome(NO_ACCOUNT_CHECK) == "raised before sending"
    assert ran.outcome(LIMIT) == PARKED
    assert ran.outcome(TRIP) == PARKED
    assert non_gets(http) == []
    # The library made the call: its own crypto account read, after the run's.
    assert urls(http).count(CRYPTO_ACCOUNTS_URL) == 2
    assert urls(http)[-1] == CRYPTO_ACCOUNTS_URL
    assert ran.setup.stdin.read() == ""
    assert ran.code == 0


@pytest.mark.parametrize("typed", ["no\n", "", "\n"], ids=["refused", "end-of-input", "empty"])
def test_a_declined_90_check_sends_nothing_and_parks_the_crypto_orders(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    typed: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, typed)

    assert ran.outcome(NO_ACCOUNT_CHECK) == "declined"
    assert ran.outcome(LIMIT) == PARKED
    assert ran.outcome(TRIP) == PARKED
    assert non_gets(http) == []
    # The order method was never called: the run's crypto account read is the only one.
    assert urls(http).count(CRYPTO_ACCOUNTS_URL) == 1
    assert ran.code == 0


def unfixed_library(client: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand in for a library without #90's fix: its crypto limit buy sends the POST."""

    def sends(*_args: Any, **_kwargs: Any) -> CryptoOrder | None:
        http_of(client).post(FINAL_GATE_CRYPTO_ORDERS, json={"account_id": None})
        return None

    monkeypatch.setattr(client, "order_buy_crypto_limit", sends)


def raising(exc: Exception) -> Any:
    def call(*_args: Any, **_kwargs: Any) -> CryptoOrder | None:
        raise exc

    return call


def answering(*_args: Any, **_kwargs: Any) -> CryptoOrder | None:
    return None


@pytest.mark.parametrize(
    ("double", "step_line", "stop_line"),
    [
        pytest.param(
            None,
            "no crypto account check: rejected, Refused, no status",
            "stopped at no crypto account check: Refused, no status",
            id="sends-its-post",
        ),
        pytest.param(
            raising(ValueError("planted")),
            "no crypto account check: rejected, ValueError, no status",
            "stopped at no crypto account check: ValueError, no status",
            id="other-exception",
        ),
        pytest.param(
            answering,
            None,
            "stopped at no crypto account check: order answer without a crypto account",
            id="returns",
        ),
    ],
)
def test_a_90_check_that_sends_or_raises_anything_else_stops_with_nothing_sent(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    double: Any,
    step_line: str | None,
    stop_line: str,
) -> None:
    scenario = final_gate_scenario(crypto_quote=FINAL_GATE_CRYPTO_QUOTE)
    setup = final_gate_setup(APPROVE * 20)
    if double is None:
        unfixed_library(setup.client, monkeypatch)
    else:
        monkeypatch.setattr(setup.client, "order_buy_crypto_limit", double)

    # WHEN the full run reaches #90's check
    code = run(
        scenario.arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
        product_steps=(),
    )

    ran = Ran(setup, code, scenario)
    assert ran.code == FAILED_EXIT
    if step_line is not None:
        assert step_line in ran.outside
        assert ran.outside[ran.outside.index(step_line) + 1] == stop_line
    assert stop_line in ran.outside
    assert not any(line.startswith(REASON_PREFIX) for line in ran.outside)
    # Nothing after the stop: no crypto order, no deposit, no XSP order.
    assert ran.outside[-1] == stop_line
    for name in (LIMIT, TRIP, DEPOSIT, XSP):
        assert ran.outcome(name) is None
    assert crypto_orders(http) == []
    assert placed(http, XSP) == []


def test_a_90_check_robinhood_refuses_stops_with_its_reason_line(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = final_gate_scenario(crypto_quote=FINAL_GATE_CRYPTO_QUOTE)
    setup = final_gate_setup(APPROVE, confirm=APPROVAL_WORD)
    body = {"account_id": [f"{FINAL_GATE_REASON} for {GATE.number}"]}
    error = RequestRefusedError(method="POST", url=FINAL_GATE_CRYPTO_ORDERS, status=400, body=body)
    monkeypatch.setattr(setup.client, "order_buy_crypto_limit", raising(error))

    code = run(
        dataclasses.replace(scenario.arguments, selection=CRYPTO_ONLY),
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
    )

    ran = Ran(setup, code, scenario)
    line = "no crypto account check: rejected, RequestRefusedError, status 400"
    at = ran.outside.index(line)
    assert ran.outside[at + 1 : at + 3] == [
        masked_reason(REFUSED_FIELD),
        "stopped at no crypto account check: RequestRefusedError, status 400",
    ]
    assert GATE.number not in ran.setup.stdout.getvalue()
    assert ran.outcome(LIMIT) is None
    assert non_gets(http) == []
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        pytest.param(
            {"crypto_quote": ("0.000001", "0.000002")}, "too near the market", id="too-near"
        ),
        pytest.param(
            {"accounts": with_gate(cash="0.50", unsettled_funds="0.00")},
            "settled cash short",
            id="cash-short",
        ),
        pytest.param(
            {"accounts": with_gate(cash="0.60", unsettled_funds="0.10")},
            "settled cash short",
            id="cash-short-unsettled",
        ),
        pytest.param({"crypto_quote": (None, None)}, "no quote", id="no-quote"),
        pytest.param({"crypto_quote": (None, "0.083196")}, "no quote", id="no-bid"),
        pytest.param(
            {"crypto_quote": FinalGateRefusal(500, "planted")},
            "crypto quote not read, RequestRefusedError, status 500",
            id="quote-read-fails",
        ),
        pytest.param({"crypto_pair": {"min_order_size": None}}, "no quote", id="no-smallest-order"),
        pytest.param(
            {"crypto_pair": {"min_order_price_increment": "0"}}, "no quote", id="no-increment"
        ),
    ],
)
def test_a_90_check_refused_by_a_safeguard_is_skipped_unscreened_and_parks_the_orders(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    overrides: dict[str, Any],
    reason: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, APPROVE, **overrides)

    assert ran.outcome(NO_ACCOUNT_CHECK) == f"skipped, {reason}"
    assert ran.outcome(LIMIT) == PARKED
    assert ran.outcome(TRIP) == PARKED
    assert ran.screens == []
    assert ran.setup.stdin.read() == APPROVE
    assert non_gets(http) == []
    assert ran.outside[-1].startswith(f"{EVERY_STEP_SKIPPED}crypto: ")
    assert ran.code == FAILED_EXIT


def test_a_failed_crypto_account_read_skips_every_crypto_row_with_its_error_kind(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        APPROVE,
        crypto_account=FinalGateRefusal(400, "planted"),
    )

    # Not parked, which says there is no crypto account: the failed read showed neither.
    unread = "skipped, crypto account not read, RequestRefusedError, status 400"
    assert [ran.outcome(row) for row in CRYPTO_ROWS] == [unread] * len(CRYPTO_ROWS)
    assert ran.screens == []
    assert ran.setup.stdin.read() == APPROVE
    assert non_gets(http) == []
    assert ran.outside[-1].startswith(f"{EVERY_STEP_SKIPPED}crypto: ")
    assert ran.code == FAILED_EXIT


def test_settled_cash_exactly_covering_90s_buy_lets_it_through(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    accounts = with_gate(cash=CHECK_MOST, unsettled_funds="0.00")

    ran = start(final_gate_setup, final_gate_scenario, APPROVE, accounts=accounts)

    assert ran.outcome(NO_ACCOUNT_CHECK) == "raised before sending"


def test_input_that_isnt_a_terminal_stops_before_90s_screen(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, APPROVE, terminal=False)

    assert ran.outside[-1] == "stopped at confirmation: input is not a terminal"
    assert ran.screens == []
    assert urls(http).count(CRYPTO_ACCOUNTS_URL) == 0
    assert non_gets(http) == []
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize("crypto_account", [True, False], ids=["account", "no-account"])
def test_the_crypto_steps_the_account_doesnt_take_leave_a_pass_free_to_move_the_tag(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    crypto_account: bool,
) -> None:
    scenario = final_gate_scenario(
        crypto_account=crypto_account, crypto_quote=FINAL_GATE_CRYPTO_QUOTE
    )
    setup = final_gate_setup(APPROVE * 3, confirm=APPROVAL_WORD)

    ended = run_ended(
        dataclasses.replace(scenario.arguments, selection=CRYPTO_ONLY),
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
    )

    assert ended.code == 0
    assert ended.not_run == ()


def test_with_a_crypto_account_the_crypto_orders_rest_and_round_trip(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, crypto_account=True)

    assert ran.outcome(NO_ACCOUNT_CHECK) == "not applicable, crypto account exists"
    assert ran.outcome(LIMIT) == RESTED
    assert ran.outcome(TRIP) == "filled"
    # The limit buy: far below the bid, the smallest order, cancelled once, at once
    (limit,) = placed(http, LIMIT)
    assert (limit["type"], limit["side"]) == ("limit", "buy")
    assert Decimal(limit["price"]) == Decimal(FAR_PRICE)
    assert Decimal(limit["quantity"]) == Decimal(FINAL_GATE_CRYPTO_SMALLEST)
    limit_id = ran.scenario.order_ids[LIMIT]
    assert cancelled_ids(http) == [limit_id]
    screen = ran.screen_of(LIMIT)
    assert screen[2] == f"request: POST {FINAL_GATE_CRYPTO_ORDERS}"
    assert f"most it can cost: {CHECK_MOST}" in screen
    assert CANCEL_NOTE in screen
    # The round trip: $1 bought at market, then exactly its filled quantity sold
    (buy,) = placed(http, "crypto round trip buy")
    (sell,) = placed(http, "crypto round trip sell")
    assert (buy["type"], buy["side"], sell["side"]) == ("market", "buy", "sell")
    assert Decimal(sell["quantity"]) == Decimal(CRYPTO_FILLED)
    trip_screens = [block for block in ran.screens if f"step: {TRIP}" in block]
    assert len(trip_screens) == 2
    assert f"most it can cost: {TRIP_MOST}" in trip_screens[0]
    assert CANCEL_NOTE not in trip_screens[0]
    assert len(crypto_orders(http)) == 3
    assert ran.setup.stdin.read() == ""
    assert ran.code == 0


def test_a_rejected_crypto_limit_buy_stops_with_its_reason_line(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        crypto_account=True,
        answers={LIMIT: refusal(REFUSED_FIELD)},
    )

    line = f"{LIMIT}: rejected, RequestRefusedError, status 400"
    at = ran.outside.index(line)
    assert ran.outside[at + 1] == masked_reason(REFUSED_FIELD)
    assert ran.outside[at + 2] == f"stopped at {LIMIT}: RequestRefusedError, status 400"
    assert len(placed(http, LIMIT)) == 1
    assert ran.outcome(TRIP) is None
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize("status", [502, 504])
@pytest.mark.parametrize("key", FINAL_GATE_CRYPTO_KEYS)
def test_a_gateway_error_on_a_crypto_order_stops_with_the_order_listed_still_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    key: str,
    status: int,
) -> None:
    # GIVEN a 5xx answer to one crypto order's POST, which may come after Robinhood took it
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        crypto_account=True,
        answers={key: refusal(REFUSED_FIELD, status)},
    )

    # THEN the run stops there with the step still open
    step = LIMIT if key == LIMIT else TRIP
    kind = f"RequestRefusedError, status {status}"
    at = ran.outside.index(f"{step}: rejected, {kind}")
    assert ran.outside[at + 1 : at + 4] == [
        masked_reason(REFUSED_FIELD),
        f"stopped at {step}: {kind}",
        f"still open: {step}",
    ]
    assert len(placed(http, key)) == 1
    assert str(non_gets(http)[-1].url) == FINAL_GATE_CRYPTO_ORDERS
    assert ran.code == FAILED_EXIT


def answering_without_an_id(*_args: Any, **_kwargs: Any) -> CryptoOrder | None:
    return build(CryptoOrder, {"state": "unconfirmed"})


@pytest.mark.parametrize(
    ("answer", "cause"),
    [
        pytest.param(answering, "order answer without a body", id="no-body"),
        pytest.param(answering_without_an_id, "order answer without an id", id="no-id"),
    ],
)
def test_a_crypto_order_answer_without_a_body_or_an_id_stops_with_the_order_listed_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    monkeypatch: pytest.MonkeyPatch,
    answer: Callable[..., CryptoOrder | None],
    cause: str,
) -> None:
    # An order with no id can't be read back or cancelled, so the run stops with it listed
    scenario = final_gate_scenario(crypto_account=True, crypto_quote=FINAL_GATE_CRYPTO_QUOTE)
    setup = final_gate_setup(APPROVE)
    monkeypatch.setattr(setup.client, "order_buy_crypto_limit", answer)

    try:
        code = run(
            dataclasses.replace(scenario.arguments, selection=CRYPTO_ONLY),
            client=setup.client,
            gate=setup.gate,
            clock=setup.clock,
        )
    except RuntimeError as error:
        pytest.fail(f"the run crashed on the answer instead of stopping on it: {error}")

    ran = Ran(setup, code, scenario)
    assert ran.outside[-2:] == [
        f"stopped at {LIMIT}: {cause}",
        f"still open: {LIMIT}",
    ]
    assert code == FAILED_EXIT


def test_a_crypto_limit_buy_that_fills_stops_and_lists_it(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        crypto_account=True,
        answers={LIMIT: {"state": "filled", "cumulative_quantity": FINAL_GATE_CRYPTO_SMALLEST}},
    )

    assert ran.outside[-2:] == [f"stopped at {LIMIT}: filled", f"round trip unfinished: {LIMIT}"]
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize("has_account", [False, True], ids=["no-crypto-account", "crypto-account"])
def test_only_crypto_runs_the_reads_and_the_crypto_section_and_needs_no_instrument(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    has_account: bool,
) -> None:
    # GIVEN only the pair named, and a usable bank link the deposit would take
    scenario = final_gate_scenario(
        crypto_account=has_account,
        crypto_quote=FINAL_GATE_CRYPTO_QUOTE,
        bank_links=[FINAL_GATE_BANK_LINK],
    )
    setup = final_gate_setup(APPROVE * 3, confirm=APPROVAL_WORD)
    arguments = RunArguments(crypto_pair=FINAL_GATE_CRYPTO_PAIR, selection=CRYPTO_ONLY)

    code = run(
        arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
    )

    # THEN the lines are the account reads', the read-only checks' and the crypto rows' only
    ran = Ran(setup, code, scenario)
    reads = [step.name for step in STEPS if step in OPTION_READ_STEPS]
    names = [line.split(": ", 1)[0] for line in ran.outside]
    rows: list[str] = list(CRYPTO_ROWS)
    if has_account:
        rows.insert(rows.index(LIMIT), f"{CANCEL_REPLY_PREFIX}{LIMIT}")
    assert names == ["account reads", *reads, *rows]
    assert code == 0
    # AND no stock, equity option or bank read went out, and no order outside the crypto ones
    sent = urls(http)
    for part in ("/orders/", "/instruments/", "/quotes/", "/ach/"):
        assert not any(url.startswith(f"{API}{part}") for url in sent), part
    assert all(str(request.url).startswith(NUMMUS) for request in non_gets(http))
    if not has_account:
        assert non_gets(http) == []


@pytest.mark.parametrize("crypto_only", [True, False], ids=["crypto-only", "full-run"])
def test_an_unnamed_crypto_pair_is_btc_shown_on_the_confirmation_screen(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    crypto_only: bool,
) -> None:
    scenario = final_gate_scenario()
    setup = final_gate_setup(APPROVE, confirm="no")
    selection = CRYPTO_ONLY if crypto_only else EVERY_SECTION
    arguments = dataclasses.replace(scenario.arguments, crypto_pair=None, selection=selection)

    code = run(
        arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
    )

    ran = Ran(setup, code, scenario)
    assert f"crypto pair: {DEFAULT_CRYPTO_PAIR} ({PAIR_WHY})" in ran.confirmation
    assert ran.outside[-1] == f"stopped at confirmation: {CONFIRMATION_DECLINED}"
    assert non_gets(http) == []
    assert code == FAILED_EXIT


FULL_RUN_APPROVALS = 9 + 4 + 1 + 2 + 2 + 2 + 1 + 3
"""The full run's screens: the resting orders, the round trips' buys and sells, the no crypto
account check, the deposit's and the withdrawal's refusal checks and their default-account rows,
the internal transfer's two and the single-leg XSP orders; the spreads skip on the cash
account."""
NOT_LEVEL_3 = "skipped, gate account not margin at option_level_3 (cash, option_level_2)"
XSP_RESTED = "rested (state confirmed), cancel confirmed"
_FILLED_BY_TRIP = {"penny round trip": "1.00000000", "fractional round trip": "0.004709"}


def full_run(
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    **overrides: Any,
) -> Ran:
    """A cash account, no crypto account, every order accepted, the deposit's link usable."""
    return start(
        setup_factory,
        scenario_factory,
        APPROVE * FULL_RUN_APPROVALS,
        crypto_only=False,
        accounts=with_transfer_gate(type="cash", effective_option_level="option_level_2"),
        named_account=FINAL_GATE_GATE_NUMBER,
        bank_links=[FINAL_GATE_BANK_LINK],
        **overrides,
    )


def expected_full_run() -> list[str]:
    outcomes = {
        "account reads": f"cash, option_level_2, {sum(GATE.day_trades or ())} day trades",
        "penny round trip": "filled",
        "fractional round trip": "filled",
        NO_ACCOUNT_CHECK: "raised before sending",
        LIMIT: PARKED,
        TRIP: PARKED,
        "product order": "skipped, no product step",
        DEPOSIT: "raised before sending",
        WITHDRAWAL: "raised before sending",
        INTERNAL_TRANSFER.name: "sent, read back, state completed",
        **dict.fromkeys(XSP_ORDERS, XSP_RESTED),
        **dict.fromkeys(FINAL_GATE_SPREAD_KEYS, NOT_LEVEL_3),
        **FINAL_GATE_READ_OUTCOMES,
    }
    lines: list[str] = []
    for step in STEPS:
        # The scenario chooses none of these sections; their own tests run them.
        if step.section in {
            GateSection.SESSION,
            GateSection.CRYPTO_TRADING_API,
            GateSection.WATCHLISTS,
        }:
            continue
        outcome = outcomes.get(step.name, RESTED)
        if "cancel confirmed" in outcome:
            lines.append(f"{CANCEL_REPLY_PREFIX}{step.name}: none")
        lines.append(f"{step.name}: {outcome}")
        # The gate account isn't the default: each bank transfer moves its $1 on the default
        if step.name in {DEPOSIT, WITHDRAWAL}:
            lines.append(f"{step.name} ({DEFAULT_ROW}): sent, account matches")
    return lines


def test_the_full_run_gives_the_tables_step_lines_in_order_one_request_per_step(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = full_run(final_gate_setup, final_gate_scenario)

    assert ran.outside == expected_full_run()
    assert ran.code == 0
    assert ran.setup.stdin.read() == ""
    # One order request per order, one cancel per resting order, one deposit, one withdrawal
    # and the internal transfer's two POSTs, nothing else
    later_xsp = [key for key in FINAL_GATE_XSP_KEYS if key not in FINAL_GATE_SPREAD_KEYS]
    resting = (*FINAL_GATE_RESTING_KEYS, *later_xsp)
    for key in (*resting, *FINAL_GATE_TRIP_KEYS):
        assert len(placed(http, key)) == 1, key
    resting_ids = [ran.scenario.order_ids[key] for key in resting]
    assert sorted(cancelled_ids(http)) == sorted(resting_ids)
    transfers = [r for r in non_gets(http) if str(r.url) == FINAL_GATE_TRANSFERS]
    assert len(transfers) == 2
    internal = [r for r in non_gets(http) if str(r.url) in (PRE_CREATE_URL, CREATE_URL)]
    assert len(internal) == 2
    orders = len(resting) + len(FINAL_GATE_TRIP_KEYS)
    assert len(non_gets(http)) == orders + len(resting) + len(transfers) + len(internal)
    assert crypto_orders(http) == []
    # Each round trip's sell is exactly its buy's filled quantity
    for trip, filled in _FILLED_BY_TRIP.items():
        (sell,) = placed(http, f"{trip} sell")
        assert Decimal(sell["quantity"]) == Decimal(filled), trip


def test_the_full_run_with_the_xsp_buy_rejected_ends_on_its_result_and_reason_line(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = full_run(final_gate_setup, final_gate_scenario, answers={XSP: refusal(REFUSED_FIELD)})

    assert ran.outside[-2:] == [
        f"{XSP}: rejected, RequestRefusedError, status 400",
        masked_reason(REFUSED_FIELD),
    ]
    expected = expected_full_run()
    assert ran.outside[:-2] == expected[: expected.index(f"{CANCEL_REPLY_PREFIX}{XSP}: none")]
    assert ran.outcome(f"{DEPOSIT} ({DEFAULT_ROW})") == "sent, account matches"
    assert ran.code == 0
    # The XSP buy limit's one request is the last request of the run: no later XSP order
    assert len(placed(http, XSP)) == 1
    for key in FINAL_GATE_XSP_KEYS:
        assert placed(http, key) == [], key
    last = http.calls[-1].request
    assert str(last.url).split("?", 1)[0] == OPTION_ORDERS_URL
    assert final_gate_order_key(str(last.url), json.loads(last.content)) == XSP


PLANTED_RUNS = [
    pytest.param({}, id="90-raised"),
    pytest.param({"crypto_account": True}, id="crypto-account"),
    pytest.param(
        {"crypto_account": True, "answers": {LIMIT: refusal(REFUSED_FIELD)}}, id="crypto-rejection"
    ),
    pytest.param({"crypto_only": False, "typed": APPROVE * FULL_RUN_APPROVALS}, id="full-run"),
    pytest.param(
        {
            "crypto_only": False,
            "typed": APPROVE * FULL_RUN_APPROVALS,
            "answers": {XSP: refusal(REFUSED_FIELD)},
        },
        id="full-run-xsp-rejected",
    ),
]


@pytest.mark.parametrize("overrides", PLANTED_RUNS)
def test_no_planted_value_appears_outside_the_screens_and_the_reason_line(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    overrides: dict[str, Any],
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        accounts=with_transfer_gate(type="cash", effective_option_level="option_level_2"),
        named_account=FINAL_GATE_GATE_NUMBER,
        bank_links=[FINAL_GATE_BANK_LINK],
        **overrides,
    )

    reasons = [line for line in ran.outside if line.startswith(REASON_PREFIX)]
    plain = [line for line in ran.outside if not line.startswith(REASON_PREFIX)]
    planted: Sequence[str] = ran.scenario.planted
    for value in planted:
        assert not any(value in line for line in plain), value
    for value in (*FINAL_GATE_CRYPTO_QUOTE, FAR_PRICE, CHECK_MOST, TRIP_MOST, CRYPTO_FILLED):
        assert not any(value in line for line in plain), value
    assert not any(FINAL_GATE_REASON in line for line in plain)
    assert all(FINAL_GATE_REASON in line for line in reasons)
    everything = ran.setup.stdout.getvalue()
    for phrase in ("Robinhood refused", "planted", "Traceback"):
        assert phrase not in everything
    for account in ran.scenario.accounts:
        assert account.number not in everything
        if account.cash and account.unsettled_funds:
            settled = Decimal(account.cash) - Decimal(account.unsettled_funds)
            assert str(settled) not in everything, settled


def test_a_crypto_order_reply_with_an_unreadable_field_names_its_path_and_no_value(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN the limit buy's answer holding a price the model can't read (the harness answers 200)
    planted = "PLANTED-price-qk"
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        crypto_account=True,
        answers={LIMIT: {"price": [planted]}},
    )

    kind = (
        "UnexpectedResponseError, status 200, the reply can't be read as an order "
        "(CryptoOrder.price: expected a decimal number); the order may have been placed, so read "
        "the open orders and the recent order history before placing it again"
    )
    assert ran.outside[-3:] == [
        f"{LIMIT}: rejected, {kind}",
        f"stopped at {LIMIT}: {kind}",
        f"still open: {LIMIT}",
    ]
    assert planted not in ran.setup.stdout.getvalue()
    assert ran.code == FAILED_EXIT


# The planned figures on the confirmation screen.


def planned(ran: FinalGateRun) -> list[str]:
    return [line for line in ran.confirmation if line.startswith(PLANNED_PREFIX)]


@pytest.mark.parametrize("crypto_account", [False, True], ids=["no-account", "account"])
def test_the_screen_plans_the_crypto_limit_buy_and_round_trip_from_the_pairs_quote(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    crypto_account: bool,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, APPROVE * 3, crypto_account=crypto_account)

    # THEN each order planned with the figures its own screen shows, and the check unplanned
    assert planned(ran) == [
        f"planned {LIMIT}: price {FAR_PRICE}, cash need {CHECK_MOST}",
        f"planned {TRIP}: price none, cash need {TRIP_MOST}",
    ]
    # AND the account read at the step still decides whether each order runs
    assert ran.outcome(LIMIT) == (RESTED if crypto_account else PARKED)


def test_the_scenarios_quote_without_a_bid_or_ask_plans_each_crypto_order_as_no_quote(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, crypto_quote=(None, None))

    assert planned(ran) == [f"planned {LIMIT}: no quote", f"planned {TRIP}: no quote"]


def test_a_run_declined_at_the_screen_plans_the_crypto_orders_and_sends_nothing(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    scenario = final_gate_scenario(crypto_quote=FINAL_GATE_CRYPTO_QUOTE, crypto_account=True)
    setup = final_gate_setup(APPROVE, confirm="no")
    arguments = dataclasses.replace(scenario.arguments, selection=CRYPTO_ONLY)

    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    ran = Ran(setup, code, scenario)
    assert len(planned(ran)) == 2
    assert ran.outside[-1] == f"stopped at confirmation: {CONFIRMATION_DECLINED}"
    assert non_gets(http) == []
