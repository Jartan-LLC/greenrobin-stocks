"""The integration tests' pytest wiring: the live run's, and the final gate's offline scaffolding.

The live run's part is its fixtures, ``test_read``'s cases and the report scrubbing. The run
logs in once, through the run configuration's client source, before the first item
that needs the client; a session that can't be renewed, or any other login failure, stops
the run before any case. Every integration-marked item's report holds report terms only:
its captured output and log records go, a failure reads as its failure line, and its
warnings are ignored, so the warnings summary can't quote a value. Unmarked items keep
pytest's own report. This file adds no option and no hook spec; run configuration comes
from ``-p`` plugins (``tests.integration.live_run``).

The final gate's part serves its offline tests: ``final_gate_setup`` builds the tool's
collaborators on the suite mock, and ``final_gate_scenario`` plants a whole run's replies.
"""

import datetime
import io
import json
from collections.abc import Generator, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol, cast

import httpx2
import pytest

from greenrobin_stocks import Client, FullLoginRequiredError
from tests.conftest import API, HttpMock
from tests.harness import FakeClock, build_client
from tests.integration import live_run
from tests.integration.final_gate.gate import Gate
from tests.integration.final_gate.run import RunArguments
from tests.integration.live_login import SETUP_MESSAGE, SessionStop
from tests.integration.live_run import CaseRunner, RunConfig
from tests.integration.report import failure_line

_LIVE_MODULE = "tests.integration.test_live"


@pytest.fixture(scope="session")
def run_config(pytestconfig: pytest.Config) -> RunConfig:
    """The run's configuration: a ``-p`` plugin's, or the live defaults."""
    return live_run.run_config(pytestconfig)


def _log_in(config: RunConfig) -> Client | str:
    try:
        return config.client_source()
    except (SessionStop, FullLoginRequiredError):
        return SETUP_MESSAGE
    except Exception as exc:
        return failure_line("login", exc)


@pytest.fixture(scope="session")
def run_client(run_config: RunConfig) -> Iterator[Client]:
    """The run's one logged-in client; the run stops instead when the login fails."""
    client = _log_in(run_config)
    if isinstance(client, str):
        live_run.stop(client)
    try:
        yield client
    finally:
        client.close()


@pytest.fixture(scope="session")
def case_runner(run_config: RunConfig, run_client: Client) -> CaseRunner:
    """The runner of the run's cases on its client."""
    return CaseRunner(run_config.registry, run_client)


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Give ``test_read`` one item per read case of the run, its id the case's method."""
    if metafunc.function.__module__ != _LIVE_MODULE or metafunc.function.__name__ != "test_read":
        return
    cases = live_run.run_config(metafunc.config).registry.cases
    metafunc.parametrize("case", cases, ids=[case.method for case in cases])


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Ignore every warning an integration item raises."""
    for item in items:
        if item.get_closest_marker("integration") is not None:
            item.add_marker(pytest.mark.filterwarnings("ignore"))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Scrub an integration item's report to report terms."""
    report = yield
    live_run.scrub_report(item, call, report)
    return report


class TerminalInput(io.StringIO):
    """Scripted input that reports itself a terminal, as the owner's would be."""

    def isatty(self) -> bool:
        """Report a terminal."""
        return True


@dataclass(frozen=True)
class FinalGateSetup:
    """The final-gate tool's collaborators offline: its gate, client, input, output and clock."""

    gate: Gate
    client: Client
    stdin: io.StringIO
    stdout: io.StringIO
    clock: FakeClock


class FinalGateFactory(Protocol):
    """Builds a ``FinalGateSetup`` whose input holds ``answers``, a terminal unless told not."""

    def __call__(self, answers: str = "", *, terminal: bool = True) -> FinalGateSetup:
        """Build the collaborators."""
        ...


