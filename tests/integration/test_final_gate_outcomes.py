"""The final gate's stricter outcomes, and one run that approves every step, offline.

A chosen section whose every order step skipped fails the run; an order counts as possibly
open from the moment its approval is typed; a resting order is re-read before its cancel.
The approve-all run drives every step past its approval on ``final_gate_scenario``'s
answers, with a crypto account, a usable bank link and one product step.
"""

import dataclasses
import io
from pathlib import Path
from typing import Any

import httpx2
import pytest

from tests.conftest import HttpMock
from tests.integration.final_gate.gate import APPROVAL_WORD, Declined, Gate
from tests.integration.final_gate.output import Ending, GateAccount, Screen
from tests.integration.final_gate.run import EVERY_STEP_SKIPPED, FAILED_EXIT, run
from tests.integration.final_gate.selection import EVERY_SECTION
from tests.integration.final_gate.spread_prices import OFF_TICK_REFUSED
from tests.integration.final_gate.steps import (
    ACCOUNT_READS,
    NO_CRYPTO_ACCOUNT_CHECK,
    STEPS,
    GateSection,
)
from tests.integration.final_gate.transfer_section import DEFAULT_ROW
from tests.integration.final_gate_offline import (
    FINAL_GATE_BANK_LINK,
    FINAL_GATE_CRYPTO_QUOTE,
    FINAL_GATE_GATE_NUMBER,
    FINAL_GATE_READ_OUTCOMES,
    FINAL_GATE_TRANSFER_ACCOUNTS,
    FinalGateFactory,
    FinalGateRun,
    FinalGateScenarioFactory,
    TerminalInput,
    non_gets,
    with_gate,
)
from tests.integration.test_final_gate_crypto_trading_api import (
    STOPS as API_STOPS,
)
from tests.integration.test_final_gate_crypto_trading_api import (
    OfficialApi,
    write_key_file,
)
from tests.integration.test_final_gate_products import (
    CONTRACT as PRODUCT_CONTRACT,
)
from tests.integration.test_final_gate_products import (
    LINE_NAME as PRODUCT_LINE,
)
from tests.integration.test_final_gate_products import (
    PRODUCT,
    TEST_STEP,
    product_replies,
)
from tests.integration.test_final_gate_refresh import answer_refused_then
from tests.integration.test_final_gate_watchlists import WatchlistServer
from tests.sessions.renewal_support import refresh_answer

pytestmark = pytest.mark.unit

API = "https://api.robinhood.com"
APPROVE_ALL = f"{APPROVAL_WORD}\n" * 43
RESTED = "rested, cancel confirmed"
XSP_RESTED = "rested (state confirmed), cancel confirmed"
XSP_ORDERS = (
    "XSP buy limit",
    "XSP buy limit by contract",
    "XSP buy limit with quantity 1.0",
    "XSP stop-limit buy",
)
OFF_TICK_SPREAD = "SPX debit spread off the tick"
"""Skipped: it prices below 3.00, where the library refuses a net price off its legs' tick."""
SPREADS = (
    "XSP debit spread",
    "SPX debit spread on the tick",
    "SPX debit spread at $3.05",
)
FILLED = "filled"
STOCK_STEPS = [step.name for step in STEPS if step.section is GateSection.STOCK_ORDERS]


