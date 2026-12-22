"""The final gate's offline scaffolding: its collaborators and a whole run's planted replies.

``final_gate_setup`` builds the tool's collaborators on the suite mock, and
``final_gate_scenario`` plants a whole run's replies; the integration conftest imports both
so pytest finds them. The final-gate tests import the data, the builders, the run record
and the readers of what a run sent from here.
"""

import dataclasses
import datetime
import io
import json
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol, cast
from urllib.parse import parse_qsl

import httpx2
import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._banking._bank_reads.reads import UNIFIED_TRANSFERS_URL
from greenrobin_stocks._banking._internal_transfers.routine import (
    CREATE_URL,
    PRE_CREATE_URL,
    TRANSFER_ACCOUNTS_URL,
    VALIDATION_URL,
)
from tests.conftest import API, HttpMock
from tests.harness import FakeClock, build_client
from tests.integration.final_gate.confirmation import CONFIRMATION_CLOSE, CONFIRMATION_OPEN
from tests.integration.final_gate.gate import Gate
from tests.integration.final_gate.output import REASON_PREFIX, SCREEN_CLOSE, SCREEN_OPEN
from tests.integration.final_gate.run import RunArguments
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.spreads import HOLD_SECONDS
from tests.integration.final_gate.steps import POLL_SECONDS, GateSection
from tests.integration.final_gate.transfer_result import CHECK_HISTORY
from tests.sessions import support as session_support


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
    """Builds a ``FinalGateSetup`` whose input holds ``answers``, a terminal unless told not.

    ``confirm``, when given, is the confirmation screen's answer, put before ``answers``.
    ``session_dir``, when given, holds a stored session the client logs in from.
    """

    def __call__(
        self,
        answers: str = "",
        *,
        terminal: bool = True,
        confirm: str | None = None,
        session_dir: Path | None = None,
    ) -> FinalGateSetup:
        """Build the collaborators."""
        ...


STORED_SESSION_LIFETIME = 86400
"""The stored session's lifetime in seconds, issued at the fake clock's start: no renewal by age."""

FINAL_GATE_SESSION_DIR = "final-gate-session"
"""The directory under ``tmp_path`` where a client given no ``session_dir`` keeps its files."""


def _client_in(session_dir: Path) -> type[Client]:
    """``Client`` keeping its session file, and its key file by default, in ``session_dir``."""

    class LocalClient(Client):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(session_dir=session_dir, **kwargs)

    return LocalClient


def _stored_session_client(
    http: HttpMock,
    handler: Callable[[httpx2.Request], httpx2.Response],
    session_dir: Path,
    clock: FakeClock,
) -> Client:
    """A client logged in from a stored session in ``session_dir``, so its session hook renews."""
    client = build_client(_client_in(session_dir), handler=handler, logged_in=False, clock=clock)
    session_support.write_session_file(
        session_dir / "robinhood.session.json",
        session_support.saved_record(issued_at=clock.now(), expires_in=STORED_SESSION_LIFETIME),
    )
    session_support.accept_check(http)
    client.login()
    return client


@pytest.fixture
def final_gate_setup(http: HttpMock, tmp_path: Path) -> Iterator[FinalGateFactory]:
    """Build the tool's collaborators on the suite mock, every request through the gate.

    The client's handler is ``gate.guard(http.handle)``, so ``http`` records only what the
    gate let out. Without a ``session_dir`` the client is marked logged in with no session to
    renew and keeps its files in ``FINAL_GATE_SESSION_DIR`` under ``tmp_path``. Either way its
    key file is looked for in its own session directory, never in the owner's ``~/.tokens``.
    """
    clients: list[Client] = []

    def make(
        answers: str = "",
        *,
        terminal: bool = True,
        confirm: str | None = None,
        session_dir: Path | None = None,
    ) -> FinalGateSetup:
        typed = answers if confirm is None else f"{confirm}\n{answers}"
        stdin = TerminalInput(typed) if terminal else io.StringIO(typed)
        stdout = io.StringIO()
        gate = Gate(stdin, stdout)
        clock = FakeClock()
        guarded = gate.guard(http.handle)
        if session_dir is None:
            local = _client_in(tmp_path / FINAL_GATE_SESSION_DIR)
            client = build_client(local, handler=guarded, clock=clock)
        else:
            client = _stored_session_client(http, guarded, session_dir, clock)
        clients.append(client)
        return FinalGateSetup(gate, client, stdin, stdout, clock)

    yield make
    for client in clients:
        cast("httpx2.Client", client._state.http).close()


def non_gets(http: HttpMock) -> list[httpx2.Request]:
    """Every request ``http`` recorded other than a GET, in order."""
    return [call.request for call in http.calls if call.request.method != "GET"]


def screen_blocks(lines: Sequence[str]) -> list[list[str]]:
    """Every approval screen's inner lines in ``lines``, in order."""
    blocks: list[list[str]] = []
    current: list[str] | None = None
    for line in lines:
        if line == SCREEN_OPEN:
            current = []
        elif line == SCREEN_CLOSE:
            if current is not None:
                blocks.append(current)
            current = None
        elif current is not None:
            current.append(line)
    return blocks


@dataclass(frozen=True)
class FinalGateRun:
    """One offline run of the tool: its collaborators and exit code, its output read by line.

    Each test module subclasses it with the fields and lookups its own tests need.
    """

    setup: FinalGateSetup
    code: int

    @property
    def lines(self) -> list[str]:
        """Every line the run wrote."""
        return self.setup.stdout.getvalue().splitlines()

    @property
    def outside(self) -> list[str]:
        """Every line outside the approval screens and the confirmation screen."""
        kept: list[str] = []
        inside = False
        for line in self.lines:
            if line in {SCREEN_OPEN, CONFIRMATION_OPEN}:
                inside = True
            elif line in {SCREEN_CLOSE, CONFIRMATION_CLOSE}:
                inside = False
            elif not inside:
                kept.append(line)
        return kept

    @property
    def confirmation(self) -> list[str]:
        """The confirmation screen's inner lines; empty when the run showed none."""
        lines = self.lines
        if CONFIRMATION_OPEN not in lines:
            return []
        start = lines.index(CONFIRMATION_OPEN) + 1
        return lines[start : lines.index(CONFIRMATION_CLOSE, start)]

    @property
    def screens(self) -> list[list[str]]:
        """Every approval screen's inner lines, in order."""
        return screen_blocks(self.lines)

    def outcome(self, name: str) -> str | None:
        """The outcome on ``name``'s step line, or ``None`` without one."""
        found = [line for line in self.outside if line.startswith(f"{name}: ")]
        assert len(found) <= 1, found
        return found[0].removeprefix(f"{name}: ") if found else None

    def screened(self, name: str) -> bool:
        """Whether an approval screen showed ``name``'s order."""
        return f"step: {name}" in self.lines


_FINAL_GATE_ORDERS = f"{API}/orders/"
_FINAL_GATE_OPTION_ORDERS = f"{API}/options/orders/"
_FINAL_GATE_MARKET_DATA = f"{API}/marketdata/options/"
_FINAL_GATE_OPTION_SEARCH = f"{API}/options/instruments/"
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
        withdrawable: Its cash available for withdrawal, as sent.
        effective_option_level: Its options level in effect, as sent.
        deactivated: Its deactivated marker, as sent.
        cash_held_for_orders: Its cash held for open orders, as sent.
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
    withdrawable: str | None = "25.00"
    effective_option_level: str | None = None
    deactivated: bool | None = None
    cash_held_for_orders: str | None = "0.0000"