@pytest.fixture
def final_gate_setup(http: HttpMock) -> Iterator[FinalGateFactory]:
    """Build the tool's collaborators on the suite mock, every request through the gate.

    The factory takes the scripted answer lines and whether the input reports itself a
    terminal; the client is the harness client whose handler is ``gate.guard(http.handle)``,
    so ``http`` records only what the gate let out.
    """
    clients: list[Client] = []

    def make(answers: str = "", *, terminal: bool = True) -> FinalGateSetup:
        stdin = TerminalInput(answers) if terminal else io.StringIO(answers)
        stdout = io.StringIO()
        gate = Gate(stdin, stdout)
        clock = FakeClock()
        client = build_client(Client, handler=gate.guard(http.handle), clock=clock)
        clients.append(client)
        return FinalGateSetup(gate, client, stdin, stdout, clock)

    yield make
    for client in clients:
        cast("httpx2.Client", client._state.http).close()


_FINAL_GATE_ORDERS = f"{API}/orders/"
_FINAL_GATE_OPTION_ORDERS = f"{API}/options/orders/"
_FINAL_GATE_OPEN = (-3600, 4 * 3600)
_FINAL_GATE_EXTENDED = (-2 * 3600, 6 * 3600)
FINAL_GATE_REASON = "PLANTED-REASON qx7 price off its tick"
"""The planted reason text of a scenario's refusal body."""


@dataclass(frozen=True)
class FinalGateAccount:
    """One account of a scenario's listing, with what each of its reads answers.

    Attributes:
        number: Its account number.
        type: Its type, ``cash``, ``margin`` or anything else.
        is_default: Its default marker.
        cash: Its cash, as sent.
        unsettled_funds: Its funds not yet settled, as sent.
        day_trades: Its recent equity and option day trades; ``None`` sends null lists.
        held: The symbol of its one held position.
        available: That position's shares available for sells, as sent.
        lot_quantity: The quantity available of that position's one open lot, as sent.
        brokerage_account_type: Its brokerage account type, which a transfer's IRA check
            reads.
    """

    number: str
    type: str | None
    is_default: bool | None
    cash: str | None
    unsettled_funds: str | None
    day_trades: tuple[int, int] | None
    held: str
    available: str = "5.000000"
    lot_quantity: str = "2.000000"
    brokerage_account_type: str | None = "individual"


@dataclass(frozen=True)
class FinalGateRefusal:
    """An answer outside 200 to 299: a status and a body, JSON unless it is text."""

    status: int
    body: object


FinalGateAnswer = Mapping[str, object] | FinalGateRefusal | Exception
"""An order or cancel answer: fields over the default JSON, a refusal, or a raised error."""

FinalGateDepositReply = FinalGateAnswer | str
"""The deposit's answer: as ``FinalGateAnswer``, or text, a 201 whose raw body it is."""

FINAL_GATE_STOCK = "PENYX"
FINAL_GATE_FRACTIONAL = "FRACX"
FINAL_GATE_OPTION_ID = "0e000001-0000-4000-8000-0000000000e1"
FINAL_GATE_XSP_ID = "0e000002-0000-4000-8000-0000000000e2"

FINAL_GATE_ACCOUNTS: tuple[FinalGateAccount, ...] = (
    FinalGateAccount("5QR71113", "margin", False, "6702.19", "3.33", (2, 1), "OTHAX", "7.000000"),
    FinalGateAccount("5QR42257", "margin", True, "4821.37", "12.04", (1, 0), "HELDX"),
    FinalGateAccount("5QR90364", "cash", None, "9154.62", "0.81", (0, 3), "OTHBX", "9.000000"),
)
"""The default listing: three accounts, the default second, each with its own records."""

FINAL_GATE_RESTING_KEYS = (
    "limit buy",
    "limit sell",
    "stop-loss sell",
    "stop-limit buy",
    "trailing-stop sell",
    "extended-hours limit buy",
    "tax-lot limit sell",
    "equity option limit buy",
    "XSP buy limit",
)
FINAL_GATE_TRIP_KEYS = (
    "penny round trip buy",
    "penny round trip sell",
    "fractional round trip buy",
    "fractional round trip sell",
)
FINAL_GATE_CRYPTO_KEYS = ("crypto limit buy", "crypto round trip buy", "crypto round trip sell")
_FINAL_GATE_OPTION_KEYS = {"equity option limit buy", "XSP buy limit"}
_FINAL_GATE_FILLED = {
    "penny round trip": "1.00000000",
    "fractional round trip": "0.004709",
    "crypto round trip": "12.02",
}