def start(
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    typed: str = APPROVE_ALL,
    **overrides: Any,
) -> FinalGateRun:
    scenario = scenario_factory(**overrides)
    setup = setup_factory(typed, confirm=APPROVAL_WORD)
    code = run(scenario.arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    return FinalGateRun(setup, code)


def test_a_chosen_section_whose_every_order_step_skipped_fails_the_run_with_its_reasons(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN no settled cash and no held position, so no stock order can go out
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        accounts=with_gate(cash="0.00", unsettled_funds="0.00"),
        positions=[],
    )

    stock = f"{EVERY_STEP_SKIPPED}stock-orders: "
    (line,) = [line for line in ran.outside if line.startswith(stock)]
    assert line.startswith(f"{stock}limit buy: skipped, settled cash short; ")
    # The option buys need cash too, so their section fails on the next line.
    assert ran.outside[-1].startswith(f"{EVERY_STEP_SKIPPED}option-orders: ")
    for name in STOCK_STEPS:
        assert f"{name}: {ran.outcome(name)}" in line, name
    assert "limit sell: skipped, no held position fits" in line
    assert not any(body for body in non_gets(http) if str(body.url) == f"{API}/orders/")
    assert ran.code == FAILED_EXIT


def test_a_held_round_trip_counts_as_skipped(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
) -> None:
    # GIVEN three day trades on margin, holding both round trips, and nothing else to place
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        accounts=with_gate(cash="0.00", unsettled_funds="0.00", day_trades=(3, 0)),
        positions=[],
    )

    assert ran.outcome("penny round trip") == "held"
    assert any(
        "penny round trip: held" in line
        for line in ran.outside
        if line.startswith(EVERY_STEP_SKIPPED)
    )


def test_a_section_the_owner_declined_or_with_no_product_step_doesnt_fail_the_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, "")

    assert ran.outcome("limit buy") == "declined"
    assert ran.outcome("product order") == "skipped, no product step"
    assert not any(line.startswith(EVERY_STEP_SKIPPED) for line in ran.outside)
    assert ran.code == 0


def test_an_order_counts_as_open_from_its_approval_before_it_is_sent() -> None:
    seen: list[str] = []
    gate = Gate(TerminalInput(f"{APPROVAL_WORD}\n"), io.StringIO())
    marked: list[str] = []
    request = httpx2.Request("POST", f"{API}/orders/", json={"side": "buy"})

    def handler(sent: httpx2.Request) -> httpx2.Response:
        seen.append(f"sent with {marked}")
        return httpx2.Response(201, json={})

    screen = Screen("limit buy", GateAccount("5QR42257", "margin", {}), None, ending=Ending.AT_ONCE)
    with gate.armed(screen, on_approve=lambda: marked.append("limit buy")):
        gate.guard(handler)(request)

    assert seen == ["sent with ['limit buy']"]


def test_a_declined_order_is_never_counted_open() -> None:
    gate = Gate(TerminalInput("no\n"), io.StringIO())
    marked: list[str] = []
    request = httpx2.Request("POST", f"{API}/orders/", json={"side": "buy"})
    screen = Screen("limit buy", GateAccount("5QR42257", "margin", {}), None, ending=Ending.AT_ONCE)

    with (
        pytest.raises(Declined, match="declined"),
        gate.armed(screen, on_approve=lambda: marked.append("x")),
    ):
        gate.check(request)

    assert marked == []


@pytest.mark.parametrize(
    ("state", "lines"),
    [
        pytest.param(
            {"state": "filled", "cumulative_quantity": "1"},
            ["stopped at limit buy: filled", "round trip unfinished: limit buy"],
            id="filled",
        ),
        pytest.param(
            {"state": "queued", "cumulative_quantity": "0.5"},
            [
                "stopped at limit buy: partly filled",
                "still open: limit buy",
                "round trip unfinished: limit buy",
            ],
            id="partly-filled",
        ),
        pytest.param(
            {"state": "cancelled", "cumulative_quantity": "0"},
            ["stopped at limit buy: cancelled"],
            id="cancelled",
        ),
    ],
)
def test_a_resting_order_is_reread_before_its_cancel_and_a_fill_is_an_unfinished_round_trip(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    state: dict[str, str],
    lines: list[str],
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, before_cancel={"limit buy": state})

    assert ran.outside[-len(lines) :] == lines
    assert not any(request.url.path.endswith("/cancel/") for request in non_gets(http))
    assert ran.code == FAILED_EXIT