@dataclass(frozen=True)
class FinalGateRefusal:
    """An answer outside 200 to 299: a status and a body, JSON unless it is text."""

    status: int
    body: object


FinalGateAnswer = Mapping[str, object] | FinalGateRefusal | Exception
"""An order or cancel answer: fields over the default JSON, a refusal, or a raised error."""

FinalGateDepositReply = FinalGateAnswer | str
"""The deposit's answer: as ``FinalGateAnswer``, or text, a 201 whose raw body it is."""

FinalGateRecordRead = Mapping[str, object] | Sequence[Mapping[str, object]] | None
"""One read of the transfer history after the internal transfer's create: fields over the
transfer's record, several such for as many records with its id, in order, or ``None`` for no
record of it (``FinalGateScenarioFactory.__call__``'s ``internal_readback``)."""

FinalGateQuote = tuple[str | None, str | None] | FinalGateRefusal | None
"""A symbol's quote: its bid and ask, a refusal of its reads, or ``None`` for no quote
(``FinalGateScenarioFactory.__call__``'s ``quotes``)."""

FINAL_GATE_STOCK = "PENYX"
FINAL_GATE_FRACTIONAL = "FRACX"
FINAL_GATE_OPTION_ID = "0e000001-0000-4000-8000-0000000000e1"
FINAL_GATE_XSP_ID = "0e000002-0000-4000-8000-0000000000e2"
FINAL_GATE_XSP_SPREAD_ID = "0e000003-0000-4000-8000-0000000000e3"
FINAL_GATE_XSP_CHAIN_ID = "0e000004-0000-4000-8000-0000000000e4"
FINAL_GATE_XSP_EXPIRATION = "2026-01-16"
FINAL_GATE_XSP_STRIKE = "600"
FINAL_GATE_XSP_OTHER_IDS = tuple(
    f"2e{index:06x}-0000-4000-8000-{index:012x}" for index in range(1, 19)
)
"""The XSP options of the contract's expiration and type beside the two named, enough that
the market-data check's options cross one batch."""
FINAL_GATE_SPX_CHAIN_ID = "0e000005-0000-4000-8000-0000000000e5"
FINAL_GATE_SPXW_CHAIN_ID = "0e000006-0000-4000-8000-0000000000e6"
FINAL_GATE_SPX_EXPIRATION = "2026-01-16"
FINAL_GATE_SPX_IDS = (
    "5e000001-0000-4000-8000-0000000005e1",
    "5e000002-0000-4000-8000-0000000005e2",
)
"""SPX's two calls, at 5800 and 5805: the on-tick control buys the first and sells the
second."""
FINAL_GATE_SPXW_IDS = (
    "6e000001-0000-4000-8000-0000000006e1",
    "6e000002-0000-4000-8000-0000000006e2",
)
"""SPXW's two calls, at the same strikes, picked only when no SPX call is tradable."""
FINAL_GATE_SPX_QUOTES = (("0.30", "0.32"), ("0.10", "0.12"))
"""The SPX calls' bids and asks: the spread bids 0.18, so the price the control floors to every
tick is 0.09, on no five-cent tick and above it, and the control's 0.05. With each leg's quote
moved against the spread by its width, as the pick checks, it bids 0.14 and still prices off the
tick, at 0.07."""
FINAL_GATE_SPX_DEEP_IDS = (
    "5e000003-0000-4000-8000-0000000005e3",
    "5e000004-0000-4000-8000-0000000005e4",
)
"""SPX's two calls deep in the money, at 5700 and 5710: the spreads off the tick and at $3.05 buy
the first and sell the second."""
FINAL_GATE_SPXW_DEEP_IDS = (
    "6e000003-0000-4000-8000-0000000006e3",
    "6e000004-0000-4000-8000-0000000006e4",
)
"""SPXW's two calls at the same strikes, picked only when no SPX call is tradable."""
FINAL_GATE_SPX_DEEP_QUOTES = (("110.00", "110.20"), ("100.00", "100.20"))
"""The deep calls' bids and asks: the spread bids 9.80, and 9.40 with each leg's quote moved
against it by its width, so $3.10, the price $3.03 and $3.05 may be re-priced to, is under half
of either. Its price off and above every tick is over $1, so the control keeps the calls at
5800 and 5805."""

FINAL_GATE_ACCOUNTS: tuple[FinalGateAccount, ...] = (
    FinalGateAccount("5QR71113", "margin", False, "6702.19", "3.33", (2, 1), "OTHAX", "7.000000"),
    FinalGateAccount(
        "5QR42257",
        "margin",
        True,
        "4821.37",
        "12.04",
        (1, 0),
        "HELDX",
        effective_option_level="option_level_3",
    ),
    FinalGateAccount("5QR90364", "cash", None, "9154.62", "0.81", (0, 3), "OTHBX", "9.000000"),
)
"""The default listing: the default second, a margin account at options Level 3, each account
with its own records."""

FINAL_GATE_RESTING_KEYS = (
    "limit buy",
    "limit buy with trailing zeros",
    "limit sell",
    "stop-loss sell",
    "stop-limit buy",
    "trailing-stop sell",
    "extended-hours limit buy",
    "tax-lot limit sell",
    "equity option limit buy",
    "XSP buy limit",
)
FINAL_GATE_XSP_KEYS = (
    "XSP buy limit by contract",
    "XSP buy limit with quantity 1.0",
    "XSP stop-limit buy",
    "SPX debit spread on the tick",
    "SPX debit spread off the tick",
    "XSP debit spread",
    "SPX debit spread at $3.05",
)
"""The XSP part's orders after the buy limit by option id, in run order, each resting and
cancelled once placed: the later single-leg XSP orders, then the spreads."""
FINAL_GATE_SPREAD_KEYS = frozenset(
    {
        "XSP debit spread",
        "SPX debit spread on the tick",
        "SPX debit spread off the tick",
        "SPX debit spread at $3.05",
    }
)
"""The spread steps' keys, each placed order read through its hold before its cancel: the
off-tick one is also in ``FINAL_GATE_REFUSED_KEYS`` and places nothing."""
FINAL_GATE_REFUSED_KEYS = frozenset({"SPX debit spread off the tick"})
"""The spread steps the library refuses before sending, as the run expects: each places no order,
so no answer of its key is ever read."""
FINAL_GATE_HOLD_READS = HOLD_SECONDS // POLL_SECONDS
"""The re-reads of a resting spread's hold, before its cancel's own re-read."""
FINAL_GATE_TRIP_KEYS = (
    "penny round trip buy",
    "penny round trip sell",
    "fractional round trip buy",
    "fractional round trip sell",
)
FINAL_GATE_CRYPTO_KEYS = ("crypto limit buy", "crypto round trip buy", "crypto round trip sell")
_FINAL_GATE_OPTION_KEYS = {"equity option limit buy", "XSP buy limit", *FINAL_GATE_XSP_KEYS}
_FINAL_GATE_XSP_ORDER_KEYS = {"XSP buy limit", *FINAL_GATE_XSP_KEYS}
_FINAL_GATE_REPEATED_KEYS = {"XSP buy limit": "XSP buy limit by contract"}
"""The order whose body a later order repeats exactly, and the later order's key: a second
order request with that body is the later order's."""
FINAL_GATE_READ_OUTCOMES: Mapping[str, str] = {
    "option market data batches": "20 options in 2 market-data requests",
    "option finder by strike and type": "1 option, 0 off the strike or type",
    "index chain": "XSP chain, 2 expiration dates",
    "option orders account filter": (
        "blank: 6 orders of 3 accounts; "
        "two named: 4 orders of 2 accounts, 0 of other accounts; history: 2 orders"
    ),
}
"""What each read-only option check prints on the default scenario."""
_FINAL_GATE_FILLED = {
    "penny round trip": "1.00000000",
    "fractional round trip": "0.004709",
    "crypto round trip": "12.02",
}