_FINAL_GATE_QUOTES: dict[str, tuple[str | None, str | None]] = {
    FINAL_GATE_STOCK: ("0.4268", "0.4392"),
    FINAL_GATE_FRACTIONAL: ("212.11", "212.37"),
    "HELDX": ("38.46", "38.62"),
    "OTHAX": ("71.84", "71.96"),
    "OTHBX": ("17.26", "17.38"),
}
_FINAL_GATE_TICKS = {"above_tick": "0.05", "below_tick": "0.01", "cutoff_price": "3.00"}

FINAL_GATE_TRANSFERS = f"{API}/ach/transfers/"
_FINAL_GATE_RELATIONSHIPS = f"{API}/ach/relationships/"
FINAL_GATE_BANK_ID = "0b000001-0000-4000-8000-0000000000b1"
FINAL_GATE_BANK_LINK: Mapping[str, object] = {
    "id": FINAL_GATE_BANK_ID,
    "url": f"{_FINAL_GATE_RELATIONSHIPS}{FINAL_GATE_BANK_ID}/",
    "account": f"{API}/accounts/{FINAL_GATE_ACCOUNTS[0].number}/",
    "state": "approved",
    "unlinked_at": None,
    "verified": True,
}
"""One usable bank link, linked to an account other than the gate account."""
FINAL_GATE_TRANSFER_ID = "0c000001-0000-4000-8000-0000000000c1"
FINAL_GATE_TRANSFER_STATE = "pending-qx3"

_FINAL_GATE_NUMMUS = "https://nummus.robinhood.com"
FINAL_GATE_CRYPTO_ORDERS = f"{_FINAL_GATE_NUMMUS}/orders/"
FINAL_GATE_CRYPTO_PAIR = "QDOGX"
FINAL_GATE_CRYPTO_PAIR_ID = "0a000001-0000-4000-8000-0000000000a1"
FINAL_GATE_CRYPTO_ACCOUNT_ID = "0a000002-0000-4000-8000-0000000000a2"
FINAL_GATE_CRYPTO_QUOTE = ("0.081734", "0.083196")
"""The pair's bid and ask a test registers to price the crypto orders."""
FINAL_GATE_CRYPTO_SMALLEST = "12.47"
"""The pair's smallest order, the quantity of #90's call and of the crypto limit buy."""
FINAL_GATE_CRYPTO_PRICE_INCREMENT = "0.000001"
FINAL_GATE_CRYPTO_QUANTITY_STEP = "0.01"


def _final_gate_id(prefix: str, index: int) -> str:
    return f"{prefix}{index:06x}-0000-4000-8000-{index:012x}"


@dataclass(frozen=True)
class FinalGateScenario:
    """What a scenario registered: the run's arguments, the ids it answers with, its plants.

    Attributes:
        arguments: The run's arguments: every role named, the default account.
        accounts: The listing it answers with.
        order_ids: The id each order (by step name, a round trip's by ``<name> buy`` and
            ``<name> sell``) is answered with.
        instrument_ids: Each symbol's instrument id.
        planted: Every value of its answers no line outside a screen or reason may hold.
    """

    arguments: RunArguments
    accounts: tuple[FinalGateAccount, ...]
    order_ids: Mapping[str, str]
    instrument_ids: Mapping[str, str]
    planted: tuple[str, ...]


class FinalGateScenarioFactory(Protocol):
    """Registers a scenario on the suite mock; each keyword overrides one of its answers."""

    def __call__(  # noqa: PLR0913 -- one keyword per answer a test varies
        self,
        *,
        accounts: Sequence[FinalGateAccount] = FINAL_GATE_ACCOUNTS,
        listing: FinalGateRefusal | None = None,
        day_trades: FinalGateRefusal | None = None,
        positions: Sequence[Mapping[str, object]] | None = None,
        lots: Sequence[Mapping[str, object]] | None = None,
        quotes: Mapping[str, tuple[str | None, str | None]] | None = None,
        ticks: Mapping[str, str | None] | None = None,
        options: Mapping[str, Mapping[str, object]] | None = None,
        option_quotes: Mapping[str, tuple[str | None, str | None]] | None = None,
        regular: tuple[int, int] = _FINAL_GATE_OPEN,
        extended: tuple[int, int] = _FINAL_GATE_EXTENDED,
        market_open: bool = True,
        hours: FinalGateRefusal | None = None,
        answers: Mapping[str, FinalGateAnswer] | None = None,
        rereads: Mapping[str, Sequence[Mapping[str, object]]] | None = None,
        cancels: Mapping[str, FinalGateAnswer] | None = None,
        bank_links: Sequence[Mapping[str, object]] | FinalGateRefusal = (),
        deposit_reply: FinalGateDepositReply | None = None,
        crypto_account: bool | FinalGateRefusal = False,
        crypto_quote: tuple[str | None, str | None] | FinalGateRefusal = (None, None),
        crypto_pair: Mapping[str, object] | None = None,
    ) -> FinalGateScenario:
        """Register the scenario."""
        ...


