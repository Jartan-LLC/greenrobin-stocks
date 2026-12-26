"""The final-gate tool's run core, driven offline on the harness client through the real gate.

Every run here takes ``final_gate_setup``'s collaborators, whose client sends each request
through the gate to the suite mock, and ``final_gate_scenario``'s answers: a three-account
listing whose default isn't first, every read the run makes and every order's answer,
re-reads and cancel, each value planted. "Sends nothing" means ``http.calls`` holds no
non-GET request for it. Each test asserts its own steps' lines and their relative order
only, never the whole line list, which later steps extend.
"""

import dataclasses
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import FullLoginRequiredError, StockInstrument, StockQuote, UnknownSymbol
from greenrobin_stocks._banking._internal_transfers.routine import (
    CREATE_URL,
    PRE_CREATE_URL,
    VALIDATION_URL,
)
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.integration.final_gate.confirmation import CONFIRMATION_DECLINED
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.orders import CANCEL_WAIT_SECONDS, FILL_WAIT_SECONDS
from tests.integration.final_gate.output import (
    NOT_SENT,
    REASON_PREFIX,
    SCREEN_CLOSE,
    SCREEN_OPEN,
)
from tests.integration.final_gate.picks import DEFAULT_STOCK, STOCK_WHY
from tests.integration.final_gate.run import EVERY_STEP_SKIPPED, FAILED_EXIT, RunArguments, run
from tests.integration.final_gate.selection import EVERY_SECTION
from tests.integration.final_gate.steps import (
    CRYPTO_API_STOPS,
    CRYPTO_LIMIT_BUY,
    DEPOSIT,
    INTERNAL_TRANSFER,
    POLL_SECONDS,
    STEPS,
    WATCHLIST_DUPLICATE,
    WITHDRAWAL,
    XSP_BUY,
    GateSection,
)
from tests.integration.final_gate.transfer_section import DEFAULT_ROW
from tests.integration.final_gate_crypto_trading_api_support import OfficialApi, write_key_file
from tests.integration.final_gate_offline import (
    FINAL_GATE_ACCOUNTS,
    FINAL_GATE_BANK_LINK,
    FINAL_GATE_CRYPTO_QUOTE,
    FINAL_GATE_FRACTIONAL,
    FINAL_GATE_GATE_NUMBER,
    FINAL_GATE_OPTION_ID,
    FINAL_GATE_REASON,
    FINAL_GATE_REFUSED_KEYS,
    FINAL_GATE_RESTING_KEYS,
    FINAL_GATE_SESSION_DIR,
    FINAL_GATE_SPREAD_KEYS,
    FINAL_GATE_STOCK,
    FINAL_GATE_TRANSFER_ACCOUNTS,
    FINAL_GATE_TRANSFERS,
    FINAL_GATE_TRIP_KEYS,
    FINAL_GATE_XSP_ID,
    FINAL_GATE_XSP_KEYS,
    FinalGateAccount,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenario,
    FinalGateScenarioFactory,
    FinalGateSetup,
    cancelled_ids,
    final_gate_order_keys,
    masked_reason,
    non_gets,
    placed,
    refusal,
    with_gate,
)
from tests.integration.final_gate_watchlists_support import WatchlistServer
from tests.integration.live_login import SETUP_MESSAGE

pytestmark = pytest.mark.unit

REFUSED_FIELD = "price"
"""The field a planted refusal's reason is under."""

API = "https://api.robinhood.com"
ORDERS_URL = f"{API}/orders/"
OPTION_ORDERS_URL = f"{API}/options/orders/"
GATE = FINAL_GATE_ACCOUNTS[1]
OTHERS = (FINAL_GATE_ACCOUNTS[0], FINAL_GATE_ACCOUNTS[2])
APPROVE_ALL = f"{APPROVAL_WORD}\n" * 30
INTERNAL_TRANSFER_URLS = (VALIDATION_URL, PRE_CREATE_URL, CREATE_URL)
"""The internal transfer's requests that name the second account."""
DECLINE = "no\n"
SCREENS_BEFORE_PENNY = 9
"""The approval screens of a default run before the penny buy's: every resting order's."""

RESTING_SELLS = ("limit sell", "stop-loss sell", "trailing-stop sell")
OWN_SECTIONS = {GateSection.STOCK_ORDERS, GateSection.OPTION_ORDERS}
OWN_STEPS = tuple(step.name for step in STEPS if step.section in OWN_SECTIONS)
"""The order steps of these sections; no test here asserts the other sections' rows."""
CONTROL_SPREAD = "SPX debit spread on the tick"
OFF_TICK_SPREAD = "SPX debit spread off the tick"
XSP_SPREAD = "XSP debit spread"
SCHEDULE_SPREAD = "SPX debit spread at $3.05"
OWN_ORDER_KEYS = tuple(
    key
    for key in (*FINAL_GATE_RESTING_KEYS, *FINAL_GATE_TRIP_KEYS, *FINAL_GATE_XSP_KEYS)
    if key not in FINAL_GATE_REFUSED_KEYS
)
"""The orders of those steps a default run places, a round trip's buy and sell apart: the
library refuses the off-tick spread before sending."""
RESTED = "rested, cancel confirmed"
XSP_RESTED = "rested (state confirmed), cancel confirmed"
"""An XSP order's line: it names the state word the re-read before its cancel found."""
READ_REFUSED = FinalGateRefusal(503, "planted")
READ_REFUSED_KIND = "RetryLaterError, status 503"
NO_LOT = "skipped, no open lot (the chosen-lot sell of #73 stays proven offline)"
NO_FIT = "skipped, no held position fits ({} with a whole share available for sells, none kept)"
"""A resting sell's line when no held position is kept, with the count of fitting ones."""


@dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run: its collaborators and exit code, and the scenario it ran."""

    scenario: FinalGateScenario

    def index(self, line: str) -> int:
        return self.outside.index(line)

    def after_line(self, line: str) -> str:
        """The line after ``line``, outside the screens."""
        return self.outside[self.index(line) + 1]


def start(
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    typed: str = APPROVE_ALL,
    *,
    terminal: bool = True,
    arguments: RunArguments | None = None,
    **overrides: Any,
) -> Ran:
    scenario = scenario_factory(**overrides)
    setup = setup_factory(typed, terminal=terminal, confirm=APPROVAL_WORD)
    code = run(
        arguments or scenario.arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
    )
    return Ran(setup, code, scenario)


def orders(http: HttpMock) -> list[Mapping[str, Any]]:
    """Every order request's body, in order, cancels left out."""
    return [
        json.loads(request.content)
        for request in non_gets(http)
        if str(request.url).split("?", 1)[0] in {ORDERS_URL, OPTION_ORDERS_URL}
    ]


def test_the_account_reads_line_comes_first_with_the_type_and_count_only(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, accounts=with_gate(day_trades=(1, 1)))

    assert ran.lines[0] == "account reads: margin, option_level_3, 2 day trades"
    assert ran.code == 0


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"listing": FinalGateRefusal(500, "planted")}, id="listing-fails"),
        pytest.param({"accounts": with_gate(type="joint")}, id="unknown-type"),
        pytest.param({"accounts": with_gate(type=None)}, id="no-type"),
        pytest.param({"day_trades": FinalGateRefusal(500, "planted")}, id="day-trades-fail"),
        pytest.param({"accounts": with_gate(day_trades=None)}, id="day-trades-null"),
    ],
)
def test_a_failed_or_unknown_account_read_stops_with_nothing_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    overrides: dict[str, Any],
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, **overrides)

    assert ran.code == FAILED_EXIT
    assert ran.lines[0].startswith("stopped at account reads: ")
    assert ran.outcome("account reads") is None
    assert ran.outcome("limit buy") is None
    assert non_gets(http) == []
    assert SCREEN_OPEN not in ran.lines