_FINAL_GATE_QUOTES: dict[str, FinalGateQuote] = {
    FINAL_GATE_STOCK: ("0.4268", "0.4392"),
    FINAL_GATE_FRACTIONAL: ("212.11", "212.37"),
    "HELDX": ("38.46", "38.62"),
    "OTHAX": ("71.84", "71.96"),
    "OTHBX": ("17.26", "17.38"),
}
_FINAL_GATE_TICKS = {"above_tick": "0.01", "below_tick": "0.01", "cutoff_price": "3.00"}
"""XSP's tick schedule, a cent at every price, as read live."""
FINAL_GATE_XSP_MULTILEG = _FINAL_GATE_TICKS
"""The XSP chain's multi-leg tick schedule: its legs' cent at every price. Not read live."""
FINAL_GATE_SPX_TICKS = {"above_tick": "0.10", "below_tick": "0.05", "cutoff_price": "3.00"}
"""SPX's leg tick schedule, as read live."""
FINAL_GATE_SPX_MULTILEG = {"above_tick": "0.05", "below_tick": "0.05", "cutoff_price": "3.00"}
"""SPX's multi-leg tick schedule, five cents at every price, as read live."""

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
"""One usable bank link. Its ``account`` names a listed account, but nothing reads it: the link
record Robinhood sends names none, so the steps don't rely on it."""
FINAL_GATE_TRANSFER_ID = "0c000001-0000-4000-8000-0000000000c1"
FINAL_GATE_TRANSFER_STATE = "pending-qx3"
FINAL_GATE_WITHDRAWAL_ID = "0c000002-0000-4000-8000-0000000000c2"
FINAL_GATE_WITHDRAWAL_CREATED = "2023-11-01T15:00:00Z"
"""When the scenario's withdrawal record was made: before the fake clock's day."""
FINAL_GATE_ELSEWHERE_REFUSED = (
    "unconfirmed, UnexpectedResponseError, status 200, the reply can't be read as a BankTransfer "
    "(it names an account other than the one asked for); the transfer may have been made: read "
    f"the bank transfers before trying again; {CHECK_HISTORY}"
)
"""A bank transfer's line when the library refuses a record naming another account."""
FINAL_GATE_MAY_HAVE_BEEN_MADE = "the transfer may have been made"
"""The library's clause, in a transfer error's message, that ends with the ref_id sent."""


def with_ref_id(outcome: str, posted: httpx2.Request) -> str:
    """``outcome`` with the ref_id ``posted`` sent, where the library's message names it."""
    head = outcome.removesuffix(f"; {CHECK_HISTORY}")
    assert FINAL_GATE_MAY_HAVE_BEEN_MADE in head
    assert head != outcome
    ref_id = dict(parse_qsl(posted.content.decode()))["ref_id"]
    return f"{head}; its ref_id is {ref_id}; {CHECK_HISTORY}"


_FINAL_GATE_NUMMUS = "https://nummus.robinhood.com"
FINAL_GATE_CRYPTO_ORDERS = f"{_FINAL_GATE_NUMMUS}/orders/"
_FINAL_GATE_ORDER_URLS = frozenset(
    {_FINAL_GATE_ORDERS, _FINAL_GATE_OPTION_ORDERS, FINAL_GATE_CRYPTO_ORDERS}
)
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


FINAL_GATE_ORDER_IDS: Mapping[str, str] = {
    key: _final_gate_id("0d", index)
    for index, key in enumerate(
        (
            *FINAL_GATE_RESTING_KEYS,
            *FINAL_GATE_TRIP_KEYS,
            *FINAL_GATE_CRYPTO_KEYS,
            *FINAL_GATE_XSP_KEYS,
        ),
        1,
    )
}
"""The id each order of a scenario is answered with, by its key, as ``order_ids`` gives it."""


SCENARIO_SECTIONS = "the sections the scenario sets up"
"""Why a scenario's arguments choose their sections."""


@dataclass(frozen=True)
class FinalGateScenario:
    """What a scenario registered: the run's arguments, the ids it answers with, its plants.

    Attributes:
        arguments: The run's arguments: every role named, the default account, and the
            sections the scenario sets up. The stock orders, the option orders and the
            products always; the crypto section when a crypto account or quote is given;
            the transfers when a bank link is listed.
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
        named_account: str | None = None,
        listing: FinalGateRefusal | None = None,
        day_trades: FinalGateRefusal | None = None,
        positions: Sequence[Mapping[str, object]] | None = None,
        lots: Sequence[Mapping[str, object]] | None = None,
        quotes: Mapping[str, FinalGateQuote] | None = None,
        instruments: Mapping[str, Mapping[str, object] | None] | None = None,
        ticks: Mapping[str, str | None] | None = None,
        options: Mapping[str, Mapping[str, object]] | None = None,
        option_quotes: Mapping[str, tuple[str | None, str | None]] | None = None,
        option_deltas: Mapping[str, str] | None = None,
        xsp_multileg: Mapping[str, str] | None = FINAL_GATE_XSP_MULTILEG,
        regular: tuple[int, int] = _FINAL_GATE_OPEN,
        extended: tuple[int, int] = _FINAL_GATE_EXTENDED,
        market_open: bool = True,
        hours: FinalGateRefusal | None = None,
        answers: Mapping[str, FinalGateAnswer] | None = None,
        rereads: Mapping[str, Sequence[Mapping[str, object]]] | None = None,
        cancels: Mapping[str, FinalGateAnswer] | None = None,
        before_cancel: Mapping[str, Mapping[str, object]] | None = None,
        order_reads: Mapping[str, Sequence[Mapping[str, object]]] | None = None,
        bank_links: Sequence[Mapping[str, object]] | FinalGateRefusal = (),
        deposit_reply: FinalGateDepositReply | None = None,
        withdrawal_reply: FinalGateDepositReply | None = None,
        crypto_account: bool | FinalGateRefusal = False,
        crypto_quote: tuple[str | None, str | None] | FinalGateRefusal = (None, None),
        crypto_pair: Mapping[str, object] | None = None,
        transfers: Sequence[Mapping[str, object]] | FinalGateRefusal | None = None,
        unified_transfers: Sequence[Mapping[str, object]] | FinalGateRefusal | Exception = (),
        transfer_accounts: Sequence[Mapping[str, object]] | FinalGateRefusal | None = None,
        transfer_validation: FinalGateAnswer | None = None,
        pre_create_reply: FinalGateAnswer | None = None,
        create_reply: FinalGateAnswer | None = None,
        internal_readback: Sequence[FinalGateRecordRead]
        | FinalGateRefusal
        | Exception
        | None = None,
    ) -> FinalGateScenario:
        """Register the scenario.

        A crypto order's answers, re-reads and cancel are keyed by ``FINAL_GATE_CRYPTO_KEYS``.
        The keywords Args leaves out each set what they name.

        Args:
            named_account: The gate account's number, which the run is told with ``--account``,
                so the listing's default can be another account; the default when ``None``.
            quotes: A symbol's bid and ask, a refusal for its quote reads, or ``None``: its
                instrument is found once, then no more, so the run's lookup finds it and the
                quote read's own lookup raises ``UnknownSymbolError``.
            instruments: Fields over a symbol's instrument record (``tradable`` and
                ``active`` by default), or ``None``: its lookup finds no instrument.
            option_deltas: The delta of an option's market-data entry; null without one.
            xsp_multileg: The XSP chain's ``min_ticks_multileg``, or ``None``: the record has
                none.
            answers: An order step's answer, by its key.
            rereads: An order's re-reads, by its key. A resting order's come after its first
                re-read, which answers it open unless ``before_cancel`` says otherwise.
            before_cancel: The fields of a resting order's first re-read, the one before its
                cancel, by its key; a spread's reads through its hold too.
            order_reads: Every read of an order, by its key, in order, the last repeating; it
                replaces the reads ``rereads`` and ``before_cancel`` give. An option order's
                answer and reads carry the price its POST sent, unless they set ``price``.
            bank_links: The linked-bank listing; empty by default, so the deposit skips.
            deposit_reply: Replaces the deposit's answer, by default a record whose
                ``account_id`` is the listing's default account's number.
            withdrawal_reply: Replaces the withdrawal's answer, likewise.
            crypto_account: Whether the login has a crypto account, or a refusal of its read.
            crypto_quote: The crypto pair's bid and ask, or a refusal.
            crypto_pair: Fields that change the crypto pair's.
            transfers: The bank transfer listing, which the confirmation screen and the
                withdrawal's read-back read; by default the withdrawal's record, made before
                the fake clock's day.
            unified_transfers: The login's transfer history records (``get_unified_transfers``),
                or a refusal or a raised error at the read; empty by default.
            transfer_accounts: Replaces the accounts offered for transfers between accounts,
                by default each listed account as a brokerage account whose ``account_id`` is
                its number; or a refusal of the read.
            transfer_validation: Replaces the internal transfer's validation answer, by
                default ``isSuccess`` true.
            pre_create_reply: Replaces the internal transfer's pre-create answer, by default
                an empty action list.
            create_reply: Fields over the internal transfer's create answer, which by default
                gives the sent ``id`` as its ``transfer_id``; or a refusal or a raised error.
            internal_readback: The history's reads after create, in order, the last
                repeating, each a ``FinalGateRecordRead``; or a refusal or a raised error at
                every read. By default one record of the sent transfer, ``completed``, after
                ``unified_transfers``' records.
        """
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


def final_gate_order_keys(requests: Iterable[httpx2.Request]) -> list[str]:
    """Name each order request among ``requests``, in order, as the scenario answers it.

    As ``final_gate_order_key`` names it, except that the second request with the XSP buy
    limit's body is the XSP buy limit by contract's.
    """
    keys: list[str] = []
    for request in requests:
        url = str(request.url).split("?", 1)[0]
        if request.method == "POST" and url in _FINAL_GATE_ORDER_URLS:
            key = final_gate_order_key(url, json.loads(request.content))
            keys.append(_FINAL_GATE_REPEATED_KEYS.get(key, key) if key in keys else key)
    return keys


def placed(http: HttpMock, key: str) -> list[Mapping[str, Any]]:
    """The bodies of the order requests sent for ``key``'s order, named as the scenario does."""
    sent = [
        request
        for request in non_gets(http)
        if str(request.url).split("?", 1)[0] in _FINAL_GATE_ORDER_URLS
    ]
    return [
        cast("Mapping[str, Any]", json.loads(request.content))
        for request, named in zip(sent, final_gate_order_keys(sent), strict=True)
        if named == key
    ]