def _final_gate_reply(http: HttpMock, method: str, url: str, answer: object, **reply: Any) -> None:
    if isinstance(answer, FinalGateRefusal):
        if isinstance(answer.body, str):
            http.add(method, url, body=answer.body, status=answer.status, **reply)
        else:
            http.add(method, url, json=answer.body, status=answer.status, **reply)
    elif isinstance(answer, Exception):
        http.add(method, url, body=answer, **reply)
    else:
        http.add(method, url, json=answer, **reply)


def final_gate_order_key(url: str, body: Mapping[str, Any]) -> str:
    """Name the order an order request is for: its step, or ``<step> buy`` and ``<step> sell``.

    Read from the fields each order method sends, so a scenario answers each step's order
    whatever the steps before it did.
    """
    if url.split("?", 1)[0] == _FINAL_GATE_OPTION_ORDERS:
        return _final_gate_option_key(body)
    if url.split("?", 1)[0] == FINAL_GATE_CRYPTO_ORDERS:
        return _final_gate_crypto_key(body)
    return _final_gate_stock_key(body)


def _final_gate_crypto_key(body: Mapping[str, Any]) -> str:
    if body.get("side") == "sell":
        return "crypto round trip sell"
    return "crypto limit buy" if body.get("type") == "limit" else "crypto round trip buy"


def _final_gate_option_key(body: Mapping[str, Any]) -> str:
    legs = cast("list[Mapping[str, Any]]", body.get("legs") or [{}])
    option = str(legs[0].get("option", ""))
    return "XSP buy limit" if FINAL_GATE_XSP_ID in option else "equity option limit buy"


def _final_gate_stock_key(body: Mapping[str, Any]) -> str:
    if "tax_lots" in body:
        return "tax-lot limit sell"
    trip = (
        "fractional round trip"
        if body.get("symbol") == FINAL_GATE_FRACTIONAL
        else "penny round trip"
    )
    if body.get("side") == "buy":
        if body.get("market_hours") == "extended_hours":
            return "extended-hours limit buy"
        if body.get("trigger") == "stop":
            return "stop-limit buy"
        return f"{trip} buy" if "preset_percent_limit" in body else "limit buy"
    if body.get("trigger") == "stop":
        return "trailing-stop sell" if "trailing_peg" in body else "stop-loss sell"
    return "limit sell" if body.get("type") == "limit" else f"{trip} sell"