@pytest.mark.parametrize(
    ("named", "gate", "links", "accounts"),
    [
        # The internal transfer goes to the listing's default, so the transfers run with the
        # default A0 and the gate account named
        pytest.param(
            FINAL_GATE_GATE_NUMBER,
            FINAL_GATE_TRANSFER_ACCOUNTS[1],
            [FINAL_GATE_BANK_LINK],
            FINAL_GATE_TRANSFER_ACCOUNTS,
            id="transfers",
        ),
        pytest.param(
            FINAL_GATE_ACCOUNTS[2].number,
            FINAL_GATE_ACCOUNTS[2],
            [],
            FINAL_GATE_ACCOUNTS,
            id="named",
        ),
    ],
)
def test_every_read_and_order_names_the_gate_account_and_cancels_only_this_runs_orders(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    named: str | None,
    gate: FinalGateAccount,
    links: list[Mapping[str, object]],
    accounts: tuple[FinalGateAccount, ...],
) -> None:
    # GIVEN a listing of three accounts, each with its own records, the gate account named, and
    # for the transfers case a bank link, so the transfers run too
    scenario = final_gate_scenario(bank_links=links, accounts=accounts, named_account=named)
    arguments = scenario.arguments
    setup = final_gate_setup(APPROVE_ALL)

    # WHEN the run goes through every step
    code = run(
        arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
    )

    # THEN no request names another account but the account-filter check's one read of two
    # named accounts, a GET, the internal transfer's validation read and two POSTs, which
    # name the second account, and the bank transfers' two POSTs, which name the default;
    # each that names one names the gate's
    named_two = [
        call.request
        for call in http.calls
        if "," in call.request.url.params.get("account_numbers", "")
    ]
    assert [request.method for request in named_two] == ["GET"]
    internal = [
        call.request
        for call in http.calls
        if str(call.request.url).split("?", 1)[0] in INTERNAL_TRANSFER_URLS
    ]
    assert [request.method for request in internal] == (["GET", "POST", "POST"] if links else [])
    default = FINAL_GATE_TRANSFER_ACCOUNTS[0].number
    bank = [
        call.request
        for call in http.calls
        if call.request.method == "POST" and str(call.request.url) == FINAL_GATE_TRANSFERS
    ]
    assert len(bank) == (2 if links else 0)
    assert all(f"account_id={default}" in request.content.decode() for request in bank)
    others = [account.number for account in FINAL_GATE_ACCOUNTS if account.number != gate.number]
    for call in http.calls:
        if call.request in named_two or call.request in internal or call.request in bank:
            continue
        sent = f"{call.request.url} {call.request.content.decode()}"
        assert not any(number in sent for number in others), sent
    urls = [str(call.request.url) for call in http.calls]
    assert f"{API}/accounts/{gate.number}/recent_day_trades/" in urls
    assert any(f"account_number={gate.number}" in url for url in urls if "/positions/" in url)
    held_id = scenario.instrument_ids[gate.held]
    assert any(f"/tax_lots/open/{gate.number}/{held_id}/" in url for url in urls)
    bodies = orders(http)
    # The spreads run only on an account at options Level 3
    spreads = () if gate.effective_option_level else FINAL_GATE_SPREAD_KEYS
    assert len(bodies) == len([key for key in OWN_ORDER_KEYS if key not in spreads])
    assert all(body["account"] == f"{API}/accounts/{gate.number}/" for body in bodies)
    # AND the sells chose the gate account's own position and lot
    sold = [
        body for body in bodies if body.get("side") == "sell" and body["symbol"] != FINAL_GATE_STOCK
    ]
    assert {body["symbol"] for body in sold if body["symbol"] != FINAL_GATE_FRACTIONAL} == {
        gate.held
    }
    (lot_sell,) = [body for body in bodies if "tax_lots" in body]
    assert lot_sell["tax_lots"] == [
        {"open_lot_id": f"LOT-{gate.number}-qz", "quantity": gate.lot_quantity}
    ]
    # AND every cancel is of an order this run placed, each once
    cancelled = cancelled_ids(http)
    assert set(cancelled) <= set(scenario.order_ids.values())
    for key in FINAL_GATE_RESTING_KEYS:
        assert cancelled.count(scenario.order_ids[key]) == 1, key
    assert code == 0
    assert ran_outcomes(setup, OWN_STEPS)


def ran_outcomes(setup: FinalGateSetup, names: Sequence[str]) -> bool:
    lines = setup.stdout.getvalue().splitlines()
    return all(any(line.startswith(f"{name}: ") for line in lines) for name in names)


@pytest.mark.parametrize(
    ("accounts", "named", "cause"),
    [
        pytest.param(FINAL_GATE_ACCOUNTS, "5QR00999", "named account not listed", id="not-listed"),
        pytest.param(with_gate(is_default=None), None, "no single default account", id="none"),
        pytest.param(
            (
                dataclasses.replace(FINAL_GATE_ACCOUNTS[0], is_default=True),
                *FINAL_GATE_ACCOUNTS[1:],
            ),
            None,
            "no single default account",
            id="two",
        ),
    ],
)
def test_no_single_gate_account_stops_before_any_order(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    accounts: Sequence[FinalGateAccount],
    named: str | None,
    cause: str,
) -> None:
    scenario = final_gate_scenario(accounts=accounts)
    setup = final_gate_setup(APPROVE_ALL)

    code = run(
        dataclasses.replace(scenario.arguments, account_number=named),
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
    )

    assert code == FAILED_EXIT
    assert setup.stdout.getvalue().splitlines()[0] == f"stopped at account reads: {cause}"
    assert non_gets(http) == []
    assert [str(call.request.url).split("?")[0] for call in http.calls] == [f"{API}/accounts/"]


@pytest.mark.parametrize(
    ("unnamed", "role"),
    [
        pytest.param("stock", "resting and penny stock", id="stock"),
        pytest.param("fractional_stock", "fractional stock", id="fractional"),
    ],
)
def test_an_unnamed_stock_role_is_spy_shown_on_the_confirmation_screen(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    unnamed: str,
    role: str,
) -> None:
    # GIVEN no instrument found for the default stock, which the planned figures look up
    scenario = final_gate_scenario()
    http.get(f"{API}/instruments/", query={"symbols": DEFAULT_STOCK}, json={"results": []})
    arguments = dataclasses.replace(scenario.arguments, **{unnamed: None})
    setup = final_gate_setup(APPROVE_ALL, confirm="no")

    code = run(
        arguments,
        client=setup.client,
        gate=setup.gate,
        clock=setup.clock,
    )

    ran = Ran(setup, code, scenario)
    assert f"{role}: {DEFAULT_STOCK} ({STOCK_WHY})" in ran.confirmation
    assert ran.outside[-1] == f"stopped at confirmation: {CONFIRMATION_DECLINED}"
    assert non_gets(http) == []
    assert code == FAILED_EXIT


def test_an_xsp_option_id_not_on_xsp_stops_before_any_order_naming_its_role(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        options={FINAL_GATE_XSP_ID: {"chain_symbol": "SPY"}},
    )

    assert ran.code == FAILED_EXIT
    assert ran.outside[0].startswith("account reads: ")
    assert ran.outside[1] == "stopped at XSP buy limit: XSP option is not an option on XSP"
    assert non_gets(http) == []


@pytest.mark.parametrize(
    ("account_type", "trades", "penny", "fractional"),
    [
        pytest.param("margin", (0, 0), "filled", "filled", id="margin-0"),
        pytest.param("margin", (1, 0), "filled", "filled", id="margin-1"),
        pytest.param("margin", (1, 1), "filled", "held", id="margin-2"),
        pytest.param("margin", (2, 1), "held", "held", id="margin-3"),
        pytest.param("margin", (3, 2), "held", "held", id="margin-5"),
        pytest.param("cash", (2, 1), "filled", "filled", id="cash-3"),
    ],
)
def test_the_day_trade_plan_holds_the_later_round_trip_first_on_margin_only(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    account_type: str,
    trades: tuple[int, int],
    penny: str,
    fractional: str,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        accounts=with_gate(type=account_type, day_trades=trades),
    )

    assert ran.outcome("penny round trip") == penny
    assert ran.outcome("fractional round trip") == fractional
    assert ran.outcome("XSP buy limit") == XSP_RESTED
    held = [
        name
        for name, outcome in (("penny", penny), ("fractional", fractional))
        if outcome == "held"
    ]
    for name in held:
        assert placed(http, f"{name} round trip buy") == []
    assert ran.code == 0