def cancelled_ids(http: HttpMock) -> list[str]:
    """The order id of each cancel sent, in order."""
    return [
        request.url.path.split("/")[-3]
        for request in non_gets(http)
        if request.url.path.endswith("/cancel/")
    ]


def with_gate(**changes: Any) -> tuple[FinalGateAccount, ...]:
    """The default listing with the gate account, its second, changed."""
    first, gate, last = FINAL_GATE_ACCOUNTS
    return (first, dataclasses.replace(gate, **changes), last)


FINAL_GATE_TRANSFER_ACCOUNTS: tuple[FinalGateAccount, ...] = (
    dataclasses.replace(FINAL_GATE_ACCOUNTS[0], is_default=True),
    dataclasses.replace(FINAL_GATE_ACCOUNTS[1], is_default=False),
    FINAL_GATE_ACCOUNTS[2],
)
"""The listing a run that sends the internal transfer uses: A0 is the default, which receives
it, and the gate account, A1, is named with ``--account``."""
FINAL_GATE_GATE_NUMBER = FINAL_GATE_ACCOUNTS[1].number


def with_transfer_gate(**changes: Any) -> tuple[FinalGateAccount, ...]:
    """The transfer listing with the gate account, its second, changed."""
    first, gate, last = FINAL_GATE_TRANSFER_ACCOUNTS
    return (first, dataclasses.replace(gate, **changes), last)


def refusal(field: str, status: int = 400) -> FinalGateRefusal:
    """A refusal whose body holds, under ``field``, the planted reason and the gate's number."""
    return FinalGateRefusal(
        status, {field: [f"{FINAL_GATE_REASON} for {FINAL_GATE_ACCOUNTS[1].number}"]}
    )


def masked_reason(field: str) -> str:
    """The reason line a :func:`refusal` under ``field`` prints, the account number masked."""
    return f"{REASON_PREFIX}{field}: {FINAL_GATE_REASON} for {{id}}"


def http_of(client: Client) -> httpx2.Client:
    """The client's own HTTP client, through which the gate sees each request."""
    return cast("httpx2.Client", client._state.http)


def _final_gate_crypto_key(body: Mapping[str, Any]) -> str:
    if body.get("side") == "sell":
        return "crypto round trip sell"
    return "crypto limit buy" if body.get("type") == "limit" else "crypto round trip buy"


def _final_gate_option_key(body: Mapping[str, Any]) -> str:
    legs = cast("list[Mapping[str, Any]]", body.get("legs") or [{}])
    if len(legs) > 1:
        options = " ".join(str(leg.get("option", "")) for leg in legs)
        price = Decimal(str(body.get("price")))
        on_tick = price % Decimal(FINAL_GATE_SPX_MULTILEG["below_tick"]) == 0
        if any(
            option_id in options
            for option_id in (*FINAL_GATE_SPX_DEEP_IDS, *FINAL_GATE_SPXW_DEEP_IDS)
        ):
            return "SPX debit spread at $3.05" if on_tick else "SPX debit spread off the tick"
        if not any(
            option_id in options for option_id in (*FINAL_GATE_SPX_IDS, *FINAL_GATE_SPXW_IDS)
        ):
            return "XSP debit spread"
        return "SPX debit spread on the tick" if on_tick else "SPX debit spread off the tick"
    option = str(legs[0].get("option", ""))
    if FINAL_GATE_XSP_ID not in option:
        return "equity option limit buy"
    if body.get("quantity") == "1.0":
        return "XSP buy limit with quantity 1.0"
    return "XSP stop-limit buy" if body.get("trigger") == "stop" else "XSP buy limit"


def _final_gate_padded(price: object) -> bool:
    """Whether a stock price is written with more places than its band takes."""
    written = str(price)
    band = 4 if Decimal(written) < 1 else 2
    return len(written.partition(".")[2]) > band


def _final_gate_stock_key(body: Mapping[str, Any]) -> str:
    if "tax_lots" in body:
        return "tax-lot limit sell"
    trip = (
        "fractional round trip"
        if body.get("symbol") == FINAL_GATE_FRACTIONAL
        else "penny round trip"
    )
    if body.get("side") == "buy":
        return _final_gate_stock_buy_key(body, trip)
    if body.get("trigger") == "stop":
        return "trailing-stop sell" if "trailing_peg" in body else "stop-loss sell"
    return "limit sell" if body.get("type") == "limit" else f"{trip} sell"