def _final_gate_iso(clock_now: float, offset: int) -> str:
    moment = datetime.datetime.fromtimestamp(clock_now + offset, datetime.UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _final_gate_accounts(  # noqa: PLR0913 -- the account answers a scenario varies
    http: HttpMock,
    listed: Sequence[FinalGateAccount],
    instrument_ids: Mapping[str, str],
    *,
    listing: FinalGateRefusal | None,
    day_trades: FinalGateRefusal | None,
    positions: Sequence[Mapping[str, object]] | None,
    lots: Sequence[Mapping[str, object]] | None,
) -> list[str]:
    planted: list[str] = []
    entries = [
        {
            "url": f"{API}/accounts/{account.number}/",
            "account_number": account.number,
            "type": account.type,
            "brokerage_account_type": account.brokerage_account_type,
            "is_default": account.is_default,
            "cash": account.cash,
            "unsettled_funds": account.unsettled_funds,
        }
        for account in listed
    ]
    listing_answer = listing or {"results": entries, "next": None}
    _final_gate_reply(http, "GET", f"{API}/accounts/", listing_answer)
    gate_number = next((account.number for account in listed if account.is_default is True), "")
    for account, entry in zip(listed, entries, strict=True):
        is_gate = account.number == gate_number
        planted += _final_gate_account(
            http,
            account,
            entry,
            instrument_ids,
            day_trades=day_trades if is_gate else None,
            positions=positions if is_gate else None,
            lots=lots if is_gate else None,
        )
    return planted


def _final_gate_account(  # noqa: PLR0913 -- one account's answers
    http: HttpMock,
    account: FinalGateAccount,
    entry: Mapping[str, object],
    instrument_ids: Mapping[str, str],
    *,
    day_trades: FinalGateRefusal | None,
    positions: Sequence[Mapping[str, object]] | None,
    lots: Sequence[Mapping[str, object]] | None,
) -> list[str]:
    number = account.number
    lot_id = f"LOT-{number}-qz"
    planted = [number, account.available, lot_id, account.lot_quantity]
    if account.cash and account.unsettled_funds:
        settled = Decimal(account.cash) - Decimal(account.unsettled_funds)
        planted += [account.cash, account.unsettled_funds, str(settled)]
    account_url = f"{API}/accounts/{number}/"
    http.get(account_url, json=entry)
    no_trade: dict[str, object] = {}
    trades: dict[str, object] = (
        {"account_number": number, "equity_day_trades": None, "option_day_trades": None}
        if account.day_trades is None
        else {
            "account_number": number,
            "equity_day_trades": [no_trade] * account.day_trades[0],
            "option_day_trades": [no_trade] * account.day_trades[1],
        }
    )
    _final_gate_reply(http, "GET", f"{account_url}recent_day_trades/", day_trades or trades)
    held = {
        "symbol": account.held,
        "instrument_id": instrument_ids[account.held],
        "account_number": number,
        "quantity": account.available,
        "shares_available_for_sells": account.available,
    }
    http.get(
        f"{API}/positions/",
        query={"nonzero": "true", "account_number": number},
        json={"results": list(positions) if positions is not None else [held], "next": None},
    )
    own_lot = {
        "open_lot_id": lot_id,
        "account_number": number,
        "instrument_id": instrument_ids[account.held],
        "quantity": account.lot_quantity,
        "quantity_available": account.lot_quantity,
        "is_selectable": True,
    }
    for symbol, instrument_id in instrument_ids.items():
        held_lots = list(lots) if lots is not None else [own_lot]
        found = held_lots if symbol == account.held else []
        http.get(
            f"{API}/tax_lots/open/{number}/{instrument_id}/",
            json={"results": found, "next": None},
        )
    return planted


def _final_gate_symbols(
    http: HttpMock,
    quotes: Mapping[str, tuple[str | None, str | None]],
    instrument_ids: Mapping[str, str],
    ticks: Mapping[str, str | None],
) -> list[str]:
    planted: list[str] = []
    for symbol, (bid, ask) in quotes.items():
        instrument_id = instrument_ids[symbol]
        instrument_url = f"{API}/instruments/{instrument_id}/"
        quote = {
            "symbol": symbol,
            "bid_price": bid,
            "ask_price": ask,
            "last_trade_price": ask or bid or "1.00",
            "instrument_id": instrument_id,
            "instrument": instrument_url,
        }
        planted += [value for value in (bid, ask) if value]
        instrument = {
            "id": instrument_id,
            "url": instrument_url,
            "symbol": symbol,
            "min_tick_size": ticks.get(symbol),
        }
        http.get(
            f"{API}/instruments/",
            query={"symbol": symbol},
            json={"results": [instrument]},
        )
        http.get(f"{API}/quotes/", query={"symbols": symbol}, json={"results": [quote]})
        http.get(f"{API}/marketdata/quotes/{instrument_id}/", json=quote)
    return planted


def _final_gate_options(
    http: HttpMock,
    options: Mapping[str, Mapping[str, object]],
    option_quotes: Mapping[str, tuple[str | None, str | None]],
) -> list[str]:
    planted: list[str] = []
    quotes = {
        FINAL_GATE_OPTION_ID: ("0.70", "0.84"),
        FINAL_GATE_XSP_ID: ("0.12", "0.19"),
        **option_quotes,
    }
    for option_id, chain in ((FINAL_GATE_OPTION_ID, FINAL_GATE_STOCK), (FINAL_GATE_XSP_ID, "XSP")):
        option_url = f"{API}/options/instruments/{option_id}/"
        instrument = {
            "id": option_id,
            "url": option_url,
            "chain_symbol": chain,
            "type": "call",
            "state": "active",
            "tradability": "tradable",
            "trade_value_multiplier": "100.0000",
            "min_ticks": _FINAL_GATE_TICKS,
            **options.get(option_id, {}),
        }
        bid, ask = quotes[option_id]
        planted += [option_id, *(value for value in (bid, ask) if value)]
        market = {
            "instrument": option_url,
            "instrument_id": option_id,
            "bid_price": bid,
            "ask_price": ask,
        }
        http.get(option_url, json=instrument)
        http.get(
            f"{API}/marketdata/options/",
            query={"instruments": option_url},
            json={"results": [market]},
        )
    return planted


def _final_gate_hours(
    http: HttpMock,
    *,
    regular: tuple[int, int],
    extended: tuple[int, int],
    market_open: bool,
    hours: FinalGateRefusal | None,
) -> None:
    start = FakeClock().now()
    hours_url = f"{API}/markets/XNYS/hours/{_final_gate_iso(start, 0)[:10]}/"
    http.get(
        f"{API}/markets/",
        json={"results": [{"mic": "XNYS", "todays_hours": hours_url}], "next": None},
    )
    today = {
        "is_open": market_open,
        "opens_at": _final_gate_iso(start, regular[0]),
        "closes_at": _final_gate_iso(start, regular[1]),
        "extended_opens_at": _final_gate_iso(start, extended[0]),
        "extended_closes_at": _final_gate_iso(start, extended[1]),
    }
    _final_gate_reply(http, "GET", hours_url, hours or today)


def _final_gate_deposit(
    http: HttpMock,
    gate_number: str,
    *,
    bank_links: Sequence[Mapping[str, object]] | FinalGateRefusal,
    deposit_reply: FinalGateDepositReply | None,
) -> list[str]:
    if isinstance(bank_links, FinalGateRefusal):
        _final_gate_reply(http, "GET", _FINAL_GATE_RELATIONSHIPS, bank_links)
        links: Sequence[Mapping[str, object]] = ()
    else:
        links = bank_links
        http.get(_FINAL_GATE_RELATIONSHIPS, json={"results": list(links), "next": None})
    record = {
        "id": FINAL_GATE_TRANSFER_ID,
        "state": FINAL_GATE_TRANSFER_STATE,
        "amount": "1.00",
        "direction": "deposit",
        "ach_relationship": FINAL_GATE_BANK_LINK["url"],
        "account": f"{API}/accounts/{gate_number}/",
        "account_id": gate_number,
    }
    if isinstance(deposit_reply, str):
        http.post(FINAL_GATE_TRANSFERS, body=deposit_reply, status=201)
    elif isinstance(deposit_reply, Mapping):
        _final_gate_reply(http, "POST", FINAL_GATE_TRANSFERS, {**record, **deposit_reply})
    else:
        _final_gate_reply(http, "POST", FINAL_GATE_TRANSFERS, deposit_reply or record)
    link_values = [str(link[key]) for link in links for key in ("id", "url") if link.get(key)]
    return [*link_values, FINAL_GATE_TRANSFER_ID, FINAL_GATE_TRANSFER_STATE]


def _final_gate_crypto(
    http: HttpMock,
    *,
    crypto_account: bool | FinalGateRefusal,
    crypto_quote: tuple[str | None, str | None] | FinalGateRefusal,
    crypto_pair: Mapping[str, object],
) -> list[str]:
    account = {"id": FINAL_GATE_CRYPTO_ACCOUNT_ID, "status": "active"}
    accounts = (
        crypto_account
        if isinstance(crypto_account, FinalGateRefusal)
        else {"results": [account] if crypto_account else [], "next": None}
    )
    _final_gate_reply(http, "GET", f"{_FINAL_GATE_NUMMUS}/accounts/", accounts)
    pair = {
        "id": FINAL_GATE_CRYPTO_PAIR_ID,
        "symbol": f"{FINAL_GATE_CRYPTO_PAIR}-USD",
        "asset_currency": {"code": FINAL_GATE_CRYPTO_PAIR},
        "min_order_price_increment": FINAL_GATE_CRYPTO_PRICE_INCREMENT,
        "min_order_quantity_increment": FINAL_GATE_CRYPTO_QUANTITY_STEP,
        "min_order_size": FINAL_GATE_CRYPTO_SMALLEST,
        **crypto_pair,
    }
    http.get(f"{_FINAL_GATE_NUMMUS}/currency_pairs/", json={"results": [pair], "next": None})
    quote_url = f"{API}/marketdata/forex/quotes/{FINAL_GATE_CRYPTO_PAIR_ID}/"
    planted = [FINAL_GATE_CRYPTO_ACCOUNT_ID, FINAL_GATE_CRYPTO_PAIR_ID, FINAL_GATE_CRYPTO_SMALLEST]
    if isinstance(crypto_quote, FinalGateRefusal):
        _final_gate_reply(http, "GET", quote_url, crypto_quote)
        return planted
    bid, ask = crypto_quote
    quote = {"id": FINAL_GATE_CRYPTO_PAIR_ID, "bid_price": bid, "ask_price": ask}
    http.get(quote_url, json=quote)
    return [*planted, *(value for value in (bid, ask) if value)]


def _final_gate_orders(
    http: HttpMock,
    answers_by_key: dict[str, object],
    *,
    answers: Mapping[str, FinalGateAnswer],
    rereads: Mapping[str, Sequence[Mapping[str, object]]],
    cancels: Mapping[str, FinalGateAnswer],
) -> dict[str, str]:
    order_ids: dict[str, str] = {}
    answers_by_key.clear()
    keys = (*FINAL_GATE_RESTING_KEYS, *FINAL_GATE_TRIP_KEYS, *FINAL_GATE_CRYPTO_KEYS)
    for index, key in enumerate(keys, 1):
        order_id = _final_gate_id("0d", index)
        order_ids[key] = order_id
        is_option = key in _FINAL_GATE_OPTION_KEYS
        filled_field = "processed_quantity" if is_option else "cumulative_quantity"
        if key in FINAL_GATE_CRYPTO_KEYS:
            orders_url = FINAL_GATE_CRYPTO_ORDERS
        else:
            orders_url = _FINAL_GATE_OPTION_ORDERS if is_option else _FINAL_GATE_ORDERS
        answer = answers.get(key, {})
        answers_by_key[key] = (
            {"id": order_id, "state": "queued", filled_field: "0", **answer}
            if isinstance(answer, Mapping)
            else answer
        )
        resting = key in FINAL_GATE_RESTING_KEYS or key == FINAL_GATE_CRYPTO_KEYS[0]
        if resting:
            default_reread = {"state": "cancelled", filled_field: "0"}
        else:
            filled = _FINAL_GATE_FILLED[key.rsplit(" ", 1)[0]]
            default_reread = {"state": "filled", filled_field: filled}
        for reread in rereads.get(key, [default_reread]):
            http.get(f"{orders_url}{order_id}/", json={"id": order_id, **reread})
        if resting:
            cancel = cancels.get(key, {})
            _final_gate_reply(http, "POST", f"{orders_url}{order_id}/cancel/", cancel)
    return order_ids


@pytest.fixture
def final_gate_scenario(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> FinalGateScenarioFactory:
    """Register the replies of a whole final-gate run on the suite mock, every value planted.

    The listing holds three accounts whose default isn't first, each with its own type,
    cash, day trades, position and lot; every symbol has its instrument and quote, both
    option contracts their instrument and market data, the market its hours by the fake
    clock's start, and every order its answer, its re-reads and its cancel. Each order POST
    is answered by the step its body names, so a test overrides one step's answer whatever
    the steps before it did; the request is still recorded in ``http.calls``. The linked-bank
    listing is ``bank_links``, empty by default, so a run skips the deposit unless a test
    lists a link; the deposit's answer is a record whose ``account_id`` is the gate account's
    number, unless ``deposit_reply`` replaces it. The login has no crypto account and the
    crypto pair's quote no bid or ask, so a run's #90 check skips with no screen, unless
    ``crypto_account`` or ``crypto_quote`` says otherwise; ``crypto_pair`` changes the pair's
    fields, and a crypto order's answers, re-reads and cancel are keyed by
    ``FINAL_GATE_CRYPTO_KEYS``.
    """
    answers_by_key: dict[str, object] = {}
    handle = http.handle

    def dispatch(request: httpx2.Request) -> httpx2.Response:
        request.read()
        url = str(request.url).split("?", 1)[0]
        order_urls = {_FINAL_GATE_ORDERS, _FINAL_GATE_OPTION_ORDERS, FINAL_GATE_CRYPTO_ORDERS}
        if request.method == "POST" and url in order_urls:
            body = cast("Mapping[str, Any]", json.loads(request.content))
            key = final_gate_order_key(url, body)
            _final_gate_reply(http, "POST", url, answers_by_key[key])
        return handle(request)

    monkeypatch.setattr(http, "handle", dispatch)

    def make(  # noqa: PLR0913 -- the factory's keywords
        *,
        accounts: Sequence[FinalGateAccount] = FINAL_GATE_ACCOUNTS,
        listing: FinalGateRefusal | None = None,
        day_trades: FinalGateRefusal | None = None,
        positions: Sequence[Mapping[str, object]] | None = None,
        lots: Sequence[Mapping[str, object]] | None = None,
        quotes: Mapping[str, tuple[str | None, str | None]] | None = None,
        ticks: Mapping[str, str | None] | None = None,
        options: Mapping[str, Mapping[str, object]] | None = None,
        option_quotes: Mapping[str, tuple[str | None, str | None]] | None = None,
        regular: tuple[int, int] = _FINAL_GATE_OPEN,
        extended: tuple[int, int] = _FINAL_GATE_EXTENDED,
        market_open: bool = True,
        hours: FinalGateRefusal | None = None,
        answers: Mapping[str, FinalGateAnswer] | None = None,
        rereads: Mapping[str, Sequence[Mapping[str, object]]] | None = None,
        cancels: Mapping[str, FinalGateAnswer] | None = None,
        bank_links: Sequence[Mapping[str, object]] | FinalGateRefusal = (),
        deposit_reply: FinalGateDepositReply | None = None,
        crypto_account: bool | FinalGateRefusal = False,
        crypto_quote: tuple[str | None, str | None] | FinalGateRefusal = (None, None),
        crypto_pair: Mapping[str, object] | None = None,
    ) -> FinalGateScenario:
        listed = tuple(accounts)
        symbol_quotes = {**_FINAL_GATE_QUOTES, **(quotes or {})}
        instrument_ids = {
            symbol: _final_gate_id("1d", index) for index, symbol in enumerate(symbol_quotes, 1)
        }
        planted = [
            *instrument_ids.values(),
            *_final_gate_accounts(
                http,
                listed,
                instrument_ids,
                listing=listing,
                day_trades=day_trades,
                positions=positions,
                lots=lots,
            ),
            *_final_gate_symbols(http, symbol_quotes, instrument_ids, ticks or {}),
            *_final_gate_options(http, options or {}, option_quotes or {}),
            *_FINAL_GATE_FILLED.values(),
        ]
        _final_gate_hours(
            http, regular=regular, extended=extended, market_open=market_open, hours=hours
        )
        order_ids = _final_gate_orders(
            http,
            answers_by_key,
            answers=answers or {},
            rereads=rereads or {},
            cancels=cancels or {},
        )
        gate_number = next((account.number for account in listed if account.is_default is True), "")
        planted += _final_gate_deposit(
            http, gate_number, bank_links=bank_links, deposit_reply=deposit_reply
        )
        planted += _final_gate_crypto(
            http,
            crypto_account=crypto_account,
            crypto_quote=crypto_quote,
            crypto_pair=crypto_pair or {},
        )
        arguments = RunArguments(
            stock=FINAL_GATE_STOCK,
            fractional_stock=FINAL_GATE_FRACTIONAL,
            option_id=FINAL_GATE_OPTION_ID,
            xsp_option_id=FINAL_GATE_XSP_ID,
            crypto_pair=FINAL_GATE_CRYPTO_PAIR,
        )
        planted += order_ids.values()
        return FinalGateScenario(arguments, listed, order_ids, instrument_ids, tuple(planted))

    return make