@pytest.mark.parametrize(
    ("cash", "multiplier", "outcome"),
    [
        pytest.param("35.00", "100.0000", RESTED, id="exactly-covered"),
        pytest.param("34.99", "100.0000", "skipped, settled cash short", id="a-cent-short"),
        pytest.param("35.00", None, RESTED, id="no-multiplier-covered"),
        pytest.param("34.99", None, "skipped, settled cash short", id="no-multiplier-short"),
    ],
)
def test_an_option_buy_at_035_needs_35_dollars_of_settled_cash(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    cash: str,
    multiplier: str | None,
    outcome: str,
) -> None:
    # GIVEN the option's bid at 0.70, so its limit is 0.35, and settled cash at the boundary
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        accounts=with_gate(cash=cash, unsettled_funds="0.00"),
        options={FINAL_GATE_OPTION_ID: {"trade_value_multiplier": multiplier}},
    )

    assert ran.outcome("equity option limit buy") == outcome
    covered = outcome == RESTED
    assert ran.screened("equity option limit buy") is covered
    assert len(placed(http, "equity option limit buy")) == (1 if covered else 0)
    assert ran.outcome("penny round trip") == "filled"


@pytest.mark.parametrize(
    "gate",
    [
        pytest.param({"cash": "0.20", "unsettled_funds": "0.00"}, id="short"),
        pytest.param({"cash": "900.00", "unsettled_funds": "899.80"}, id="short-once-unsettled"),
        pytest.param({"cash": None}, id="cash-unreported"),
        pytest.param({"unsettled_funds": None}, id="unsettled-unreported"),
    ],
)
def test_a_buy_settled_cash_doesnt_cover_is_skipped_and_its_round_trip_sell_with_it(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    gate: dict[str, Any],
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, accounts=with_gate(**gate))

    for name in ("limit buy", "stop-limit buy", "penny round trip", "fractional round trip"):
        assert ran.outcome(name) == "skipped, settled cash short", name
        assert not ran.screened(name)
    assert not any(body.get("side") == "buy" for body in orders(http))
    assert not any(
        body.get("symbol") in {FINAL_GATE_STOCK, FINAL_GATE_FRACTIONAL} for body in orders(http)
    )
    # The sells need no cash, and the run goes on; every option buy skipped fails it.
    assert ran.outcome("limit sell") == RESTED
    assert ran.outside[-1].startswith(f"{EVERY_STEP_SKIPPED}option-orders: ")
    assert ran.code == FAILED_EXIT


STOCK_ON_SYMBOL = ("limit buy", "stop-limit buy", "extended-hours limit buy", "penny round trip")
HELD_ON_SYMBOL = ("limit sell", "stop-loss sell", "trailing-stop sell", "tax-lot limit sell")


@pytest.mark.parametrize(
    ("overrides", "skipped", "going_on"),
    [
        pytest.param(
            {"quotes": {FINAL_GATE_STOCK: (None, "0.4392")}},
            STOCK_ON_SYMBOL,
            "limit sell",
            id="buy-limit-no-bid",
        ),
        pytest.param(
            {"quotes": {FINAL_GATE_STOCK: ("0.4268", None)}},
            STOCK_ON_SYMBOL,
            "limit sell",
            id="buy-stop-no-ask",
        ),
        pytest.param(
            {"option_quotes": {FINAL_GATE_OPTION_ID: (None, "0.84")}},
            ("equity option limit buy",),
            "penny round trip",
            id="option-no-bid",
        ),
    ],
)
def test_an_order_without_the_quote_its_check_needs_is_skipped_and_the_run_goes_on(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    overrides: dict[str, Any],
    skipped: tuple[str, ...],
    going_on: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, **overrides)

    for name in skipped:
        assert ran.outcome(name) == "skipped, no quote", name
        assert not ran.screened(name)
        for key in (name, f"{name} buy", f"{name} sell"):
            if key in ran.scenario.order_ids:
                assert placed(http, key) == [], key
    assert ran.outcome(going_on) in {RESTED, "filled"}
    assert ran.outcome("XSP buy limit") == XSP_RESTED
    assert ran.code == 0


@pytest.mark.parametrize(
    ("symbol", "unread", "going_on"),
    [
        pytest.param(
            FINAL_GATE_STOCK,
            dict.fromkeys(STOCK_ON_SYMBOL, "stock quote"),
            "limit sell",
            id="bought-stock",
        ),
        pytest.param(
            GATE.held,
            dict.fromkeys(HELD_ON_SYMBOL, "stock quote"),
            "stop-limit buy",
            id="held-stock",
        ),
    ],
)
def test_a_failed_read_skips_its_orders_as_not_read_and_the_run_goes_on(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    symbol: str,
    unread: Mapping[str, str],
    going_on: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, quotes={symbol: READ_REFUSED})

    for name, read in unread.items():
        assert ran.outcome(name) == f"skipped, {read} not read, {READ_REFUSED_KIND}", name
        assert not ran.screened(name)
    assert ran.outcome(going_on) in {RESTED, "filled"}
    assert ran.outcome("XSP buy limit") == XSP_RESTED
    assert ran.code == 0


@pytest.mark.parametrize(
    ("overrides", "skipped"),
    [
        pytest.param(
            {"quotes": {FINAL_GATE_STOCK: ("0.0001", "0.4392")}},
            ("limit buy", "limit buy with trailing zeros", "extended-hours limit buy"),
            id="half-the-bid-shapes-to-zero",
        ),
        pytest.param(
            {"option_quotes": {FINAL_GATE_OPTION_ID: ("0.01", "0.84")}},
            ("equity option limit buy",),
            id="half-the-option-bid-under-its-tick",
        ),
    ],
)
def test_a_far_price_shaped_to_zero_is_too_near_the_market_and_skipped(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    overrides: dict[str, Any],
    skipped: tuple[str, ...],
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, **overrides)

    for name in skipped:
        assert ran.outcome(name) == "skipped, too near the market", name
        assert not ran.screened(name)
    assert len(orders(http)) == len(OWN_ORDER_KEYS) - len(skipped)
    assert ran.outcome("XSP buy limit") == XSP_RESTED
    assert ran.code == 0


SESSION_STEPS = (
    "extended-hours limit buy",
    "equity option limit buy",
    "penny round trip",
    "fractional round trip",
    "XSP buy limit",
)


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"market_open": False}, id="closed-today"),
        pytest.param({"regular": (-7200, -3600), "extended": (-9000, -3600)}, id="after-hours"),
    ],
)
def test_a_step_outside_its_session_is_skipped_with_its_round_trip_sell(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    overrides: dict[str, Any],
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, **overrides)

    for name in SESSION_STEPS:
        assert ran.outcome(name) == "skipped, outside its session", name
        assert not ran.screened(name)
    # Resting stock orders need no session: outside regular hours one waits for the next open.
    assert ran.outcome("limit buy") == RESTED
    assert not any(body.get("symbol") == FINAL_GATE_FRACTIONAL for body in orders(http))
    assert ran.outside[-1].startswith(f"{EVERY_STEP_SKIPPED}option-orders: ")
    assert ran.code == FAILED_EXIT


def test_a_failed_market_hours_read_skips_each_session_step_as_not_read(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, hours=READ_REFUSED)

    for name in SESSION_STEPS:
        assert ran.outcome(name) == f"skipped, market hours not read, {READ_REFUSED_KIND}", name
        assert not ran.screened(name)
    assert ran.outcome("limit buy") == RESTED
    assert ran.code == FAILED_EXIT