def _final_gate_stock_buy_key(body: Mapping[str, Any], trip: str) -> str:
    if body.get("market_hours") == "extended_hours":
        return "extended-hours limit buy"
    if body.get("trigger") == "stop":
        return "stop-limit buy"
    # A market buy carries the collar; a by-dollar buy, Robinhood's dollar-based order.
    if "preset_percent_limit" in body or "dollar_based_amount" in body:
        return f"{trip} buy"
    padded = _final_gate_padded(body.get("price"))
    return "limit buy with trailing zeros" if padded else "limit buy"


def _final_gate_iso(clock_now: float, offset: int) -> str:
    moment = datetime.datetime.fromtimestamp(clock_now + offset, datetime.UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _final_gate_default(listed: Sequence[FinalGateAccount]) -> str:
    """The number of the account the listing marks as default, or ``""``."""
    return next((account.number for account in listed if account.is_default is True), "")


def _final_gate_accounts(  # noqa: PLR0913 -- the account answers a scenario varies
    http: HttpMock,
    listed: Sequence[FinalGateAccount],
    instrument_ids: Mapping[str, str],
    *,
    named_account: str | None,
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
            "cash_available_for_withdrawal": account.withdrawable,
            "effective_option_level": account.effective_option_level,
            "deactivated": account.deactivated,
            "cash_held_for_orders": account.cash_held_for_orders,
        }
        for account in listed
    ]
    listing_answer = listing or {"results": entries, "next": None}
    _final_gate_reply(http, "GET", f"{API}/accounts/", listing_answer)
    gate_number = named_account or _final_gate_default(listed)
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
    quotes: Mapping[str, FinalGateQuote],
    instrument_ids: Mapping[str, str],
    ticks: Mapping[str, str | None],
    instruments: Mapping[str, Mapping[str, object] | None],
) -> list[str]:
    planted: list[str] = []
    for symbol, answer in quotes.items():
        instrument_id = instrument_ids[symbol]
        instrument_url = f"{API}/instruments/{instrument_id}/"
        fields = instruments.get(symbol, {})
        instrument = {
            "id": instrument_id,
            "url": instrument_url,
            "symbol": symbol,
            "min_tick_size": ticks.get(symbol),
            "tradability": "tradable",
            "state": "active",
            **(fields or {}),
        }
        found: dict[str, object] = {"results": [] if fields is None else [instrument]}
        http.get(f"{API}/instruments/", query={"symbols": symbol}, json=found)
        # Without a quote, the one-symbol lookup of the quote and order paths finds nothing.
        one: dict[str, object] = {"results": []} if answer is None else found
        http.get(f"{API}/instruments/", query={"symbol": symbol}, json=one)
        if answer is None:
            continue
        if isinstance(answer, FinalGateRefusal):
            _final_gate_reply(http, "GET", f"{API}/quotes/?symbols={symbol}", answer)
            _final_gate_reply(http, "GET", f"{API}/marketdata/quotes/{instrument_id}/", answer)
            continue
        bid, ask = answer
        quote = {
            "symbol": symbol,
            "bid_price": bid,
            "ask_price": ask,
            "last_trade_price": ask or bid or "1.00",
            "instrument_id": instrument_id,
            "instrument": instrument_url,
        }
        planted += [value for value in (bid, ask) if value]
        http.get(f"{API}/quotes/", query={"symbols": symbol}, json={"results": [quote]})
        http.get(f"{API}/marketdata/quotes/{instrument_id}/", json=quote)
    return planted


@dataclass(frozen=True)
class _FinalGateOptions:
    """A scenario's options: each one's quote by id, the index records a search answers from."""

    quotes: Mapping[str, tuple[str | None, str | None]]
    searchable: Sequence[Mapping[str, object]]
    planted: list[str]
    deltas: Mapping[str, str]


def _final_gate_options(
    http: HttpMock,
    options: Mapping[str, Mapping[str, object]],
    option_quotes: Mapping[str, tuple[str | None, str | None]],
    option_deltas: Mapping[str, str],
    xsp_multileg: Mapping[str, str] | None,
) -> _FinalGateOptions:
    others = FINAL_GATE_XSP_OTHER_IDS
    quotes = {
        FINAL_GATE_OPTION_ID: ("0.70", "0.84"),
        FINAL_GATE_XSP_ID: ("0.12", "0.19"),
        FINAL_GATE_XSP_SPREAD_ID: ("0.03", "0.05"),
        **dict.fromkeys(others, ("0.01", "0.02")),
        **dict(zip(FINAL_GATE_SPX_IDS, FINAL_GATE_SPX_QUOTES, strict=True)),
        **dict(zip(FINAL_GATE_SPXW_IDS, FINAL_GATE_SPX_QUOTES, strict=True)),
        **dict(zip(FINAL_GATE_SPX_DEEP_IDS, FINAL_GATE_SPX_DEEP_QUOTES, strict=True)),
        **dict(zip(FINAL_GATE_SPXW_DEEP_IDS, FINAL_GATE_SPX_DEEP_QUOTES, strict=True)),
        **option_quotes,
    }
    named = (
        (FINAL_GATE_OPTION_ID, FINAL_GATE_STOCK, None),
        (FINAL_GATE_XSP_ID, "XSP", FINAL_GATE_XSP_STRIKE),
        (FINAL_GATE_XSP_SPREAD_ID, "XSP", "605"),
    )
    listed = [
        *named,
        *((option_id, "XSP", str(610 + index)) for index, option_id in enumerate(others)),
    ]
    planted: list[str] = [FINAL_GATE_XSP_CHAIN_ID, *others]
    searchable: list[Mapping[str, object]] = []
    for option_id, chain, strike in listed:
        option_url = f"{API}/options/instruments/{option_id}/"
        instrument: dict[str, object] = {
            "id": option_id,
            "url": option_url,
            "chain_symbol": chain,
            "type": "call",
            "state": "active",
            "tradability": "tradable",
            "trade_value_multiplier": "100.0000",
            "min_ticks": _FINAL_GATE_TICKS,
        }
        if strike is not None:
            instrument |= {
                "chain_id": FINAL_GATE_XSP_CHAIN_ID,
                "expiration_date": FINAL_GATE_XSP_EXPIRATION,
                "strike_price": f"{strike}.0000",
            }
        instrument |= options.get(option_id, {})
        if chain == "XSP":
            searchable.append(instrument)
        http.get(option_url, json=instrument)
        if option_id in others:
            continue
        bid, ask = quotes[option_id]
        planted += [option_id, *(value for value in (bid, ask) if value)]
    chain_record = {
        "id": FINAL_GATE_XSP_CHAIN_ID,
        "symbol": "XSP",
        "expiration_dates": [FINAL_GATE_XSP_EXPIRATION, "2026-02-20"],
        "min_ticks_multileg": xsp_multileg,
    }
    index_record = {"symbol": "XSP", "tradable_chain_ids": [FINAL_GATE_XSP_CHAIN_ID]}
    http.get(
        f"{API}/indexes/", query={"symbol": "XSP"}, json={"results": [index_record], "next": None}
    )
    http.get(
        f"{API}/options/chains/",
        query={"ids": FINAL_GATE_XSP_CHAIN_ID},
        json={"results": [chain_record], "next": None},
    )
    planted += _final_gate_spx(http, options, quotes, searchable)
    return _FinalGateOptions(quotes, searchable, planted, option_deltas)