def test_the_approve_all_run_takes_every_step_past_its_approval(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # GIVEN the default margin account at options Level 3 (one day trade, so both round trips
    # and the spreads run), a crypto account, a bank link, a product step, a stored session
    # whose broken token Robinhood answers 401, Robinhood's lists for the watchlist writes,
    # and the official Crypto Trading API with a key file beside the stored session
    WatchlistServer(http).install(monkeypatch)
    OfficialApi(http).install(monkeypatch)
    write_key_file(tmp_path)
    answer_refused_then(http, refresh=refresh_answer())
    scenario = final_gate_scenario(
        accounts=FINAL_GATE_TRANSFER_ACCOUNTS,
        named_account=FINAL_GATE_GATE_NUMBER,
        crypto_account=True,
        crypto_quote=FINAL_GATE_CRYPTO_QUOTE,
        bank_links=[FINAL_GATE_BANK_LINK],
    )
    product_replies(http)
    arguments = dataclasses.replace(
        scenario.arguments,
        selection=EVERY_SECTION,
        product_contracts={PRODUCT: PRODUCT_CONTRACT},
    )
    setup = final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD, session_dir=tmp_path)

    code = run(
        arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
        product_steps=(TEST_STEP,),
    )

    ran = FinalGateRun(setup, code)
    expected = {
        "penny round trip": FILLED,
        "fractional round trip": FILLED,
        "crypto round trip": FILLED,
        NO_CRYPTO_ACCOUNT_CHECK.name: "not applicable, crypto account exists",
        "product order": None,
        PRODUCT_LINE: RESTED,
        # The gate account isn't the default: each bank transfer's refusal check, then its $1
        # on the default account
        "$1 deposit": "raised before sending",
        "$1 withdrawal": "raised before sending",
        "$1 internal transfer": "sent, read back, state completed",
        "refresh after a real 401": "renewed after the 401, pair rotated, read answered",
        "watchlist create": (
            "created, reply Watchlist, fields id, display_name; owner matches profile: yes"
        ),
        "watchlist duplicate create": "rejected, RequestRefusedError, status 400",
        "watchlist rename": "renamed, reply Watchlist, fields id, display_name",
        "watchlist delete": "deleted, reply none",
        "crypto API limit buy": "resting, time in force answered: gtc",
        "crypto API duplicate client order id": "rejected, CryptoApiOrderRefusedError, status 400",
        "crypto API state filter reads": (
            "open: lists it; partially_filled: doesn't list it; orders with its client order id: 1"
        ),
        "crypto API cancel": "cancelled, reply application/json, status 200; read back canceled",
        **{
            stop: "rested, cancel confirmed, reply application/json, status 200; time in force"
            f" answered: {stop.rsplit(' ', 1)[1]}"
            for stop in API_STOPS
        },
        "crypto API raw v2 limit buy": (
            "rested, cancel confirmed, reply application/json, status 200; time in force answered: gtc"
        ),
        "crypto API cookies": "none set",
        "crypto API order states": "canceled 6; outside the five known: none",
        **dict.fromkeys(XSP_ORDERS, XSP_RESTED),
        **dict.fromkeys(SPREADS, f"{XSP_RESTED}, price kept: yes"),
        OFF_TICK_SPREAD: f"skipped, {OFF_TICK_REFUSED}",
        **FINAL_GATE_READ_OUTCOMES,
    }
    for step in STEPS:
        if step is ACCOUNT_READS:
            continue
        assert ran.outcome(step.name) == expected.get(step.name, RESTED), step.name
    assert ran.outcome(PRODUCT_LINE) == RESTED
    for name in ("$1 deposit", "$1 withdrawal"):
        assert ran.outcome(f"{name} ({DEFAULT_ROW})") == "sent, account matches"
        assert ran.screened(f"{name} ({DEFAULT_ROW})")
    screened = [step.name for step in STEPS if ran.screened(step.name)]
    no_screen = {
        ACCOUNT_READS.name,
        NO_CRYPTO_ACCOUNT_CHECK.name,
        "crypto API state filter reads",
        "crypto API cancel",
        "crypto API cookies",
        "crypto API order states",
        "product order",
        OFF_TICK_SPREAD,
        *FINAL_GATE_READ_OUTCOMES,
    }
    assert screened == [step.name for step in STEPS if step.name not in no_screen]
    assert ran.screened(PRODUCT_LINE)
    assert not any(
        line.startswith(("still open", "round trip unfinished", "failed", EVERY_STEP_SKIPPED))
        for line in ran.outside
    )
    assert code == 0