def test_the_extended_session_alone_lets_the_extended_hours_limit_rest(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, regular=(3600, 7200))

    assert ran.outcome("extended-hours limit buy") == RESTED
    assert ran.outcome("equity option limit buy") == "skipped, outside its session"


def test_a_round_trip_sell_reached_after_its_session_closes_stops_with_it_unfinished(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN regular hours closing one second in, and the penny buy filling on its second read
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        regular=(-3600, 1),
        rereads={
            "penny round trip buy": [
                {"state": "queued", "cumulative_quantity": "0"},
                {"state": "filled", "cumulative_quantity": "1.00000000"},
            ]
        },
    )

    assert ran.outcome("equity option limit buy") == RESTED
    assert ran.outside[-2:] == [
        "stopped at penny round trip: outside its session",
        "round trip unfinished: penny round trip",
    ]
    assert len(placed(http, "penny round trip buy")) == 1
    assert placed(http, "penny round trip sell") == []
    assert ran.outcome("fractional round trip") is None
    assert ran.code == FAILED_EXIT


def test_a_declined_resting_order_sends_nothing_and_the_run_goes_on(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, DECLINE + APPROVE_ALL)

    assert ran.outcome("limit buy") == "declined"
    assert placed(http, "limit buy") == []
    assert ran.scenario.order_ids["limit buy"] not in cancelled_ids(http)
    assert ran.index("limit buy: declined") < ran.index(f"limit sell: {RESTED}")
    assert ran.outcome("XSP buy limit") == XSP_RESTED
    assert ran.code == 0


def test_a_declined_round_trip_buy_skips_its_sell(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    answers = f"{APPROVAL_WORD}\n" * SCREENS_BEFORE_PENNY + DECLINE + APPROVE_ALL
    ran = start(final_gate_setup, final_gate_scenario, answers)

    assert ran.outcome("penny round trip") == "declined"
    assert placed(http, "penny round trip buy") == []
    assert placed(http, "penny round trip sell") == []
    assert ran.lines.count("step: penny round trip") == 1
    assert ran.outcome("fractional round trip") == "filled"
    assert ran.outcome("XSP buy limit") == XSP_RESTED
    assert ran.code == 0


def test_a_declined_round_trip_sell_goes_on_without_the_xsp_buy_and_ends_listing_it(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    answers = f"{APPROVAL_WORD}\n" * (SCREENS_BEFORE_PENNY + 1) + DECLINE + APPROVE_ALL
    ran = start(final_gate_setup, final_gate_scenario, answers)

    assert ran.outcome("penny round trip") == "declined"
    assert len(placed(http, "penny round trip buy")) == 1
    assert placed(http, "penny round trip sell") == []
    assert ran.outcome("fractional round trip") == "filled"
    assert ran.outcome("XSP buy limit") == "skipped, round trip unfinished or order open"
    assert placed(http, "XSP buy limit") == []
    assert ran.outside[-1] == "round trip unfinished: penny round trip"
    assert ran.code == FAILED_EXIT


def test_declining_every_order_sends_nothing_and_exits_zero(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN the default scenario, in which every order step shows its screen
    ran = start(final_gate_setup, final_gate_scenario, "")

    after_control = (OFF_TICK_SPREAD, SCHEDULE_SPREAD)
    assert OWN_STEPS[0] == "limit buy"
    assert OWN_STEPS[-4:] == (CONTROL_SPREAD, OFF_TICK_SPREAD, XSP_SPREAD, SCHEDULE_SPREAD)
    for name in OWN_STEPS:
        if name not in after_control:
            assert ran.outcome(name) == "declined", name
    for name in after_control:
        assert ran.outcome(name) == (
            "skipped, the on-tick control didn't rest with its price kept"
        ), name
    assert non_gets(http) == []
    assert ran.code == 0


def test_input_that_isnt_a_terminal_stops_at_the_first_order_with_nothing_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, terminal=False)

    assert ran.outside[-1] == "stopped at confirmation: input is not a terminal"
    assert ran.confirmation == []
    assert ran.outcome("limit buy") is None
    assert SCREEN_OPEN not in ran.lines
    assert non_gets(http) == []
    assert ran.code == FAILED_EXIT


def test_input_that_isnt_a_terminal_stops_at_the_confirmation_before_any_step(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        terminal=False,
        accounts=with_gate(cash="0.00", unsettled_funds="0.00"),
    )

    assert ran.outcome("limit buy") is None
    assert ran.outside[-1] == "stopped at confirmation: input is not a terminal"
    assert non_gets(http) == []


def test_a_rested_order_is_cancelled_and_reread_until_cancelled_on_the_fake_clock(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    queued = {"state": "queued", "cumulative_quantity": "0"}
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        rereads={"limit buy": [queued, queued, {"state": "cancelled", "cumulative_quantity": "0"}]},
    )

    order_id = ran.scenario.order_ids["limit buy"]
    assert ran.outcome("limit buy") == RESTED
    assert cancelled_ids(http).count(order_id) == 1
    rereads = [call for call in http.calls if call.request.url.path == f"/orders/{order_id}/"]
    # One read before the cancel, then until cancelled
    assert len(rereads) == 4
    # The run's first waits are the limit buy's read-back
    assert ran.setup.clock.waits[:2] == [POLL_SECONDS, POLL_SECONDS]
    assert ran.index(f"limit buy: {RESTED}") < ran.index(f"limit sell: {RESTED}")


@pytest.mark.parametrize(
    ("cancel", "reason"),
    [
        pytest.param(refusal(REFUSED_FIELD), True, id="refused"),
        pytest.param(httpx2.ReadTimeout("planted"), False, id="timeout"),
    ],
)
def test_a_cancel_that_raises_stops_listing_the_order_still_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    cancel: object,
    reason: bool,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, cancels={"limit buy": cancel})

    kind = "RequestRefusedError, status 400" if reason else "RequestTimeoutError, no status"
    expected = [
        f"limit buy: rejected, {kind}",
        *([masked_reason(REFUSED_FIELD)] if reason else []),
        f"stopped at limit buy: {kind}",
        "still open: limit buy",
    ]
    assert ran.outside[-len(expected) :] == expected
    assert non_gets(http)[-1].url.path.endswith("/cancel/")
    assert ran.code == FAILED_EXIT


def test_an_order_not_cancelled_when_the_wait_ends_stops_listing_it_still_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        rereads={"limit buy": [{"state": "queued", "cumulative_quantity": "0"}]},
    )

    assert ran.outside[-2:] == [
        "stopped at limit buy: open when its wait ended",
        "still open: limit buy",
    ]
    assert ran.setup.clock.waits == [POLL_SECONDS] * (CANCEL_WAIT_SECONDS // POLL_SECONDS)
    assert len(non_gets(http)) == 2
    assert ran.code == FAILED_EXIT


def run_interrupted(setup: FinalGateSetup, scenario: FinalGateScenario) -> list[str]:
    """Run until a planted ``KeyboardInterrupt``, which must come back out; the printed lines."""
    with pytest.raises(KeyboardInterrupt):
        run(
            scenario.arguments,
            client=setup.client,
            gate=setup.gate,
            clock=setup.clock,
        )
    return setup.stdout.getvalue().splitlines()


def test_a_ctrl_c_during_a_cancel_wait_lists_the_order_still_open_before_raising(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = final_gate_scenario(
        rereads={"limit buy": [{"state": "queued", "cumulative_quantity": "0"}]}
    )
    setup = final_gate_setup(APPROVE_ALL)

    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(setup.clock, "sleep", interrupt)

    assert run_interrupted(setup, scenario)[-2:] == [
        "stopped at limit buy: KeyboardInterrupt",
        "still open: limit buy",
    ]


def test_a_ctrl_c_while_an_order_is_sent_lists_it_still_open_before_raising(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = final_gate_scenario()
    answer = http.handle

    def interrupt_orders(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST" and str(request.url).split("?", 1)[0] == ORDERS_URL:
            raise KeyboardInterrupt
        return answer(request)

    monkeypatch.setattr(http, "handle", interrupt_orders)
    setup = final_gate_setup(APPROVE_ALL)

    assert run_interrupted(setup, scenario)[-2:] == [
        "stopped at limit buy: KeyboardInterrupt",
        "still open: limit buy",
    ]


def test_a_ctrl_c_at_the_approval_prompt_records_the_order_not_sent_and_stops(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = final_gate_scenario()
    setup = final_gate_setup(APPROVE_ALL)
    answers = iter([f"{APPROVAL_WORD}\n"])

    def interrupt(size: int = -1) -> str:
        # The confirmation screen's answer, then a Ctrl-C at the first order's prompt.
        for answer in answers:
            return answer
        raise KeyboardInterrupt

    monkeypatch.setattr(setup.stdin, "readline", interrupt)

    assert run_interrupted(setup, scenario)[-3:] == [
        SCREEN_CLOSE,
        f"limit buy: {NOT_SENT}",
        "stopped at limit buy: KeyboardInterrupt",
    ]
    assert non_gets(http) == []


def test_a_rejection_prints_its_step_line_then_its_reason_line_and_sends_nothing_more(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup, final_gate_scenario, answers={"limit sell": refusal(REFUSED_FIELD)}
    )

    assert ran.outside[-3:] == [
        "limit sell: rejected, RequestRefusedError, status 400",
        masked_reason(REFUSED_FIELD),
        "stopped at limit sell: RequestRefusedError, status 400",
    ]
    assert ran.outcome("limit buy") == RESTED
    assert len(placed(http, "limit sell")) == 1
    assert non_gets(http)[-1].url.path == "/orders/"
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(httpx2.ReadTimeout("planted"), id="timeout"),
        pytest.param(httpx2.RemoteProtocolError("planted"), id="connection-broken"),
    ],
)
def test_a_failure_without_an_answer_has_no_reason_line_and_lists_the_order_possibly_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    error: Exception,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, answers={"limit buy": error})

    (line,) = [line for line in ran.outside if line.startswith("limit buy: rejected, ")]
    assert line.endswith(", no status")
    following = ran.outside[ran.index(line) + 1]
    assert following.startswith("stopped at limit buy: ")
    assert ran.outside[-1] == "still open: limit buy"
    assert not any(line.startswith(REASON_PREFIX) for line in ran.lines)
    assert len(non_gets(http)) == 1
    assert ran.code == FAILED_EXIT


def test_a_send_that_never_connected_stops_with_nothing_listed_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup, final_gate_scenario, answers={"limit buy": httpx2.ConnectError("planted")}
    )

    assert ran.outside[-2:] == [
        "limit buy: rejected, ConnectionFailedError, no status",
        "stopped at limit buy: ConnectionFailedError, no status",
    ]
    assert len(non_gets(http)) == 1
    assert ran.code == FAILED_EXIT


def _order_step(key: str) -> str:
    """The step an order key belongs to: a round trip's buy and sell share their step."""
    return key.rsplit(" ", 1)[0] if key in FINAL_GATE_TRIP_KEYS else key


@pytest.mark.parametrize("status", [502, 504])
@pytest.mark.parametrize("key", OWN_ORDER_KEYS)
def test_a_gateway_error_on_an_order_stops_with_the_order_listed_still_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    key: str,
    status: int,
) -> None:
    # GIVEN a 5xx answer to one order's POST, which may come after Robinhood took the order
    ran = start(
        final_gate_setup, final_gate_scenario, answers={key: refusal(REFUSED_FIELD, status)}
    )

    # THEN the run stops there with the step still open, the XSP buy limit's included
    step = _order_step(key)
    kind = f"RequestRefusedError, status {status}"
    at = ran.index(f"{step}: rejected, {kind}")
    assert ran.outside[at + 1 : at + 4] == [
        masked_reason(REFUSED_FIELD),
        f"stopped at {step}: {kind}",
        f"still open: {step}",
    ]
    # AND that order was sent once, the run's last order request, and nothing after it
    sent = final_gate_order_keys(non_gets(http))
    assert (sent.count(key), sent[-1]) == (1, key)
    assert str(non_gets(http)[-1].url).split("?", 1)[0] in {ORDERS_URL, OPTION_ORDERS_URL}
    assert ran.code == FAILED_EXIT