def _final_gate_spx(
    http: HttpMock,
    options: Mapping[str, Mapping[str, object]],
    quotes: Mapping[str, tuple[str | None, str | None]],
    searchable: list[Mapping[str, object]],
) -> list[str]:
    """Plant SPX's index record, its SPX and SPXW chains and their calls; the planted values."""
    planted: list[str] = [FINAL_GATE_SPX_CHAIN_ID, FINAL_GATE_SPXW_CHAIN_ID]
    chains = ((FINAL_GATE_SPX_CHAIN_ID, "SPX"), (FINAL_GATE_SPXW_CHAIN_ID, "SPXW"))
    series_ids = (
        (*FINAL_GATE_SPX_IDS, *FINAL_GATE_SPX_DEEP_IDS),
        (*FINAL_GATE_SPXW_IDS, *FINAL_GATE_SPXW_DEEP_IDS),
    )
    for (chain_id, series), ids in zip(chains, series_ids, strict=True):
        chain_record = {
            "id": chain_id,
            "symbol": series,
            "expiration_dates": [FINAL_GATE_SPX_EXPIRATION],
            "min_ticks_multileg": FINAL_GATE_SPX_MULTILEG,
        }
        http.get(
            f"{API}/options/chains/",
            query={"ids": chain_id},
            json={"results": [chain_record], "next": None},
        )
        for option_id, strike in zip(ids, ("5800", "5805", "5700", "5710"), strict=True):
            option_url = f"{API}/options/instruments/{option_id}/"
            instrument: dict[str, object] = {
                "id": option_id,
                "url": option_url,
                "chain_id": chain_id,
                "chain_symbol": series,
                "type": "call",
                "state": "active",
                "tradability": "tradable",
                "rhs_tradability": "tradable",
                "expiration_date": FINAL_GATE_SPX_EXPIRATION,
                "strike_price": f"{strike}.0000",
                "trade_value_multiplier": "100.0000",
                "min_ticks": FINAL_GATE_SPX_TICKS,
            } | dict(options.get(option_id, {}))
            searchable.append(instrument)
            http.get(option_url, json=instrument)
            planted += [option_id, *(value for value in quotes[option_id] if value)]
    index_record = {
        "symbol": "SPX",
        "tradable_chain_ids": [FINAL_GATE_SPX_CHAIN_ID, FINAL_GATE_SPXW_CHAIN_ID],
    }
    http.get(
        f"{API}/indexes/", query={"symbol": "SPX"}, json={"results": [index_record], "next": None}
    )
    return planted


def _final_gate_market_data(
    query: Mapping[str, str], known: _FinalGateOptions
) -> dict[str, object]:
    """Answer a market-data read: an entry for each instrument asked that has a quote."""
    quotes = known.quotes
    entries: list[dict[str, object]] = []
    for option_url in query.get("instruments", "").split(","):
        option_id = option_url.rstrip("/").rsplit("/", 1)[-1]
        if option_id in quotes:
            bid, ask = quotes[option_id]
            entries.append(
                {
                    "instrument": option_url,
                    "instrument_id": option_id,
                    "bid_price": bid,
                    "ask_price": ask,
                    "delta": known.deltas.get(option_id),
                }
            )
    return {"results": entries}


def _final_gate_search(
    query: Mapping[str, str], records: Sequence[Mapping[str, object]]
) -> dict[str, object]:
    """Answer an option search on an index chain: the records fitting every filter sent."""

    def fits(record: Mapping[str, object]) -> bool:
        strike = query.get("strike_price")
        return (
            query.get("chain_id") == record.get("chain_id")
            and query.get("state") == record.get("state")
            and query.get("expiration_dates", record.get("expiration_date"))
            == record.get("expiration_date")
            and query.get("type", record.get("type")) == record.get("type")
            and (strike is None or Decimal(strike) == Decimal(str(record.get("strike_price"))))
        )

    return {"results": [record for record in records if fits(record)], "next": None}


def _final_gate_option_orders(http: HttpMock, listed: Sequence[FinalGateAccount]) -> list[str]:
    """Answer the account-filter check's reads: two cancelled orders of each listed account.

    The blank filter answers every order, and the gate account's history its own two. Two
    accounts named, whichever listed account the run takes as the gate account and the first
    other one listed, answer only theirs.
    """
    records = [
        {"id": _final_gate_id("3d", index), "account_number": account.number, "state": "cancelled"}
        for index, account in enumerate((*listed, *listed), 1)
    ]
    url = f"{API}/options/orders/"
    http.get(url, query={"account_numbers": ""}, json={"results": records, "next": None})
    for gate in listed:
        other = next((account.number for account in listed if account != gate), "")
        named = [record for record in records if record["account_number"] in {gate.number, other}]
        http.get(
            url,
            query={"account_numbers": f"{gate.number},{other}"},
            json={"results": named, "next": None},
        )
    for gate in listed:
        own = [record for record in records if record["account_number"] == gate.number]
        http.get(url, query={"account_numbers": gate.number}, json={"results": own, "next": None})
    return [record["id"] for record in records]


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


def _final_gate_transfers(  # noqa: PLR0913 -- the transfer answers a scenario varies
    http: HttpMock,
    default_number: str,
    *,
    bank_links: Sequence[Mapping[str, object]] | FinalGateRefusal,
    deposit_reply: FinalGateDepositReply | None,
    withdrawal_reply: FinalGateDepositReply | None,
    transfers: Sequence[Mapping[str, object]] | FinalGateRefusal | None,
) -> tuple[dict[str, FinalGateDepositReply], list[str]]:
    """Register the bank reads; give each transfer direction's answer and the planted values.

    The transfers' records name the default account, ``default_number``, as Robinhood recorded
    every live bank transfer, whichever account it named.
    """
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
        "account": f"{API}/accounts/{default_number}/",
        "account_id": default_number,
    }
    withdrawn = {
        **record,
        "id": FINAL_GATE_WITHDRAWAL_ID,
        "direction": "withdraw",
        "created_at": FINAL_GATE_WITHDRAWAL_CREATED,
    }
    listed = [withdrawn] if transfers is None else transfers
    if isinstance(listed, FinalGateRefusal):
        _final_gate_reply(http, "GET", FINAL_GATE_TRANSFERS, listed)
    else:
        http.get(FINAL_GATE_TRANSFERS, json={"results": list(listed), "next": None})
    answers = {
        "deposit": _final_gate_transfer_answer(record, deposit_reply),
        "withdraw": _final_gate_transfer_answer(withdrawn, withdrawal_reply),
    }
    link_values = [str(link[key]) for link in links for key in ("id", "url") if link.get(key)]
    planted = [FINAL_GATE_TRANSFER_ID, FINAL_GATE_WITHDRAWAL_ID, FINAL_GATE_TRANSFER_STATE]
    return answers, [*link_values, *planted]


def _final_gate_transfer_answer(
    record: Mapping[str, object], reply: FinalGateDepositReply | None
) -> FinalGateDepositReply:
    if isinstance(reply, Mapping):
        return {**record, **reply}
    return record if reply is None else reply


def _final_gate_transfer_reply(http: HttpMock, answer: FinalGateDepositReply) -> None:
    if isinstance(answer, str):
        http.post(FINAL_GATE_TRANSFERS, body=answer, status=201)
    else:
        _final_gate_reply(http, "POST", FINAL_GATE_TRANSFERS, answer)


@dataclass(frozen=True)
class _FinalGateInternal:
    """The internal transfer's answers from create on: create's, then the history's."""

    history: Sequence[Mapping[str, object]]
    create_reply: FinalGateAnswer | None
    readback: Sequence[FinalGateRecordRead] | FinalGateRefusal | Exception | None


def _final_gate_internal(  # noqa: PLR0913 -- one answer per request of the transfer
    http: HttpMock,
    listed: Sequence[FinalGateAccount],
    *,
    unified_transfers: Sequence[Mapping[str, object]] | FinalGateRefusal | Exception,
    transfer_accounts: Sequence[Mapping[str, object]] | FinalGateRefusal | None,
    validation: FinalGateAnswer | None,
    pre_create: FinalGateAnswer | None,
    create_reply: FinalGateAnswer | None,
    readback: Sequence[FinalGateRecordRead] | FinalGateRefusal | Exception | None,
) -> _FinalGateInternal:
    """Plant the transfer history's first read and the internal transfer's answers up to
    pre-create; give what create and the reads after it answer."""
    history = (
        unified_transfers
        if isinstance(unified_transfers, FinalGateRefusal | Exception)
        else {"results": list(unified_transfers), "next": None}
    )
    _final_gate_reply(http, "GET", UNIFIED_TRANSFERS_URL, history)
    offered = (
        transfer_accounts
        if isinstance(transfer_accounts, FinalGateRefusal)
        else {
            "results": list(
                transfer_accounts
                if transfer_accounts is not None
                else [
                    {"account_number": account.number, "account_id": account.number, "type": "rhs"}
                    for account in listed
                ]
            ),
            "next": None,
        }
    )
    _final_gate_reply(http, "GET", TRANSFER_ACCOUNTS_URL, offered)
    _final_gate_reply(
        http, "GET", VALIDATION_URL, {"isSuccess": True} if validation is None else validation
    )
    _final_gate_reply(
        http,
        "POST",
        PRE_CREATE_URL,
        {"pre_transfer_actions": []} if pre_create is None else pre_create,
    )
    earlier = (
        () if isinstance(unified_transfers, FinalGateRefusal | Exception) else unified_transfers
    )
    return _FinalGateInternal(earlier, create_reply, readback)


def _final_gate_transfer_post(
    http: HttpMock,
    request: httpx2.Request,
    by_direction: Mapping[str, FinalGateDepositReply],
    internal: Sequence[_FinalGateInternal],
) -> None:
    """Answer a bank transfer's POST by its direction, and the internal transfer's create."""
    url = str(request.url).split("?", 1)[0]
    if request.method == "POST" and url == FINAL_GATE_TRANSFERS:
        direction = dict(parse_qsl(request.content.decode())).get("direction", "")
        _final_gate_transfer_reply(http, by_direction[direction])
    elif request.method == "POST" and url == CREATE_URL:
        _final_gate_created(http, request, internal[-1])


def _final_gate_created(
    http: HttpMock, request: httpx2.Request, internal: _FinalGateInternal
) -> None:
    """Answer create, and register the history's reads after it, holding the sent transfer."""
    sent = json.loads(request.content)
    answer = internal.create_reply
    reply = {"transfer_id": sent["id"], "post_transfer_action": None}
    if answer is None or isinstance(answer, Mapping):
        _final_gate_reply(http, "POST", CREATE_URL, {**reply, **(answer or {})})
    else:
        _final_gate_reply(http, "POST", CREATE_URL, answer)
    made = {
        "id": sent["id"],
        "transfer_type": "internal",
        "direction": "push",
        "state": "completed",
        "amount": "1.00",
        "originating_account_id": sent["source"]["id"],
        "receiving_account_id": sent["sink"]["id"],
        "created_at": _final_gate_iso(FakeClock().now(), 0),
    }
    readback: Sequence[FinalGateRecordRead] | FinalGateRefusal | Exception = (
        [{}] if internal.readback is None else internal.readback
    )
    if isinstance(readback, FinalGateRefusal | Exception):
        _final_gate_reply(http, "GET", UNIFIED_TRANSFERS_URL, readback)
        return
    for read in readback:
        found = [] if read is None else [read] if isinstance(read, Mapping) else list(read)
        records = [*internal.history, *({**made, **fields} for fields in found)]
        http.get(UNIFIED_TRANSFERS_URL, json={"results": records, "next": None})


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
        "quote_currency": {"code": "USD"},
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


def _final_gate_orders(  # noqa: PLR0913 -- the order answers a scenario varies
    http: HttpMock,
    answers_by_key: dict[str, object],
    option_reads: dict[str, list[Mapping[str, object]]],
    *,
    answers: Mapping[str, FinalGateAnswer],
    rereads: Mapping[str, Sequence[Mapping[str, object]]],
    cancels: Mapping[str, FinalGateAnswer],
    before_cancel: Mapping[str, Mapping[str, object]],
    order_reads: Mapping[str, Sequence[Mapping[str, object]]],
) -> dict[str, str]:
    """Plant each order's answer, reads and cancel; an option order's reads wait for its POST."""
    order_ids: dict[str, str] = {}
    answers_by_key.clear()
    option_reads.clear()
    for key, order_id in FINAL_GATE_ORDER_IDS.items():
        order_ids[key] = order_id
        is_option = key in _FINAL_GATE_OPTION_KEYS
        filled_field = "processed_quantity" if is_option else "cumulative_quantity"
        if key in FINAL_GATE_CRYPTO_KEYS:
            orders_url = FINAL_GATE_CRYPTO_ORDERS
        else:
            orders_url = _FINAL_GATE_OPTION_ORDERS if is_option else _FINAL_GATE_ORDERS
        # An XSP or spread order rests in the resting word; every other order reads queued.
        open_state = "confirmed" if key in _FINAL_GATE_XSP_ORDER_KEYS else "queued"
        answer = answers.get(key, {})
        answers_by_key[key] = (
            {"id": order_id, "state": open_state, filled_field: "0", **answer}
            if isinstance(answer, Mapping)
            else answer
        )
        resting = (
            key in FINAL_GATE_RESTING_KEYS
            or key in FINAL_GATE_XSP_KEYS
            or key == FINAL_GATE_CRYPTO_KEYS[0]
        )
        if resting:
            default_reread = {"state": "cancelled", filled_field: "0"}
        else:
            filled = _FINAL_GATE_FILLED[key.rsplit(" ", 1)[0]]
            default_reread = {"state": "filled", filled_field: filled}
        # A resting order is read once before its cancel, open unless ``before_cancel`` says;
        # a spread through its hold first.
        opened = {"state": open_state, filled_field: "0", **before_cancel.get(key, {})}
        before = FINAL_GATE_HOLD_READS + 1 if key in FINAL_GATE_SPREAD_KEYS else 1
        first = [opened] * before if resting else []
        reads = order_reads.get(key, [*first, *rereads.get(key, [default_reread])])
        if is_option:
            option_reads[key] = [{"id": order_id, **read} for read in reads]
        else:
            for read in reads:
                http.get(f"{orders_url}{order_id}/", json={"id": order_id, **read})
        if resting:
            cancel = cancels.get(key, {})
            _final_gate_reply(http, "POST", f"{orders_url}{order_id}/cancel/", cancel)
    return order_ids


def _final_gate_option_answer(
    http: HttpMock,
    request: httpx2.Request,
    answer: object,
    reads: Sequence[Mapping[str, object]],
) -> None:
    """Answer an option order's POST and plant its reads, each carrying the price sent.

    A field the answer or a read sets, ``price`` included, replaces the price sent.
    """
    sent = cast("Mapping[str, object]", json.loads(request.content)).get("price")
    url = str(request.url).split("?", 1)[0]
    priced: object = answer
    if isinstance(answer, Mapping):
        priced = {"price": sent, **cast("Mapping[str, object]", answer)}
    _final_gate_reply(http, "POST", url, priced)
    for read in reads:
        http.get(f"{url}{read['id']}/", json={"price": sent, **read})