def test_a_refusal_before_the_approval_lists_nothing_still_open(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN the XSP buy limit's option isn't active, a synthetic state: the library refuses
    # that opening order after its by-id read, before the POST the approval screen guards
    ran = start(
        final_gate_setup, final_gate_scenario, options={FINAL_GATE_XSP_ID: {"state": "inactive"}}
    )

    # THEN the run stops at that step with nothing listed still open
    assert ran.outside[-2:] == [
        "XSP buy limit: rejected, InactiveOptionError, no status",
        "stopped at XSP buy limit: InactiveOptionError, no status",
    ]
    assert not any(line.startswith("still open:") for line in ran.outside)
    # AND no approval screen was shown for it
    assert "step: XSP buy limit" not in ran.lines
    assert ran.code == FAILED_EXIT


def test_a_failure_that_isnt_a_refusal_before_the_approval_lists_nothing_still_open(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN the XSP buy limit's option has no state: its opening order fails on the record
    # after its by-id read, before the POST the approval screen guards
    ran = start(final_gate_setup, final_gate_scenario, options={FINAL_GATE_XSP_ID: {"state": None}})

    # THEN the run stops at that step with nothing listed still open
    assert ran.outside[-2:] == [
        "XSP buy limit: rejected, IncompleteResponseError, no status",
        "stopped at XSP buy limit: IncompleteResponseError, no status",
    ]
    assert not any(line.startswith("still open:") for line in ran.outside)
    # AND no approval screen was shown for it
    assert "step: XSP buy limit" not in ran.lines
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize(
    ("answers", "rereads", "cause", "lists"),
    [
        pytest.param(
            {"limit buy": {"state": "filled", "cumulative_quantity": "1"}},
            {},
            "filled",
            ["round trip unfinished: limit buy"],
            id="filled-in-its-answer",
        ),
        pytest.param(
            {"limit buy": {"state": "partially_filled", "cumulative_quantity": "0.4"}},
            {},
            "partly filled",
            ["still open: limit buy", "round trip unfinished: limit buy"],
            id="partly-filled-in-its-answer",
        ),
        pytest.param(
            {},
            {"limit buy": [{"state": "filled", "cumulative_quantity": "1"}]},
            "filled",
            ["round trip unfinished: limit buy"],
            id="filled-on-its-reread",
        ),
        pytest.param(
            {},
            {"limit buy": [{"state": "cancelled", "cumulative_quantity": "0.4"}]},
            "partly filled",
            ["still open: limit buy", "round trip unfinished: limit buy"],
            id="partly-filled-then-cancelled",
        ),
    ],
)
def test_a_resting_order_that_fills_stops_listing_its_step(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    answers: dict[str, Any],
    rereads: dict[str, Any],
    cause: str,
    lists: list[str],
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, answers=answers, rereads=rereads)

    assert ran.outside[-1 - len(lists) :] == [f"stopped at limit buy: {cause}", *lists]
    assert ran.outcome("limit sell") is None
    assert placed(http, "limit sell") == []
    assert ran.code == FAILED_EXIT


def test_a_round_trip_order_unfilled_when_its_wait_ends_stops_listing_it_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        rereads={"penny round trip buy": [{"state": "queued", "cumulative_quantity": "0"}]},
    )

    assert ran.outside[-2:] == [
        "stopped at penny round trip: open when its wait ended",
        "still open: penny round trip",
    ]
    assert ran.setup.clock.waits == [POLL_SECONDS] * (FILL_WAIT_SECONDS // POLL_SECONDS)
    assert placed(http, "penny round trip sell") == []
    assert non_gets(http)[-1].url.path == "/orders/"
    assert ran.code == FAILED_EXIT


def test_a_session_that_cant_be_renewed_mid_run_stops_with_the_setup_message(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup, final_gate_scenario, answers={"limit sell": FullLoginRequiredError()}
    )

    assert ran.outcome("limit buy") == RESTED
    # Approved before the session failed, it may have gone out.
    assert ran.outside[-2:] == [SETUP_MESSAGE, "still open: limit sell"]
    assert ran.outcome("limit sell") is None
    assert non_gets(http)[-1].url.path == "/orders/"
    assert ran.code == FAILED_EXIT


def test_the_xsp_buy_is_the_first_xsp_order_on_half_the_bid_with_its_cost_multiplier_included(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    assert ran.outcome("XSP buy limit") == XSP_RESTED
    assert ran.index("fractional round trip: filled") < ran.index(f"XSP buy limit: {XSP_RESTED}")
    xsp_orders = [body for body in orders(http) if FINAL_GATE_XSP_ID in json.dumps(body)]
    first = xsp_orders[0]
    on_xsp = [key for key in FINAL_GATE_XSP_KEYS if key.startswith("XSP ")]
    assert len(xsp_orders) == 1 + len(on_xsp)
    assert first["legs"][0]["option"].endswith(f"/{FINAL_GATE_XSP_ID}/")
    assert first["price"] == "0.06"
    assert first["trigger"] == "immediate"
    screen = ran.lines[ran.lines.index("step: XSP buy limit") :]
    assert "most it can cost: 6.000000" in screen[: screen.index(SCREEN_CLOSE)]
    placed_keys = [key for key in FINAL_GATE_XSP_KEYS if key not in FINAL_GATE_REFUSED_KEYS]
    xsp_ids = [ran.scenario.order_ids[key] for key in ("XSP buy limit", *placed_keys)]
    assert cancelled_ids(http)[-len(xsp_ids) :] == xsp_ids
    assert ran.code == 0


def test_an_xsp_order_filled_when_its_wait_ends_stops_the_run(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    filled = {"state": "filled", "processed_quantity": "1"}

    ran = start(
        final_gate_setup, final_gate_scenario, answers={"XSP buy limit by contract": filled}
    )

    assert "stopped at XSP buy limit by contract: filled" in ran.outside
    assert ran.code == FAILED_EXIT


def test_the_xsp_buy_rejected_is_the_result_with_its_reason_line_and_exits_zero(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        answers={"XSP buy limit": refusal(REFUSED_FIELD, 403)},
    )

    assert ran.outside[-2:] == [
        "XSP buy limit: rejected, RequestRefusedError, status 403",
        masked_reason(REFUSED_FIELD),
    ]
    assert not any(line.startswith("stopped at") for line in ran.outside)
    assert len(placed(http, "XSP buy limit")) == 1
    assert http.calls[-1].request.method == "POST"
    assert ran.code == 0


@pytest.mark.parametrize(
    ("bid", "outcome"),
    [
        pytest.param(None, "skipped, no quote", id="no-bid"),
        pytest.param("0.01", "skipped, too near the market", id="half-the-bid-under-the-tick"),
    ],
)
def test_the_xsp_buy_without_a_bid_or_with_half_of_it_under_the_tick_sends_nothing(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    bid: str | None,
    outcome: str,
) -> None:
    ran = start(
        final_gate_setup, final_gate_scenario, option_quotes={FINAL_GATE_XSP_ID: (bid, "0.19")}
    )

    assert ran.outcome("XSP buy limit") == outcome
    assert not ran.screened("XSP buy limit")
    assert placed(http, "XSP buy limit") == []
    assert ran.code == 0


def test_the_xsp_buy_isnt_placed_with_a_bought_quantity_unsold(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    answers = f"{APPROVAL_WORD}\n" * (SCREENS_BEFORE_PENNY + 3) + DECLINE + APPROVE_ALL
    ran = start(final_gate_setup, final_gate_scenario, answers)

    assert ran.outcome("fractional round trip") == "declined"
    assert ran.outcome("XSP buy limit") == "skipped, round trip unfinished or order open"
    assert not ran.screened("XSP buy limit")
    assert placed(http, "XSP buy limit") == []
    assert ran.code == FAILED_EXIT


def test_each_resting_sell_sells_one_share_of_the_held_position_and_nothing_is_bought_for_it(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    for name in RESTING_SELLS:
        (body,) = placed(http, name)
        assert (body["symbol"], body["side"], body["quantity"]) == (GATE.held, "sell", "1"), name
        assert ran.outcome(name) == RESTED
    assert not any(
        body.get("side") == "buy" and body.get("symbol") == GATE.held for body in orders(http)
    )


@pytest.mark.parametrize(
    "available",
    [
        pytest.param("0.500000", id="fractional-only"),
        pytest.param("0.000000", id="all-held-for-orders"),
    ],
)
def test_no_held_position_that_fits_skips_each_resting_sell_and_the_tax_lot_sell(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    available: str,
) -> None:
    position = {
        "account_number": GATE.number,
        "symbol": GATE.held,
        "quantity": "5.000000",
        "shares_available_for_sells": available,
    }
    ran = start(final_gate_setup, final_gate_scenario, positions=[position])

    for name in RESTING_SELLS:
        assert ran.outcome(name) == NO_FIT.format(0), name
        assert placed(http, name) == []
    assert ran.outcome("tax-lot limit sell") == NO_LOT
    assert ran.code == 0


def test_a_position_of_exactly_one_available_share_fits(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    position = {
        "account_number": GATE.number,
        "symbol": GATE.held,
        "quantity": "3.000000",
        "shares_available_for_sells": "1",
    }
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        positions=[position],
        accounts=with_gate(lot_quantity="1.000000"),
    )

    for name in (*RESTING_SELLS, "tax-lot limit sell"):
        assert ran.outcome(name) == RESTED, name


def test_the_tax_lot_sell_sells_one_open_lot_at_one_and_a_half_times_the_ask(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    (body,) = placed(http, "tax-lot limit sell")
    assert body["tax_lots"] == [{"open_lot_id": f"LOT-{GATE.number}-qz", "quantity": "2.000000"}]
    assert (body["symbol"], body["side"], body["price"]) == (GATE.held, "sell", "57.93")
    assert ran.scenario.order_ids["tax-lot limit sell"] in cancelled_ids(http)
    assert ran.outcome("tax-lot limit sell") == RESTED


@pytest.mark.parametrize(
    "lots",
    [
        pytest.param([], id="no-lot"),
        pytest.param(
            [
                {
                    "account_number": GATE.number,
                    "open_lot_id": "LOT-big",
                    "quantity_available": "6.000000",
                    "is_selectable": True,
                }
            ],
            id="lot-above-the-shares-available",
        ),
        pytest.param(
            [
                {
                    "account_number": GATE.number,
                    "open_lot_id": "LOT-x",
                    "quantity_available": "1.000000",
                    "is_selectable": False,
                }
            ],
            id="lot-not-selectable",
        ),
        pytest.param(
            [
                {
                    "account_number": GATE.number,
                    "open_lot_id": "LOT-today",
                    "quantity_available": "1.00000000",
                    "is_selectable": False,
                },
                {
                    "account_number": GATE.number,
                    "open_lot_id": "LOT-fractional",
                    "quantity_available": "0.91387200",
                    "is_selectable": True,
                },
            ],
            id="lot-fractional",
        ),
    ],
)
def test_the_tax_lot_sell_without_an_open_lot_that_fits_is_skipped_with_nothing_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    lots: list[dict[str, object]],
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, lots=lots)

    assert f"planned tax-lot limit sell: {NO_LOT.removeprefix('skipped, ')}" in ran.confirmation
    assert ran.outcome("tax-lot limit sell") == NO_LOT
    assert placed(http, "tax-lot limit sell") == []
    assert ran.outcome("equity option limit buy") == RESTED


def test_each_round_trip_sells_exactly_what_its_buy_filled(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    for name, symbol, filled in (
        ("penny round trip", FINAL_GATE_STOCK, "1.00000000"),
        ("fractional round trip", FINAL_GATE_FRACTIONAL, "0.004709"),
    ):
        (bought,) = placed(http, f"{name} buy")
        (sold,) = placed(http, f"{name} sell")
        assert (bought["symbol"], bought["side"]) == (symbol, "buy")
        assert (sold["symbol"], sold["side"], sold["quantity"]) == (symbol, "sell", filled)
        assert ran.outcome(name) == "filled"
    assert ran.index("penny round trip: filled") < ran.index("fractional round trip: filled")
    assert placed(http, "penny round trip buy")[0]["quantity"] == "1"
    (dollar_buy,) = placed(http, "fractional round trip buy")
    assert dollar_buy["dollar_based_amount"] == {"amount": "1", "currency_code": "USD"}
    assert {"quantity", "price", "preset_percent_limit"}.isdisjoint(dollar_buy)


PLANTED_RUNS = [
    pytest.param({}, APPROVE_ALL, id="full-run"),
    pytest.param(
        {"answers": {"stop-loss sell": refusal(REFUSED_FIELD)}}, APPROVE_ALL, id="rejection"
    ),
    pytest.param(
        {"answers": {"XSP buy limit": refusal(REFUSED_FIELD)}}, APPROVE_ALL, id="xsp-rejection"
    ),
    pytest.param(
        {"answers": {"limit buy": httpx2.ReadTimeout("planted")}}, APPROVE_ALL, id="timeout"
    ),
    pytest.param({}, f"{APPROVAL_WORD}\n" * 9 + DECLINE + APPROVE_ALL, id="declined-sell"),
    pytest.param({"accounts": with_gate(day_trades=None)}, APPROVE_ALL, id="read-stop"),
]


@pytest.mark.parametrize(("overrides", "answers"), PLANTED_RUNS)
def test_no_planted_value_appears_outside_the_screens_and_the_reason_line(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    overrides: dict[str, Any],
    answers: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, answers, **overrides)

    reasons = [line for line in ran.outside if line.startswith(REASON_PREFIX)]
    plain = [line for line in ran.outside if not line.startswith(REASON_PREFIX)]
    for value in ran.scenario.planted:
        assert not any(value in line for line in plain), value
    assert not any(FINAL_GATE_REASON in line for line in plain)
    assert all(FINAL_GATE_REASON in line for line in reasons)
    everything = ran.setup.stdout.getvalue()
    # No exception's own message, settled cash nowhere, the gate account's number on no line.
    for phrase in ("Robinhood refused", "timed out", "planted", "Traceback"):
        assert phrase not in everything
    for account in ran.scenario.accounts:
        assert account.number not in everything
        if account.cash and account.unsettled_funds:
            settled = str(_settled(account))
            assert settled not in everything, settled


def _settled(account: FinalGateAccount) -> Decimal:
    assert account.cash is not None
    assert account.unsettled_funds is not None
    return Decimal(account.cash) - Decimal(account.unsettled_funds)


def test_the_reason_line_and_the_screens_mask_the_gate_account_number(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(
        final_gate_setup, final_gate_scenario, answers={"limit sell": refusal(REFUSED_FIELD)}
    )

    (reason,) = [line for line in ran.outside if line.startswith(REASON_PREFIX)]
    assert reason == masked_reason(REFUSED_FIELD)
    assert any("{id}" in line for line in ran.lines if line.startswith("body: "))
    assert GATE.number not in ran.setup.stdout.getvalue()


# The held position a sell keeps: the first fitting one with a tradable, quoted stock


DELISTED = "DLSTX"
OTHER_DELISTED = "DLSTY"


def held(symbol: str, available: str = "5.000000", **fields: object) -> dict[str, object]:
    """A position of the gate account in the positions listing."""
    return {
        "symbol": symbol,
        "account_number": GATE.number,
        "quantity": available,
        "shares_available_for_sells": available,
        **fields,
    }


def calls_to(http: HttpMock, path: str, *, since: int = 0, **query: str) -> int:
    """How many GETs of ``path`` with ``query`` the run sent, from its ``since``-th request on."""
    return sum(
        1
        for call in http.calls[since:]
        if call.request.method == "GET"
        and call.request.url.path == path
        and all(call.request.url.params.get(key) == value for key, value in query.items())
    )


def lot_reads(http: HttpMock, *, since: int = 0) -> int:
    """How many open tax-lot reads the run sent, from its ``since``-th request on.

    ``get_tax_lots`` reads its account's open positions before its lots, as a sell does.
    """
    return sum(
        1
        for call in http.calls[since:]
        if call.request.method == "GET" and call.request.url.path.startswith("/tax_lots/open/")
    )


def on_approval(
    setup: FinalGateSetup, monkeypatch: pytest.MonkeyPatch, then: Callable[[], None]
) -> None:
    """Call ``then`` once the confirmation screen is answered, after its planned figures' reads."""
    ask = setup.gate.ask
    asked: list[bool] = []

    def answered(lines: Sequence[str]) -> bool:
        approved = ask(lines)
        if not asked:
            asked.append(approved)
            then()
        return approved

    monkeypatch.setattr(setup.gate, "ask", answered)


@pytest.mark.parametrize(
    ("stock", "overrides"),
    [
        pytest.param(held(DELISTED), {"instruments": {DELISTED: None}}, id="delisted"),
        pytest.param(held(DELISTED, instrument_is_halted=True), {}, id="halted"),
        pytest.param(
            held(DELISTED),
            {"instruments": {DELISTED: {"tradability": "untradable"}}},
            id="untradable",
        ),
        pytest.param(
            held(DELISTED),
            {"instruments": {DELISTED: {"tradability": "position_closing_only"}}},
            id="position-closing-only",
        ),
        pytest.param(held(DELISTED), {"quotes": {DELISTED: None}}, id="no-quote-for-a-known-stock"),
        pytest.param(held(DELISTED), {"quotes": {DELISTED: (None, "9.20")}}, id="no-bid"),
        pytest.param(held(DELISTED), {"quotes": {DELISTED: ("9.10", None)}}, id="no-ask"),
    ],
)
def test_each_sell_passes_over_a_first_position_it_doesnt_keep_and_sells_the_next(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    stock: dict[str, object],
    overrides: dict[str, Any],
) -> None:
    # GIVEN the passed-over position listed first, quoted unless the case says otherwise
    quotes = {DELISTED: ("9.10", "9.20"), **overrides.get("quotes", {})}
    others = {key: value for key, value in overrides.items() if key != "quotes"}
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        positions=[stock, held(GATE.held)],
        quotes=quotes,
        **others,
    )

    for name in (*RESTING_SELLS, "tax-lot limit sell"):
        (body,) = placed(http, name)
        assert body["symbol"] == GATE.held, name
        assert ran.outcome(name) == RESTED, name
    assert not any(body.get("symbol") == DELISTED for body in orders(http))


def test_the_listing_is_read_at_each_sell_and_a_symbol_is_looked_up_once(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN the requests sent before the approval, the planned figures' reads, set apart
    scenario = final_gate_scenario(
        positions=[held(DELISTED), held(GATE.held)],
        quotes={DELISTED: (None, None)},
        instruments={DELISTED: None},
    )
    setup = final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD)
    approved_at: list[int] = []
    on_approval(setup, monkeypatch, lambda: approved_at.append(len(http.calls)))
    code = run(scenario.arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    ran = Ran(setup, code, scenario)

    sells = (*RESTING_SELLS, "tax-lot limit sell")
    steps_from = approved_at[0]
    positions_reads = calls_to(http, "/positions/", since=steps_from, account_number=GATE.number)
    assert positions_reads == len(sells) + lot_reads(http, since=steps_from)
    assert calls_to(http, "/instruments/", symbols=DELISTED) == 1
    assert ran.code == 0


@pytest.mark.parametrize(
    "instrument",
    [
        pytest.param(None, id="unknown"),
        pytest.param({"tradability": "untradable"}, id="untradable"),
    ],
)
def test_a_tradable_symbol_is_looked_up_at_each_sell_one_passed_over_once_a_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    instrument: Mapping[str, object] | None,
) -> None:
    # GIVEN a position passed over by its instrument, then the gate account's tradable one
    scenario = final_gate_scenario(
        positions=[held(DELISTED), held(GATE.held)],
        quotes={DELISTED: (None, None)},
        instruments={DELISTED: instrument},
    )
    setup = final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD)
    look_up = setup.client.get_instruments_by_symbols
    looked_up: list[str] = []

    def counted(symbols: str) -> list[StockInstrument | UnknownSymbol]:
        looked_up.append(symbols)
        return look_up(symbols)

    monkeypatch.setattr(setup.client, "get_instruments_by_symbols", counted)

    code = run(scenario.arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    # THEN the passed-over symbol is looked up once a run, the tradable one at each sell
    sells = calls_to(http, "/positions/", account_number=GATE.number) - lot_reads(http)
    assert looked_up.count(DELISTED) == 1
    assert looked_up.count(GATE.held) == sells
    assert code == 0


def test_with_no_position_kept_each_sell_skips_counting_the_fitting_ones(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        positions=[held(DELISTED), held(OTHER_DELISTED), held("FRAKX", "0.500000")],
        quotes={DELISTED: (None, None), OTHER_DELISTED: (None, None)},
        instruments={DELISTED: None, OTHER_DELISTED: None},
    )

    for name in RESTING_SELLS:
        assert ran.outcome(name) == NO_FIT.format(2), name
        assert not ran.screened(name)
    assert ran.outcome("tax-lot limit sell") == NO_LOT
    assert not any(body.get("side") == "sell" and "tax_lots" in body for body in orders(http))
    assert ran.code == 0


def test_a_quote_without_a_bid_passes_the_position_over_for_its_step_only(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    monkeypatch: pytest.MonkeyPatch,
    http: HttpMock,
) -> None:
    # GIVEN the held stock's first quote read after the approval without a bid, its second
    # with a bid of 40.00; the planned figures' reads before the approval are left as answered
    scenario = final_gate_scenario()
    setup = final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD)
    read = setup.client.get_stock_quote_by_symbol
    held_reads: list[str] = []
    approved: list[bool] = []
    on_approval(setup, monkeypatch, lambda: approved.append(True))

    def read_quote(symbol: str) -> StockQuote:
        quote = read(symbol)
        if symbol != GATE.held or not approved:
            return quote
        held_reads.append(symbol)
        changed = {1: {"bid_price": None}, 2: {"bid_price": "40.00"}}.get(len(held_reads), {})
        return build(StockQuote, {**quote.raw, **changed})

    monkeypatch.setattr(setup.client, "get_stock_quote_by_symbol", read_quote)

    code = run(scenario.arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    ran = Ran(setup, code, scenario)
    assert ran.outcome("limit sell") == NO_FIT.format(1)
    # THEN the stop-loss sell prices off its own step's quote: half the new bid
    assert ran.outcome("stop-loss sell") == RESTED
    (stop,) = placed(http, "stop-loss sell")
    assert stop["stop_price"] == "20.00"
    assert ran.outcome("trailing-stop sell") == RESTED


def test_a_failed_instrument_lookup_skips_the_sell_as_not_read(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN the held stock's first instrument lookup after the approval refused, the planned
    # figures' lookups before it answered; the scenario's answer comes after
    scenario = final_gate_scenario()
    setup = final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD)
    lookup = f"{API}/instruments/"

    def refuse_the_next_lookup() -> None:
        found = [
            call.response
            for call in http.calls
            if str(call.request.url).split("?")[0] == lookup
            and call.request.url.params.get("symbols") == GATE.held
        ]
        assert isinstance(found[-1], httpx2.Response)
        http.get(lookup, query={"symbols": GATE.held}, status=500, body="planted")
        http.get(lookup, query={"symbols": GATE.held}, json=found[-1].json())

    on_approval(setup, monkeypatch, refuse_the_next_lookup)
    code = run(scenario.arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    ran = Ran(setup, code, scenario)

    kind = "RequestRefusedError, status 500"
    assert ran.outcome("limit sell") == f"skipped, stock instrument not read, {kind}"
    assert ran.outcome("stop-loss sell") == RESTED


def test_a_reason_naming_another_listed_account_shows_it_by_its_listing_label(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN the limit sell refused with a reason naming the gate account and another listed one
    other = OTHERS[0].number
    reason = FinalGateRefusal(400, {"account": [f"{GATE.number} can't sell for {other}"]})
    ran = start(final_gate_setup, final_gate_scenario, answers={"limit sell": reason})

    assert ran.after_line("limit sell: rejected, RequestRefusedError, status 400") == (
        "reason: account: {id} can't sell for {A0}"
    )
    for account in ran.scenario.accounts:
        assert account.number not in ran.setup.stdout.getvalue()


def test_no_listed_account_number_is_printed_unmasked_anywhere_in_a_full_run(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # GIVEN a run of every section on the default listing, where each kind of step that prints
    # Robinhood's reason is refused with one naming the gate account and both others: a crypto
    # API order, the watchlist duplicate, the three transfers and the XSP buy limit, whose
    # refusal ends only its part, last. The other orders rest. Of the requests a screen shows,
    # only the internal transfer's and the bank transfers' name another listed account: the
    # internal transfer's POSTs name the second, and the bank transfers', on their own rows,
    # the default, which their screens and reason lines show as {id}
    others = [account.number for account in OTHERS]
    named = FinalGateRefusal(
        400, {"account": [f"{GATE.number} named beside {others[0]} and {others[1]}"]}
    )
    reason = f"{REASON_PREFIX}account: {{id}} named beside {{A0}} and {{A2}}"
    on_default = f"{REASON_PREFIX}account: {{A1}} named beside {{id}} and {{A2}}"
    gfw = CRYPTO_API_STOPS[2]
    OfficialApi(http, stops={gfw.name.rsplit(" ", 1)[1]: named}).install(monkeypatch)
    WatchlistServer(http, duplicate=named).install(monkeypatch)
    write_key_file(tmp_path / FINAL_GATE_SESSION_DIR)
    scenario = final_gate_scenario(
        accounts=FINAL_GATE_TRANSFER_ACCOUNTS,
        named_account=FINAL_GATE_GATE_NUMBER,
        bank_links=[FINAL_GATE_BANK_LINK],
        crypto_account=True,
        crypto_quote=FINAL_GATE_CRYPTO_QUOTE,
        answers={XSP_BUY.name: named},
        deposit_reply=named,
        withdrawal_reply=named,
        create_reply=named,
    )
    setup = final_gate_setup(APPROVE_ALL * 2, confirm=APPROVAL_WORD)
    arguments = dataclasses.replace(scenario.arguments, selection=EVERY_SECTION)

    # WHEN the run goes through every step of every section
    code = run(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    # THEN each refused step's reason line shows the gate account as {id} and each other by its
    # listing label, and the internal transfer's screens show the second account, A0, as {A0}
    ran = Ran(setup, code, scenario)
    for step in (gfw, WATCHLIST_DUPLICATE, INTERNAL_TRANSFER, XSP_BUY):
        assert ran.after_line(f"{step.name}: {ran.outcome(step.name)}") == reason, step.name
    for step in (DEPOSIT, WITHDRAWAL):
        row = f"{step.name} ({DEFAULT_ROW})"
        assert ran.after_line(f"{row}: {ran.outcome(row)}") == on_default, row
    assert ran.screened(CRYPTO_LIMIT_BUY.name)
    internal = [screen for screen in ran.screens if f"step: {INTERNAL_TRANSFER.name}" in screen]
    assert len(internal) == 2
    assert all(any("{A0}" in line for line in screen) for screen in internal)
    # AND no listed account's number is printed anywhere, screens included
    printed = setup.stdout.getvalue()
    assert [account.number for account in scenario.accounts if account.number in printed] == []