@pytest.fixture
def final_gate_scenario(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch
) -> FinalGateScenarioFactory:
    """Register the replies of a whole final-gate run on the suite mock, every value planted.

    Every account, symbol, option contract and order has answers of its own, and the listing's
    default isn't its first account. Each order POST is answered by the step its body names, as
    ``final_gate_order_keys`` names it, so a test overrides one step's answer whatever the steps
    before it did; the request is still recorded in ``http.calls``. By default the deposit and
    the #90 check skip with no screen: no bank link is listed, and the login has no crypto
    account and the pair's quote no bid or ask.
    ``FinalGateScenarioFactory.__call__`` lists the keywords that override single answers.
    """
    answers_by_key: dict[str, object] = {}
    option_reads: dict[str, list[Mapping[str, object]]] = {}
    transfer_answers: dict[str, FinalGateDepositReply] = {}
    internal: list[_FinalGateInternal] = []
    posted: list[httpx2.Request] = []
    known: list[_FinalGateOptions] = []
    handle = http.handle

    def dispatch(request: httpx2.Request) -> httpx2.Response:
        request.read()
        url = str(request.url).split("?", 1)[0]
        query = dict(request.url.params)
        if request.method == "GET" and url == _FINAL_GATE_MARKET_DATA:
            http.get(url, query=query, json=_final_gate_market_data(query, known[-1]))
        elif request.method == "GET" and url == _FINAL_GATE_OPTION_SEARCH:
            http.get(url, query=query, json=_final_gate_search(query, known[-1].searchable))
        _final_gate_transfer_post(http, request, transfer_answers, internal)
        if request.method == "POST" and url in _FINAL_GATE_ORDER_URLS:
            posted.append(request)
            key = final_gate_order_keys(posted)[-1]
            if key in option_reads:
                _final_gate_option_answer(http, request, answers_by_key[key], option_reads[key])
            else:
                _final_gate_reply(http, "POST", url, answers_by_key[key])
        return handle(request)

    monkeypatch.setattr(http, "handle", dispatch)

    def make(  # noqa: PLR0913 -- the factory's keywords
        *,
        accounts: Sequence[FinalGateAccount] = FINAL_GATE_ACCOUNTS,
        named_account: str | None = None,
        listing: FinalGateRefusal | None = None,
        day_trades: FinalGateRefusal | None = None,
        positions: Sequence[Mapping[str, object]] | None = None,
        lots: Sequence[Mapping[str, object]] | None = None,
        quotes: Mapping[str, FinalGateQuote] | None = None,
        instruments: Mapping[str, Mapping[str, object] | None] | None = None,
        ticks: Mapping[str, str | None] | None = None,
        options: Mapping[str, Mapping[str, object]] | None = None,
        option_quotes: Mapping[str, tuple[str | None, str | None]] | None = None,
        option_deltas: Mapping[str, str] | None = None,
        xsp_multileg: Mapping[str, str] | None = FINAL_GATE_XSP_MULTILEG,
        regular: tuple[int, int] = _FINAL_GATE_OPEN,
        extended: tuple[int, int] = _FINAL_GATE_EXTENDED,
        market_open: bool = True,
        hours: FinalGateRefusal | None = None,
        answers: Mapping[str, FinalGateAnswer] | None = None,
        rereads: Mapping[str, Sequence[Mapping[str, object]]] | None = None,
        cancels: Mapping[str, FinalGateAnswer] | None = None,
        before_cancel: Mapping[str, Mapping[str, object]] | None = None,
        order_reads: Mapping[str, Sequence[Mapping[str, object]]] | None = None,
        bank_links: Sequence[Mapping[str, object]] | FinalGateRefusal = (),
        deposit_reply: FinalGateDepositReply | None = None,
        withdrawal_reply: FinalGateDepositReply | None = None,
        crypto_account: bool | FinalGateRefusal = False,
        crypto_quote: tuple[str | None, str | None] | FinalGateRefusal = (None, None),
        crypto_pair: Mapping[str, object] | None = None,
        transfers: Sequence[Mapping[str, object]] | FinalGateRefusal | None = None,
        unified_transfers: Sequence[Mapping[str, object]] | FinalGateRefusal | Exception = (),
        transfer_accounts: Sequence[Mapping[str, object]] | FinalGateRefusal | None = None,
        transfer_validation: FinalGateAnswer | None = None,
        pre_create_reply: FinalGateAnswer | None = None,
        create_reply: FinalGateAnswer | None = None,
        internal_readback: Sequence[FinalGateRecordRead]
        | FinalGateRefusal
        | Exception
        | None = None,
    ) -> FinalGateScenario:
        listed = tuple(accounts)
        posted.clear()
        known.append(
            _final_gate_options(
                http, options or {}, option_quotes or {}, option_deltas or {}, xsp_multileg
            )
        )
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
                named_account=named_account,
                listing=listing,
                day_trades=day_trades,
                positions=positions,
                lots=lots,
            ),
            *_final_gate_symbols(
                http, symbol_quotes, instrument_ids, ticks or {}, instruments or {}
            ),
            *known[-1].planted,
            *_final_gate_option_orders(http, listed),
            *_FINAL_GATE_FILLED.values(),
        ]
        _final_gate_hours(
            http, regular=regular, extended=extended, market_open=market_open, hours=hours
        )
        order_ids = _final_gate_orders(
            http,
            answers_by_key,
            option_reads,
            answers=answers or {},
            rereads=rereads or {},
            cancels=cancels or {},
            before_cancel=before_cancel or {},
            order_reads=order_reads or {},
        )
        answers_by_direction, transfer_planted = _final_gate_transfers(
            http,
            _final_gate_default(listed),
            bank_links=bank_links,
            deposit_reply=deposit_reply,
            withdrawal_reply=withdrawal_reply,
            transfers=transfers,
        )
        internal.append(
            _final_gate_internal(
                http,
                listed,
                unified_transfers=unified_transfers,
                transfer_accounts=transfer_accounts,
                validation=transfer_validation,
                pre_create=pre_create_reply,
                create_reply=create_reply,
                readback=internal_readback,
            )
        )
        transfer_answers.clear()
        transfer_answers.update(answers_by_direction)
        planted += transfer_planted
        planted += _final_gate_crypto(
            http,
            crypto_account=crypto_account,
            crypto_quote=crypto_quote,
            crypto_pair=crypto_pair or {},
        )
        sections = {GateSection.STOCK_ORDERS, GateSection.OPTION_ORDERS, GateSection.PRODUCTS}
        if crypto_account is not False or crypto_quote != (None, None):
            sections.add(GateSection.CRYPTO)
        if bank_links:
            sections.add(GateSection.TRANSFERS)
        arguments = RunArguments(
            stock=FINAL_GATE_STOCK,
            fractional_stock=FINAL_GATE_FRACTIONAL,
            option_id=FINAL_GATE_OPTION_ID,
            xsp_option_id=FINAL_GATE_XSP_ID,
            xsp_spread_option_id=FINAL_GATE_XSP_SPREAD_ID,
            crypto_pair=FINAL_GATE_CRYPTO_PAIR,
            account_number=named_account,
            selection=selecting(sections, SCENARIO_SECTIONS),
        )
        planted += order_ids.values()
        return FinalGateScenario(arguments, listed, order_ids, instrument_ids, tuple(planted))

    return make
