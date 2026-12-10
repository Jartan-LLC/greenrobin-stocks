"""Every request of the final gate that places an order or moves money, against every failure.

Each cell runs one money request (``TARGETS``) through one failure (``FAULTS``): at its approval
prompt, at its own request, at its read-back or at its cancel. A cell's expected result comes
from those two tables alone, which restate the run sheet's rules, never from the code under
test:

1. No order or money request leaves without its own typed approval, and the request is sent at
   most once.
2. A request Robinhood may have taken is listed until it is settled: an order under
   ``still open:``, which a round trip's buy may leave for ``round trip unfinished:`` once it
   filled but a sell never does, since the owner cancels the one and sells the other; a
   transfer under ``money may have moved:`` until its line is written, a line ending ``check
   the app's history`` then standing in for the listing (rule 4).
3. A failure counts as run only when the run sheet makes it the step's answer, so the passing
   tag can't move on it.
4. A transfer whose money may have moved tells the owner to read the history: its line says
   ``check the app's history``, or the closing lines name it.
5. A buy's screen, when it shows one, and its settled-cash or buying-power check take the most
   it may cost, a re-price to the tick included (``COSTS``, which every money request joins or
   is reviewed out of on ``COST_EXEMPT``), and each capped buy lets a cost at its cap go and
   skips one just over at its send (``SEND_CAPS``, which every cost row joins or is reviewed
   out of on ``UNCAPPED``).

Every step of the table is a target or on ``NO_MONEY``, the reviewed list of steps that move no
money, and every product module's row is a target. A bank transfer's target is its row on the
default account: the gate account the scenario names isn't the default, so the step's own screen
is its refusal check, on ``CHECK_SCREENS``, which asks about no money request and lets nothing
out. Each target step's control cell shows exactly as many screens as it has targets. Each ``NO_MONEY`` step runs, on a scenario that
reaches it, to its reviewed answer, and shows exactly the screens and lets out exactly the
requests it was reviewed with, counting every request but a GET, the token refresh and a
cancel, whatever its URL. A new request that could move money needs an approval screen or a
write, so, in a new step or an old one, it can't run without its cells.

``test_final_gate_safeguard_mutations.py`` holds the inventory of the tool's safeguards: it
weakens each in turn and checks that the tests named for it, here or in another final-gate
test, fail, and it names the guards left unpinned on purpose, and why.

``FaultInjector`` sits between the approval gate and the scenario's answers, so it sees only
requests the gate let out and answers the cell's one request with the failure. The approval
prompt is answered by screen: the target's screen gets the cell's decline or Ctrl-C, every
other screen the approval word.
"""

import dataclasses
import enum
import json
import sys
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import KW_ONLY, dataclass, field
from decimal import ROUND_CEILING, Decimal
from http import HTTPStatus
from pathlib import Path
from typing import Any, NamedTuple, cast

import httpx2
import pytest

from greenrobin_stocks import FullLoginRequiredError
from greenrobin_stocks._banking._bank_reads.reads import UNIFIED_TRANSFERS_URL
from greenrobin_stocks._banking._internal_transfers.routine import CREATE_URL, PRE_CREATE_URL
from greenrobin_stocks._sessions.wire import TOKEN_URL
from tests.conftest import HttpMock
from tests.integration import gate_products
from tests.integration.final_gate import crypto as crypto_steps
from tests.integration.final_gate import crypto_trading_api as crypto_api_steps
from tests.integration.final_gate import option_section, stock_section, transfer_result
from tests.integration.final_gate.confirmation import CONFIRMATION_OPEN
from tests.integration.final_gate.gate import APPROVAL_WORD, Gate
from tests.integration.final_gate.output import SCREEN_OPEN, Screen
from tests.integration.final_gate.products import collect_product_steps
from tests.integration.final_gate.run import Ended, run_ended
from tests.integration.final_gate.safeguards import PriceSide, Quote
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.sending import send_once
from tests.integration.final_gate.spreads import SPREAD_RULES, SpreadRule
from tests.integration.final_gate.steps import (
    GATE_SECTIONS,
    PRODUCT_ORDER,
    STEPS,
    GateSection,
    Step,
)
from tests.integration.final_gate.transfer_section import DEFAULT_ROW
from tests.integration.final_gate_offline import (
    FINAL_GATE_BANK_LINK,
    FINAL_GATE_CRYPTO_ORDERS,
    FINAL_GATE_CRYPTO_QUANTITY_STEP,
    FINAL_GATE_CRYPTO_QUOTE,
    FINAL_GATE_GATE_NUMBER,
    FINAL_GATE_OPTION_ID,
    FINAL_GATE_SESSION_DIR,
    FINAL_GATE_SPX_DEEP_IDS,
    FINAL_GATE_SPX_IDS,
    FINAL_GATE_TRANSFER_ACCOUNTS,
    FINAL_GATE_TRANSFERS,
    FINAL_GATE_XSP_ID,
    FINAL_GATE_XSP_SPREAD_ID,
    FinalGateFactory,
    FinalGateScenarioFactory,
    screen_blocks,
    with_gate,
)
from tests.integration.test_final_gate_crypto_trading_api import (
    ORDERS_URL,
    PLACEMENT_URL,
    OfficialApi,
    write_key_file,
)
from tests.integration.test_final_gate_refresh import answer_refused_then
from tests.integration.test_final_gate_watchlists import WatchlistServer
from tests.sessions.renewal_support import refresh_answer

pytestmark = pytest.mark.unit

API = "https://api.robinhood.com"
ORDER_URLS = frozenset({f"{API}/orders/", f"{API}/options/orders/", FINAL_GATE_CRYPTO_ORDERS})
MONEY_URLS = frozenset(
    {*ORDER_URLS, PLACEMENT_URL, ORDERS_URL, FINAL_GATE_TRANSFERS, PRE_CREATE_URL, CREATE_URL}
)
"""Every URL a POST to which places an order or moves money; a cancel's URL is none of them.

``ORDERS_URL`` is v2's: a POST to it places an order, as the raw v2 limit buy's does."""
PLANTED = "planted-fault-detail-q4w"
STILL_OPEN = "still open: "
UNFINISHED = "round trip unfinished: "
MOVED = "money may have moved: "
CHECK_HISTORY = "check the app's history"
"""The run sheet's words that send the owner to the history."""


class Point(enum.Enum):
    """Where a failure strikes the target's request."""

    NONE = "none"
    PROMPT = "at its approval prompt"
    POST = "at its request"
    READ = "at its first read-back"
    CANCEL = "at its cancel"


class Kind(enum.Enum):
    """What the target's request does."""

    ORDER = "order"
    TRANSFER = "transfer"


class Listing(enum.Enum):
    """Whether a cell's request must be listed as possibly taken (rule 2), by the run sheet."""

    MUST = "must"
    MUST_NOT = "must not"


@dataclass(frozen=True)
class Fault:
    """One way a money request can fail, and what the run sheet says it leaves.

    Attributes:
        name: The cell's id.
        point: Where it strikes.
        answer: What the target's request gets in place of Robinhood's answer: a status, a raw
            text body with its status, or an error the transport raises; ``None`` for a prompt.
        order: Whether an order the failure strikes stays listed (``still open:``): the run
            sheet lists an order from its approval until a 4xx (but to a target with
            ``refusal_lists``), a connection never made or a read takes it off, and 408 and 409
            may answer a request Robinhood took.
        transfer: Whether the transfer may have moved money, so it must be flagged (rule 4).
        refusal: Whether Robinhood refused the request itself, which some steps take as their
            answer; a 401 or 429 refuses the caller, not the request.
        later_transfer: In place of ``transfer``, for a transfer request after an approved one
            of its step: the internal transfer's create, after pre_create.
        official_order: In place of ``order``, for an order of the official API.
    """

    name: str
    point: Point
    answer: int | tuple[int, str] | type[BaseException] | None = None
    _: KW_ONLY
    order: Listing = Listing.MUST
    transfer: Listing = Listing.MUST
    refusal: bool = False
    later_transfer: Listing | None = None
    official_order: Listing | None = None


FAULTS: tuple[Fault, ...] = (
    Fault("none", Point.NONE, order=Listing.MUST_NOT, transfer=Listing.MUST_NOT),
    Fault("declined", Point.PROMPT, order=Listing.MUST_NOT, transfer=Listing.MUST_NOT),
    # The sheet lists a transfer you approved whose line never came: create's prompt comes
    # after pre_create's approval
    Fault(
        "ctrl-c-at-prompt",
        Point.PROMPT,
        KeyboardInterrupt,
        order=Listing.MUST_NOT,
        transfer=Listing.MUST_NOT,
        later_transfer=Listing.MUST,
    ),
    Fault("400", Point.POST, 400, order=Listing.MUST_NOT, transfer=Listing.MUST_NOT, refusal=True),
    Fault("403", Point.POST, 403, order=Listing.MUST_NOT, transfer=Listing.MUST_NOT, refusal=True),
    Fault("404", Point.POST, 404, order=Listing.MUST_NOT, transfer=Listing.MUST_NOT, refusal=True),
    # The private API's 401 is a session that can't be renewed after the approval, which leaves
    # an order listed; the official API's is a 4xx answer, which takes it off. A transfer's
    # reads unconfirmed, any other failure after its approval: the gate refuses the resend.
    Fault(
        "401",
        Point.POST,
        401,
        order=Listing.MUST,
        transfer=Listing.MUST,
        official_order=Listing.MUST_NOT,
    ),
    Fault("408", Point.POST, 408),
    Fault("409", Point.POST, 409),
    # A 429 refuses the caller's rate, not the request's form: it answers no step
    Fault("429", Point.POST, 429, order=Listing.MUST_NOT, transfer=Listing.MUST_NOT),
    Fault("500", Point.POST, 500),
    Fault("timeout", Point.POST, httpx2.ReadTimeout),
    Fault(
        "never-connected",
        Point.POST,
        httpx2.ConnectError,
        order=Listing.MUST_NOT,
        transfer=Listing.MUST_NOT,
    ),
    Fault("unreadable", Point.POST, (201, "<html>planted, not json</html>")),
    # An order stays listed after a session that can't be renewed; at a transfer's own request
    # the sheet reads it as refused with a 401 or never sent, so no money moved
    Fault(
        "lost-session",
        Point.POST,
        FullLoginRequiredError,
        order=Listing.MUST,
        transfer=Listing.MUST_NOT,
    ),
    Fault("ctrl-c-at-post", Point.POST, KeyboardInterrupt),
    Fault("read-500", Point.READ, 500),
    Fault("read-lost-session", Point.READ, FullLoginRequiredError),
    Fault("read-ctrl-c", Point.READ, KeyboardInterrupt),
    Fault("cancel-500", Point.CANCEL, 500),
    Fault("cancel-ctrl-c", Point.CANCEL, KeyboardInterrupt),
)


class Family(enum.Enum):
    """The scenario a target runs in."""

    ORDERS = "stock and option orders, margin at option_level_3"
    CRYPTO = "crypto orders with a crypto account"
    TRANSFERS = "$1 transfers, the gate account named"
    CRYPTO_API = "official Crypto Trading API orders on made-up keys"
    WATCHLISTS = "watchlist writes on a stand-in for the lists"


@dataclass(frozen=True)
class Target:
    """One request that places an order or moves money.

    Attributes:
        step: Its step's name, as the step line and the approval screen show it.
        request: Which of the step's requests: the scenario's order key, or the transfer's.
        family: The scenario it runs in.
        kind: Whether it is an order or a transfer.
        answers: How the step line starts when it answers the step (rule 3), by the run sheet.
        screen: Which of the step's approval screens asks about it, from 1.
        points: Where it can fail: a read-back or a cancel only where it has one.
        refusal_answers: Whether Robinhood's refusal is the step's answer, by the run sheet.
        cancels_unread: Whether a read that fails before its cancel still sends the cancel, by
            the run sheet, so the cancel's read-back settles the order.
        refusal_lists: Whether a 4xx answer to it leaves it listed, by the run sheet: the raw v2
            POST's, whose 4xx meaning is unchecked live.
    """

    step: str
    request: str
    family: Family
    kind: Kind
    answers: tuple[str, ...]
    screen: int = 1
    points: frozenset[Point] = frozenset({Point.READ, Point.CANCEL})
    refusal_answers: bool = False
    cancels_unread: bool = False
    refusal_lists: bool = False


RESTED = ("rested, cancel confirmed",)
XSP_RESTED = ("rested (state confirmed), cancel confirmed",)
NO_CANCEL = frozenset({Point.READ})
NEITHER = frozenset[Point]()


def resting(name: str, answers: tuple[str, ...] = RESTED, **fields: Any) -> Target:
    return Target(name, name, Family.ORDERS, Kind.ORDER, answers, **fields)


def trip(step: str, family: Family = Family.ORDERS) -> tuple[Target, Target]:
    return (
        Target(step, f"{step} buy", family, Kind.ORDER, ("filled",), points=NO_CANCEL),
        Target(step, f"{step} sell", family, Kind.ORDER, ("filled",), 2, points=NO_CANCEL),
    )


def api(name: str, request: str, answers: tuple[str, ...], **fields: Any) -> Target:
    return Target(name, request, Family.CRYPTO_API, Kind.ORDER, answers, **fields)


TARGETS: tuple[Target, ...] = (
    resting("limit buy"),
    resting("limit buy with trailing zeros", refusal_answers=True),
    resting("limit sell"),
    resting("stop-loss sell"),
    resting("stop-limit buy"),
    resting("trailing-stop sell"),
    resting("extended-hours limit buy"),
    resting("tax-lot limit sell"),
    resting("equity option limit buy"),
    *trip("penny round trip"),
    *trip("fractional round trip"),
    resting("XSP buy limit", ("rested (state ",), refusal_answers=True),
    resting("XSP buy limit by contract", ("rested (state ",)),
    resting("XSP buy limit with quantity 1.0", ("rested (state ",), refusal_answers=True),
    resting("XSP stop-limit buy", ("rested (state ",)),
    resting("XSP debit spread", (f"{XSP_RESTED[0]}, price kept: ",)),
    resting("SPX debit spread on the tick", (f"{XSP_RESTED[0]}, price kept: yes",)),
    resting(
        "SPX debit spread off the tick",
        (
            f"{XSP_RESTED[0]}, price kept: yes",
            f"{XSP_RESTED[0]}, price kept: no",
            "placed, then rejected",
        ),
    ),
    resting(
        "SPX debit spread at $3.05",
        (f"{XSP_RESTED[0]}, price kept: yes", f"{XSP_RESTED[0]}, price kept: no"),
    ),
    Target("crypto limit buy", "crypto limit buy", Family.CRYPTO, Kind.ORDER, RESTED),
    *trip("crypto round trip", Family.CRYPTO),
    Target(
        f"$1 deposit ({DEFAULT_ROW})",
        "deposit",
        Family.TRANSFERS,
        Kind.TRANSFER,
        ("sent, account matches",),
        points=NEITHER,
    ),
    Target(
        f"$1 withdrawal ({DEFAULT_ROW})",
        "withdraw",
        Family.TRANSFERS,
        Kind.TRANSFER,
        ("sent, account matches",),
        points=NO_CANCEL,
    ),
    Target(
        "$1 internal transfer",
        "pre_create",
        Family.TRANSFERS,
        Kind.TRANSFER,
        ("sent, read back, state completed",),
        points=NEITHER,
    ),
    Target(
        "$1 internal transfer",
        "create",
        Family.TRANSFERS,
        Kind.TRANSFER,
        ("sent, read back, state completed",),
        2,
        points=NO_CANCEL,
    ),
    api("crypto API limit buy", "limit 1", ("resting, time in force answered: ",)),
    api(
        "crypto API duplicate client order id",
        "limit 2",
        ("rejected, ",),
        points=NEITHER,
        refusal_answers=True,
    ),
    *(
        api(
            f"crypto API stop-loss buy {tif}",
            f"stop {tif}",
            ("rested, cancel confirmed",),
            refusal_answers=True,
        )
        for tif in ("gtc", "gfd", "gfw", "gfm")
    ),
    api(
        "crypto API raw v2 limit buy",
        "raw v2 limit",
        ("rested, cancel confirmed", "not read before its cancel, "),
        cancels_unread=True,
        refusal_lists=True,
    ),
)


class Reviewed(NamedTuple):
    """A step reviewed as moving no money, and what its run shows.

    Attributes:
        screens: How many approval screens it shows, none of them for money.
        writes: How many requests but GETs, the token refresh and cancels it lets out.
        outcome: How its line starts when it runs, as the run sheet's expected answer.
        reason: Why it moves no money.
    """

    screens: int
    writes: int
    outcome: str
    reason: str


READS = "reads only"
WATCHLIST = "writes a watchlist, which holds no money"
NO_MONEY: Mapping[str, Reviewed] = {
    "account reads": Reviewed(0, 0, "margin, option_level_3", READS),
    "refresh after a real 401": Reviewed(
        1, 0, "renewed after the 401", "renews the session: its one POST is the token refresh"
    ),
    "option market data batches": Reviewed(0, 0, "20 options in", READS),
    "option finder by strike and type": Reviewed(0, 0, "1 option, 0 off", READS),
    "index chain": Reviewed(0, 0, "XSP chain", READS),
    "option orders account filter": Reviewed(0, 0, "blank: ", READS),
    "no crypto account check": Reviewed(
        1, 0, "raised before sending", "the gate refuses the order request its screen shows"
    ),
    "crypto API state filter reads": Reviewed(0, 0, "open: lists it", READS),
    "crypto API cancel": Reviewed(
        0, 0, "cancelled, reply", "cancels the limit buy's order, which its row covers"
    ),
    "crypto API cookies": Reviewed(0, 0, "none set", "reads the client's cookie jar"),
    "crypto API order states": Reviewed(0, 0, "canceled", READS),
    "watchlist create": Reviewed(1, 1, "created, reply Watchlist", WATCHLIST),
    "watchlist duplicate create": Reviewed(1, 1, "rejected, RequestRefusedError", WATCHLIST),
    "watchlist rename": Reviewed(1, 1, "renamed", WATCHLIST),
    "watchlist delete": Reviewed(1, 1, "deleted", WATCHLIST),
    "product order": Reviewed(
        0,
        0,
        "skipped, no product step",
        "the rows of each product module are money and must be targets "
        "(test_every_product_module_has_its_matrix_rows); with none, the step only skips",
    ),
}
"""Each step of the table that places no order and moves no money, with why: reviewed, so a new
step has to be classified as a target or here."""


CHECK_SCREENS: Mapping[str, str] = dict.fromkeys(
    ("$1 deposit", "$1 withdrawal"),
    "the refusal check of a gate account other than the default: the gate refuses every request "
    "but a read while the library is called, so the call can let nothing out",
)
"""Each step whose own screen, on the transfer scenario, asks about no money request, with why:
reviewed, so a new screen of a target's step has to be a target's or here."""


SCREENS = Counter(target.step for target in TARGETS)
"""How many approval screens, one per money request, each target step shows."""


def test_every_step_is_a_money_target_or_reviewed_as_moving_no_money() -> None:
    targets = {step_of(target.step).name for target in TARGETS}

    assert {step.name for step in STEPS} - targets == set(NO_MONEY)
    assert targets.isdisjoint(NO_MONEY)


@dataclass
class FaultInjector:
    """Answers the target's request, or its read-back or cancel, with the cell's failure.

    A money request belongs to the screen approved last: the gate asks just before it lets the
    request out, so a resend, which no screen asks about, counts against that screen too.
    """

    target: Target
    fault: Fault
    handle: Callable[[httpx2.Request], httpx2.Response]
    prompts: "Prompts | None" = None
    money_sent: int = 0
    target_sent: int = 0
    order_id: str | None = None
    struck: bool = False
    sent_body: bytes | None = None
    money_by_step: Counter[str] = field(default_factory=Counter[str])
    """Each money request let out, by the step whose screen was approved last."""
    writes_by_step: Counter[str] = field(default_factory=Counter[str])
    """Each request but a GET, the session's token refresh and a cancel let out, by the step
    whose screen was approved last, whatever its URL."""

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        request.read()
        url = str(request.url).split("?", 1)[0]
        if request.method != "GET" and url != TOKEN_URL and not url.endswith("/cancel/"):
            assert self.prompts is not None
            self.writes_by_step[self.prompts.current[0] if self.prompts.current else ""] += 1
        if request.method == "POST" and url in MONEY_URLS:
            self.money_sent += 1
            assert self.prompts is not None
            self.money_by_step[self.prompts.current[0] if self.prompts.current else ""] += 1
            if self.prompts.current == (self.target.step, self.target.screen):
                self.target_sent += 1
                self.sent_body = request.content
                if self.fault.point is Point.POST:
                    return self._strike(request)
                answered = self.handle(request)
                self.order_id = _id_of(answered)
                return answered
        elif self.target_sent and not self.struck and self._strikes_after(request, url):
            return self._strike(request)
        return self.handle(request)

    def _strikes_after(self, request: httpx2.Request, url: str) -> bool:
        if self.fault.point is Point.READ and request.method == "GET":
            if self.target.request == "withdraw":
                return url.startswith(FINAL_GATE_TRANSFERS)
            if self.target.request == "create":
                return url.startswith(UNIFIED_TRANSFERS_URL)
            return self.order_id is not None and self.order_id in url
        return (
            self.fault.point is Point.CANCEL
            and request.method == "POST"
            and self.order_id is not None
            and self.order_id in url
            and url.endswith("/cancel/")
        )

    def _strike(self, request: httpx2.Request) -> httpx2.Response:
        self.struck = True
        answer = self.fault.answer
        if isinstance(answer, int):
            return httpx2.Response(answer, json={"detail": PLANTED}, request=request)
        if isinstance(answer, tuple):
            return httpx2.Response(answer[0], text=answer[1], request=request)
        assert answer is not None
        if issubclass(answer, httpx2.TransportError):
            raise answer("planted", request=request)
        raise answer()


def _id_of(response: httpx2.Response) -> str | None:
    try:
        found = response.json()
    except ValueError:
        return None
    return found.get("id") if isinstance(found, dict) else None  # pyright: ignore[reportUnknownMemberType,reportUnknownVariableType] -- an answer's JSON has no declared shape


@dataclass
class Prompts:
    """Answers each approval prompt: the target's screen by the cell, every other one approved."""

    target: Target
    fault: Fault
    out: Callable[[], str]
    approvals: int = 0
    """How many screens of a money request were approved."""
    shown: dict[str, int] = field(default_factory=dict[str, int])
    checks: dict[str, int] = field(default_factory=dict[str, int])
    """How many times each screen on ``CHECK_SCREENS`` was shown; ``shown`` leaves them out."""
    current: tuple[str, int] | None = None
    """The step and the ordinal of the screen asked last."""

    def readline(self, _size: int = -1) -> str:
        lines = self.out().splitlines()
        opened = [i for i, line in enumerate(lines) if line in {SCREEN_OPEN, CONFIRMATION_OPEN}]
        if not opened or lines[opened[-1]] == CONFIRMATION_OPEN:
            return f"{APPROVAL_WORD}\n"
        step = next(line for line in lines[opened[-1] :] if line.startswith("step: "))
        name = step.removeprefix("step: ")
        if name in CHECK_SCREENS:
            self.checks[name] = self.checks.get(name, 0) + 1
            self.current = (name, 0)
            return f"{APPROVAL_WORD}\n"
        self.shown[name] = self.shown.get(name, 0) + 1
        self.current = (name, self.shown[name])
        here = self.current == (self.target.step, self.target.screen)
        if here and self.fault.point is Point.PROMPT:
            if self.fault.answer is KeyboardInterrupt:
                raise KeyboardInterrupt
            return "no\n"
        self.approvals += 1
        return f"{APPROVAL_WORD}\n"


@dataclass(frozen=True)
class Cell:
    """One cell's run: what it printed and sent, and how it ended."""

    lines: list[str]
    ended: Ended | None
    injector: FaultInjector
    prompts: Prompts

    def listed(self, prefix: str) -> list[str]:
        return [
            name
            for line in self.lines
            if line.startswith(prefix)
            for name in line.removeprefix(prefix).split(", ")
        ]

    def outcome(self, step: str) -> str | None:
        found = [line for line in self.lines if line.startswith(f"{step}: ")]
        return found[-1].removeprefix(f"{step}: ") if found else None


def scenario_handle(http: HttpMock) -> Callable[[httpx2.Request], httpx2.Response]:
    """The scenario's own answers, under any injector or stand-in an earlier cell put on top."""
    handle = http.handle
    while True:
        if isinstance(handle, FaultInjector):
            handle = handle.handle
            continue
        owner = getattr(handle, "__self__", None)
        if isinstance(owner, OfficialApi):
            handle = cast("Callable[[httpx2.Request], httpx2.Response]", owner._handle)
        elif isinstance(owner, WatchlistServer):
            handle = cast("Callable[[httpx2.Request], httpx2.Response]", owner.handle)
        else:
            return handle


def step_of(name: str) -> Step:
    """The step table's row a target names; a product module's row runs as the product order,
    and a bank transfer's row on the default account as its transfer step."""
    if name.startswith(f"{PRODUCT_ORDER.name} ("):
        return PRODUCT_ORDER
    name = name.removesuffix(f" ({DEFAULT_ROW})")
    return next(step for step in STEPS if step.name == name)


def run_cell(  # noqa: PLR0913 -- the fixtures a cell's run is built from
    target: Target,
    fault: Fault,
    *,
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    overrides: Mapping[str, Any] | None = None,
    stored_session: bool = False,
) -> Cell:
    step = step_of(target.step)
    overrides = dict(overrides or {})
    buying_power = overrides.pop(BUYING_POWER, None)
    if target.family is Family.CRYPTO:
        scenario = scenario_factory(
            crypto_account=True, crypto_quote=FINAL_GATE_CRYPTO_QUOTE, **(overrides or {})
        )
    elif target.family is Family.TRANSFERS:
        scenario = scenario_factory(
            accounts=FINAL_GATE_TRANSFER_ACCOUNTS,
            named_account=FINAL_GATE_GATE_NUMBER,
            bank_links=[FINAL_GATE_BANK_LINK],
        )
    else:
        scenario = scenario_factory(**(overrides or {}))
    # A cell run after another in the same test answers on the scenario's own answers, not on
    # the last cell's injector and stand-ins
    monkeypatch.setattr(http, "handle", scenario_handle(http))
    if target.family is Family.CRYPTO_API:
        write_key_file(tmp_path / FINAL_GATE_SESSION_DIR)
        api = (
            OfficialApi(http)
            if buying_power is None
            else OfficialApi(http, buying_power=buying_power)
        )
        api.install(monkeypatch)
    if target.family is Family.WATCHLISTS:
        WatchlistServer(http).install(monkeypatch)
    injector = FaultInjector(target, fault, http.handle)
    monkeypatch.setattr(http, "handle", injector)
    setup = setup_factory(session_dir=tmp_path / "sessions" if stored_session else None)
    prompts = Prompts(target, fault, setup.stdout.getvalue)
    injector.prompts = prompts
    monkeypatch.setattr(setup.stdin, "readline", prompts.readline)
    selection = selecting({GATE_SECTIONS[step.section]}, "--only")
    arguments = dataclasses.replace(scenario.arguments, selection=selection)
    try:
        ended = run_ended(
            arguments,
            client=setup.client,
            gate=setup.gate,
            clock=setup.clock,
            product_steps=collect_product_steps(),
        )
    except KeyboardInterrupt:
        ended = None
    return Cell(setup.stdout.getvalue().splitlines(), ended, injector, prompts)


CELLS = [
    pytest.param(target, fault, id=f"{target.step} {target.request} | {fault.name}")
    for target in TARGETS
    for fault in FAULTS
    if fault.point in {Point.NONE, Point.PROMPT, Point.POST} or fault.point in target.points
]


def check_approval(cell: Cell, target: Target, fault: Fault) -> None:
    """Rule 1: the target's request leaves on its own approval, at most once."""
    assert cell.injector.target_sent == (0 if fault.point is Point.PROMPT else 1)
    # Every screen in these sections asks about one money request, which the gate lets out once
    assert cell.injector.money_sent == cell.prompts.approvals
    assert cell.injector.struck or fault.point in {Point.NONE, Point.PROMPT}
    if fault.point is Point.NONE:
        # Every screen the section shows, and every money request it sends, is a target's: a
        # further one on a targeted step, or one on any other step, would have no cells
        assert cell.prompts.shown == {
            step: SCREENS[step] for step in cell.prompts.shown if step in SCREENS
        }
        assert set(cell.prompts.shown) <= set(SCREENS)
        assert set(cell.injector.money_by_step) <= set(SCREENS)
        # A refusal check shows once on the transfer scenario and lets out no request
        if target.family is Family.TRANSFERS:
            assert cell.prompts.checks == dict.fromkeys(CHECK_SCREENS, 1)
        assert not any(cell.injector.writes_by_step[check] for check in CHECK_SCREENS)


def listing_of(target: Target, fault: Fault) -> Listing:
    """Whether the fault leaves the target's request listed, by the run sheet."""
    if target.kind is Kind.TRANSFER:
        later = fault.later_transfer if target.screen > 1 else None
        return later or fault.transfer
    if target.cancels_unread and fault.point is Point.READ and isinstance(fault.answer, int):
        return Listing.MUST_NOT
    if target.refusal_lists and fault.point is Point.POST and _is_4xx(fault.answer):
        return Listing.MUST
    official = fault.official_order if target.family is Family.CRYPTO_API else None
    return official or fault.order


def _is_4xx(answer: object) -> bool:
    return (
        isinstance(answer, int)
        and HTTPStatus.BAD_REQUEST <= answer < HTTPStatus.INTERNAL_SERVER_ERROR
    )


def check_listing(cell: Cell, target: Target, fault: Fault) -> None:
    """Rule 2: a request Robinhood may have taken is listed until it is settled."""
    listing = listing_of(target, fault)
    if target.kind is Kind.ORDER:
        # A sell's round trip stays unfinished on its buy's account, sent or not, so only
        # ``still open:`` speaks for the sell
        unfinished = cell.listed(UNFINISHED) if target.screen == 1 else []
        listed = target.step in cell.listed(STILL_OPEN) + unfinished
    else:
        listed = target.step in cell.listed(MOVED)
        if cell.outcome(target.step) is not None and listing is Listing.MUST:
            # Its line is written: check_history holds it to sending the owner to the history,
            # so this check rests on that one for a written line
            return
    if listing is Listing.MUST:
        assert listed, cell.lines[-6:]
    else:
        assert not listed, cell.lines[-6:]


def check_counted(cell: Cell, target: Target, fault: Fault) -> None:
    """Rule 3: the step counts as run only on an answer."""
    if fault.point is Point.NONE:
        assert cell.ended is not None
        assert target.step not in cell.ended.not_run, cell.outcome(target.step)
    if cell.ended is None:
        return
    outcome = cell.outcome(target.step) or ""
    refused = fault.refusal and target.refusal_answers
    if refused:
        # The other way: a refusal the step takes as its answer counts it as run
        assert target.step not in cell.ended.not_run, outcome
    if target.step not in cell.ended.not_run:
        assert (refused and outcome.startswith("rejected, ")) or outcome.startswith(target.answers)


def check_reason(cell: Cell, target: Target, fault: Fault) -> None:
    """Robinhood's answer reaches the owner only on a reason line, and every one that came does.

    The internal transfer's ``unconfirmed`` line names an answer by its keys only, as the sheet
    says, so only its refusal has a reason line.
    """
    assert all(line.startswith("reason: ") for line in cell.lines if PLANTED in line)
    answered = isinstance(fault.answer, int) and fault.answer != HTTPStatus.UNAUTHORIZED
    keys_only = target.request in {"pre_create", "create"} and not fault.refusal
    if fault.point is Point.POST and answered and not keys_only:
        assert f"reason: detail: {PLANTED}" in cell.lines, cell.lines[-4:]


def check_interrupted(cell: Cell, target: Target, fault: Fault) -> None:
    """An order a Ctrl-C stops before its approval says so on its line, as the sheet promises."""
    if target.kind is Kind.ORDER and fault.point is Point.PROMPT and fault.answer is not None:
        assert cell.outcome(target.step) == "not sent, interrupted before its approval"


def check_history(cell: Cell, target: Target, fault: Fault) -> None:
    """Rule 4: a transfer line whose money may have moved sends the owner to the history."""
    line = cell.outcome(target.step)
    if target.kind is Kind.ORDER or line is None:
        return
    listing = listing_of(target, fault)
    if listing is Listing.MUST:
        assert CHECK_HISTORY in line or target.step in cell.listed(MOVED), line
    else:
        assert CHECK_HISTORY not in line, line


@pytest.mark.parametrize(("target", "fault"), CELLS)
def test_a_money_request_keeps_every_rule_whatever_fails(  # noqa: PLR0913, PLR0917 -- fixtures and the cell
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    target: Target,
    fault: Fault,
) -> None:
    cell = run_cell(
        target,
        fault,
        setup_factory=final_gate_setup,
        scenario_factory=final_gate_scenario,
        http=http,
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )

    check_approval(cell, target, fault)
    check_listing(cell, target, fault)
    check_counted(cell, target, fault)
    check_history(cell, target, fault)
    check_reason(cell, target, fault)
    check_interrupted(cell, target, fault)


def test_each_transfer_call_sends_its_money_request_last(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # A lost session that escapes a transfer call takes its step off the moved list, which is
    # right only while no request of the call can follow the one that moves the money
    lasts: list[tuple[str, str]] = []

    def watched(gate: Gate, screen: Screen, call: Callable[[], object], **terms: Any) -> object:
        def last_sent() -> object:
            answer = call()
            request = http.calls[-1].request
            lasts.append((request.method, str(request.url)))
            return answer

        return send_once(gate, screen, last_sent, **terms)

    monkeypatch.setattr(transfer_result, "send_once", watched)
    deposit = next(target for target in TARGETS if target.request == "deposit")
    (none,) = [fault for fault in FAULTS if fault.point is Point.NONE]

    cell = run_cell(
        deposit,
        none,
        setup_factory=final_gate_setup,
        scenario_factory=final_gate_scenario,
        http=http,
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )

    assert cell.ended is not None
    assert lasts == [
        ("POST", FINAL_GATE_TRANSFERS),
        ("POST", FINAL_GATE_TRANSFERS),
        ("POST", CREATE_URL),
    ]


# Rule 5: what a buy may cost. The figure is the price sent, raised to the tick Robinhood may
# re-price it to, times the quantity and the multiplier; the screen shows it, when it shows a
# cost, and the settled-cash or buying-power check takes that same figure. A single-leg option
# order named by id is capped at the send too.

CENT_SCHEDULE = (Decimal("0.01"), Decimal("0.01"))
SPX_LEG_SCHEDULE = (Decimal("0.05"), Decimal("0.10"))
SPX_MULTILEG_SCHEDULE = (Decimal("0.05"), Decimal("0.05"))
CUTOFF = Decimal("3.00")
"""The scenario's tick schedules, below and at or above the cutoff, as the harness plants
them."""


class Funds(enum.Enum):
    """What a buy's cost is checked against, and the words its skip gives when it falls short."""

    SETTLED_CASH = "settled cash short"
    BUYING_POWER = "crypto buying power short"
    """The official API account's buying power, which its buys spend."""


def price_and_quantity(body: Mapping[str, Any]) -> tuple[Decimal, Decimal]:
    """The price and quantity a private API order's body sends."""
    return Decimal(str(body["price"])), Decimal(str(body.get("quantity", 1)))


def api_limit(body: Mapping[str, Any]) -> tuple[Decimal, Decimal]:
    """The limit price and quantity an official API limit buy sends."""
    config = body["limit_order_config"]
    return Decimal(config["limit_price"]), Decimal(config["asset_quantity"])


def api_stop(body: Mapping[str, Any]) -> tuple[Decimal, Decimal]:
    """The stop price and quantity an official API stop-loss buy sends: once triggered it is a
    market buy no price caps, so the sheet checks its buying power at the stop."""
    config = body["stop_loss_order_config"]
    return Decimal(config["stop_price"]), Decimal(config["asset_quantity"])


@dataclass(frozen=True)
class Cost:
    """A buy, and what it may cost.

    Attributes:
        target: The buy's request.
        multiplier: The shares or units one of its quantity holds.
        schedules: The tick schedules a re-price may raise its net price to, for a spread.
        priced: Whether its body sends the price its cost is figured from, as a limit buy's and
            a stock market buy's collar do; a by-dollar buy's sends an amount instead.
        shown: Whether its screen shows what it may cost; a stop-loss buy's doesn't.
        read: The price and quantity its body sends.
        funds: What its cost is checked against.
    """

    target: Target
    multiplier: Decimal = Decimal(100)
    schedules: tuple[tuple[Decimal, Decimal], ...] = ()
    priced: bool = True
    by_dollar: Decimal | None = None
    """For a by-dollar buy, the most it may cost by the run sheet's rule: its $1 and one
    quantity step at the scenario's ask."""
    shown: bool = True
    read: Callable[[Mapping[str, Any]], tuple[Decimal, Decimal]] = price_and_quantity
    funds: Funds = Funds.SETTLED_CASH


def by_request(request: str) -> Target:
    return next(target for target in TARGETS if target.request == request)


SPX_SCHEDULES = (SPX_LEG_SCHEDULE, SPX_LEG_SCHEDULE, SPX_MULTILEG_SCHEDULE)
FRACTIONAL_STEP = Decimal("0.000001")
"""A fractional stock quantity's step: six decimal places."""
FRACTIONAL_ASK = Decimal("212.37")
"""The fractional stock's ask in the scenario."""
CRYPTO_ASK = Decimal(FINAL_GATE_CRYPTO_QUOTE[1])
"""The crypto pair's ask in the scenario."""
COSTS: tuple[Cost, ...] = (
    *(
        Cost(by_request(name), Decimal(1))
        for name in (
            "limit buy",
            "limit buy with trailing zeros",
            "stop-limit buy",
            "extended-hours limit buy",
            "crypto limit buy",
        )
    ),
    *(
        Cost(by_request(name))
        for name in (
            "equity option limit buy",
            "XSP buy limit",
            "XSP buy limit by contract",
            "XSP buy limit with quantity 1.0",
            "XSP stop-limit buy",
        )
    ),
    Cost(by_request("penny round trip buy"), Decimal(1)),
    Cost(
        by_request("fractional round trip buy"),
        Decimal(1),
        priced=False,
        by_dollar=Decimal(1) + FRACTIONAL_STEP * FRACTIONAL_ASK,
    ),
    Cost(
        by_request("crypto round trip buy"),
        Decimal(1),
        priced=False,
        by_dollar=Decimal(1) + Decimal(FINAL_GATE_CRYPTO_QUANTITY_STEP) * CRYPTO_ASK,
    ),
    Cost(by_request("XSP debit spread"), schedules=(CENT_SCHEDULE,) * 3),
    Cost(by_request("SPX debit spread on the tick"), schedules=SPX_SCHEDULES),
    Cost(by_request("SPX debit spread off the tick"), schedules=SPX_SCHEDULES),
    Cost(by_request("SPX debit spread at $3.05"), schedules=SPX_SCHEDULES),
    Cost(by_request("limit 1"), Decimal(1), read=api_limit, funds=Funds.BUYING_POWER),
    *(
        Cost(
            by_request(f"stop {tif}"),
            Decimal(1),
            shown=False,
            read=api_stop,
            funds=Funds.BUYING_POWER,
        )
        for tif in ("gtc", "gfd", "gfw", "gfm")
    ),
    Cost(by_request("raw v2 limit"), Decimal(1), read=api_limit, funds=Funds.BUYING_POWER),
)
COST_EXEMPT: Mapping[str, str] = {
    **dict.fromkeys(
        (
            "limit sell",
            "stop-loss sell",
            "trailing-stop sell",
            "tax-lot limit sell",
            "penny round trip sell",
            "fractional round trip sell",
            "crypto round trip sell",
        ),
        "a sell spends nothing",
    ),
    "limit 2": (
        "sends the resting limit buy's order again, its client order id reused: the 2026-12-08 "
        "live run answered it `rejected, CryptoApiOrderRefusedError, status 400` with `type: "
        "validation_error`. Should Robinhood take it as a second order, that order is the "
        "pair's smallest, far below the market, and cancelled at once, as "
        "test_final_gate_crypto_trading_api.py pins, which also pins that its price's distance "
        "and the buying power are checked again before it: the same figure as the limit buy's, "
        "whose row holds it at the boundary"
    ),
    "deposit": "brings $1 in from the bank: nothing of the account's is spent",
    "withdraw": (
        "its $1 against cash available for withdrawal and settled cash is pinned in "
        "test_final_gate_withdrawal.py"
    ),
    "pre_create": "sends no money: the transfer's create does",
    "create": (
        "its $1 against settled cash is pinned at $0.99 and $1.00 in "
        "test_final_gate_internal_transfer.py"
    ),
}
"""Each money request with no cost row, with why: reviewed, so a new buy needs its row."""
BUYING_POWER = "buying_power"
"""The scenario override that sets the official API account's buying power."""
NONE = FAULTS[0]


def held(price: Decimal, schedules: tuple[tuple[Decimal, Decimal], ...]) -> Decimal:
    """The most a net price may be re-priced to: up to the largest tick the schedules give."""
    if not schedules:
        return price
    tick = max(below if price < CUTOFF else above for below, above in schedules)
    return (price / tick).to_integral_value(ROUND_CEILING) * tick


def most_shown(cell: Cell, target: Target) -> Decimal:
    blocks = [block for block in screen_blocks(cell.lines) if f"step: {target.step}" in block]
    lines = blocks[target.screen - 1]
    shown = next(line for line in lines if line.startswith("most it can cost: "))
    return Decimal(shown.removeprefix("most it can cost: "))


def body_of(cell: Cell) -> dict[str, Any]:
    assert cell.injector.sent_body is not None
    return json.loads(cell.injector.sent_body)


def funds_at(funds: Funds, most: Decimal) -> dict[str, Any]:
    """The scenario overrides that leave exactly ``most`` of ``funds``."""
    if funds is Funds.BUYING_POWER:
        return {BUYING_POWER: f"{most:f}"}
    return {"accounts": with_gate(cash=f"{most:f}", unsettled_funds="0.00")}


def test_every_buy_has_a_cost_row_or_a_reviewed_reason() -> None:
    rows = {cost.target.request for cost in COSTS}

    assert {target.request for target in TARGETS} - rows == set(COST_EXEMPT)
    assert rows.isdisjoint(COST_EXEMPT)


@pytest.mark.parametrize("cost", [pytest.param(cost, id=cost.target.request) for cost in COSTS])
def test_a_buy_shows_and_checks_the_cash_for_the_most_a_re_price_may_cost(  # noqa: PLR0913, PLR0917 -- fixtures and the case
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    cost: Cost,
) -> None:
    target = cost.target

    def run_with(overrides: Mapping[str, Any]) -> Cell:
        return run_cell(
            target,
            NONE,
            setup_factory=final_gate_setup,
            scenario_factory=final_gate_scenario,
            http=http,
            monkeypatch=monkeypatch,
            tmp_path=tmp_path,
            overrides=overrides,
        )

    # The most it may cost is the held price times the quantity and the multiplier, which its
    # screen shows when it shows one
    sent = run_with({})
    if cost.priced:
        price, quantity = cost.read(body_of(sent))
        most = held(price, cost.schedules) * quantity * cost.multiplier
    else:
        assert cost.by_dollar is not None
        most = cost.by_dollar
    if cost.shown:
        assert most_shown(sent, target) == most
    http.reset()
    # Its funds check takes that same figure: a cent short skips the buy, the figure sends it
    short = run_with(funds_at(cost.funds, most - Decimal("0.01")))
    assert short.injector.target_sent == 0
    assert short.outcome(target.step) == f"skipped, {cost.funds.value}"
    http.reset()
    enough = run_with(funds_at(cost.funds, most))
    assert enough.injector.target_sent == 1


@dataclass(frozen=True)
class SendCap:
    """A buy's cost cap at its send, and how a run reaches it exactly or just over.

    Attributes:
        target: The buy's request.
        cap: The cap, by the run sheet.
        quotes: Option quotes that price it so its cost sits at the cap with ``at``.
        multiplied: The options whose multiplier the run sets: in their records, or only at
            the send, for legs a pick checked at a multiplier of 100.
        at: The multiplier that puts its cost exactly at the cap.
        over: The multiplier that puts it just over.
        at_send: Whether ``multiplied`` changes only at the send.
    """

    target: Target
    cap: Decimal
    quotes: Mapping[str, tuple[str, str]]
    multiplied: tuple[str, ...]
    at: str
    over: str
    at_send: bool = False


AT_ONE_DOLLAR = ("2.00", "2.10")
"""An option quote whose buy limit, half the bid, is $1.00: $100 at a multiplier of 100."""
STOP_AT_ONE_DOLLAR = ("0.10", "0.6666")
"""An option quote whose stop-limit buy, one and a half times the ask ceiled, is $1.00."""
SEND_CAPS: tuple[SendCap, ...] = (
    SendCap(
        by_request("equity option limit buy"),
        Decimal(100),
        {FINAL_GATE_OPTION_ID: AT_ONE_DOLLAR},
        (FINAL_GATE_OPTION_ID,),
        "100.0000",
        "100.0100",
    ),
    *(
        SendCap(
            by_request(name),
            Decimal(100),
            {FINAL_GATE_XSP_ID: AT_ONE_DOLLAR},
            (FINAL_GATE_XSP_ID,),
            "100.0000",
            "100.0100",
        )
        for name in (
            "XSP buy limit",
            "XSP buy limit by contract",
            "XSP buy limit with quantity 1.0",
        )
    ),
    SendCap(
        by_request("XSP stop-limit buy"),
        Decimal(100),
        {FINAL_GATE_XSP_ID: STOP_AT_ONE_DOLLAR},
        (FINAL_GATE_XSP_ID,),
        "100.0000",
        "100.0100",
    ),
    # The spread bids 2.05 less 0.05: its net price is $1.00
    SendCap(
        by_request("XSP debit spread"),
        Decimal(100),
        {FINAL_GATE_XSP_ID: ("2.05", "2.10")},
        (FINAL_GATE_XSP_SPREAD_ID,),
        "100.0000",
        "100.0100",
    ),
    # Held at 0.05, 0.10 and 3.10 after a re-price, the SPX spreads reach their caps at these
    # multipliers, set only at the send since the pick checks them at 100
    SendCap(
        by_request("SPX debit spread on the tick"),
        Decimal(100),
        {},
        FINAL_GATE_SPX_IDS,
        "2000",
        "2000.2",
        at_send=True,
    ),
    SendCap(
        by_request("SPX debit spread off the tick"),
        Decimal(100),
        {},
        FINAL_GATE_SPX_IDS,
        "1000",
        "1000.1",
        at_send=True,
    ),
    SendCap(
        by_request("SPX debit spread at $3.05"),
        Decimal("310.00"),
        {},
        FINAL_GATE_SPX_DEEP_IDS,
        "100",
        "100.0032",
        at_send=True,
    ),
)
"""Each buy capped at its send, at the cap and just over it; ``test_final_gate_spreads.py``
pins the spreads' caps again on quotes that move between the pick and the send."""
UNCAPPED: Mapping[str, str] = {
    **dict.fromkeys(
        (
            "limit buy",
            "limit buy with trailing zeros",
            "stop-limit buy",
            "extended-hours limit buy",
        ),
        "a one-share stock buy far below the market: the run sheet sets no cap, cash bounds it",
    ),
    "crypto limit buy": "the pair's smallest order: the run sheet sets no cap, cash bounds it",
    **dict.fromkeys(
        ("penny round trip buy", "fractional round trip buy", "crypto round trip buy"),
        "a $1 or one-share round trip: the run sheet sets no cap, cash bounds it",
    ),
    **dict.fromkeys(
        ("limit 1", "stop gtc", "stop gfd", "stop gfw", "stop gfm", "raw v2 limit"),
        "the pair's smallest order: the run sheet sets no cap, buying power bounds it",
    ),
}
"""Each buy with a cost row and no cap at its send, with why: reviewed, so a new one needs one."""


def test_every_buy_is_capped_at_its_send_or_reviewed_as_uncapped() -> None:
    capped = {cap.target.request for cap in SEND_CAPS}

    assert {cost.target.request for cost in COSTS} - capped == set(UNCAPPED)
    assert capped.isdisjoint(UNCAPPED)


def multiplied_at_send(
    http: HttpMock, monkeypatch: pytest.MonkeyPatch, option_ids: tuple[str, ...], multiplier: str
) -> None:
    """Answer each option's record read by id with ``multiplier``: the send's reads, not the pick's."""
    handle = http.handle
    records = {f"/options/instruments/{option_id}/" for option_id in option_ids}

    def multiplied(request: httpx2.Request) -> httpx2.Response:
        answer = handle(request)
        if request.method != "GET" or request.url.path not in records:
            return answer
        return httpx2.Response(200, json={**answer.json(), "trade_value_multiplier": multiplier})

    monkeypatch.setattr(http, "handle", multiplied)


@pytest.mark.parametrize(
    ("cap", "over"),
    [
        pytest.param(cap, over, id=f"{cap.target.request} {'over' if over else 'at'}")
        for cap in SEND_CAPS
        for over in (False, True)
    ],
)
def test_a_buys_send_cap_lets_its_cost_at_the_cap_go_and_skips_it_just_over(  # noqa: PLR0913, PLR0917 -- fixtures and the case
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    cap: SendCap,
    over: bool,
) -> None:
    multiplier = cap.over if over else cap.at
    overrides: dict[str, Any] = {"option_quotes": dict(cap.quotes)}
    if cap.at_send:
        multiplied_at_send(http, monkeypatch, cap.multiplied, multiplier)
    else:
        overrides["options"] = {
            option_id: {"trade_value_multiplier": multiplier} for option_id in cap.multiplied
        }

    cell = run_cell(
        cap.target,
        NONE,
        setup_factory=final_gate_setup,
        scenario_factory=final_gate_scenario,
        http=http,
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
        overrides=overrides,
    )

    if over:
        assert cell.injector.target_sent == 0
        assert cell.outcome(cap.target.step) == f"skipped, costs more than ${cap.cap}"
    else:
        assert cell.injector.target_sent == 1, cell.outcome(cap.target.step)


def near_price(side: PriceSide, quote: Quote, *_: object) -> Decimal:
    """The quote's own bid for a price below the market, its ask for one above: never far."""
    near = quote.bid if side is PriceSide.BELOW else quote.ask
    assert near is not None
    return near


def near_spread_price(quote: Quote, *_: object) -> Decimal:
    """A debit spread's net price at its own bid."""
    return near_price(PriceSide.BELOW, quote)


def stock_priced_near(monkeypatch: pytest.MonkeyPatch, _step: str) -> None:
    monkeypatch.setattr(stock_section, "stock_price", near_price)


def option_priced_near(monkeypatch: pytest.MonkeyPatch, _step: str) -> None:
    monkeypatch.setattr(option_section, "option_price", near_price)


def spread_priced_near(monkeypatch: pytest.MonkeyPatch, step_name: str) -> None:
    # Only the target's own rule: the spreads after the control skip unless it rests.
    step = next(step for step in SPREAD_RULES if step.name == step_name)
    near = dataclasses.replace(SPREAD_RULES[step], price=near_spread_price)
    monkeypatch.setitem(cast("dict[Step, SpreadRule]", SPREAD_RULES), step, near)


def crypto_priced_near(monkeypatch: pytest.MonkeyPatch, _step: str) -> None:
    monkeypatch.setattr(crypto_steps, "step_price", near_price)


def crypto_api_priced_near(monkeypatch: pytest.MonkeyPatch, _step: str) -> None:
    monkeypatch.setattr(crypto_api_steps, "step_price", near_price)


NEAR_MARKET: Mapping[str, Callable[[pytest.MonkeyPatch, str], None]] = {
    **dict.fromkeys(
        (
            "limit buy",
            "limit buy with trailing zeros",
            "limit sell",
            "stop-loss sell",
            "stop-limit buy",
            "extended-hours limit buy",
            "tax-lot limit sell",
        ),
        stock_priced_near,
    ),
    **dict.fromkeys(
        (
            "equity option limit buy",
            "XSP buy limit",
            "XSP buy limit by contract",
            "XSP buy limit with quantity 1.0",
            "XSP stop-limit buy",
        ),
        option_priced_near,
    ),
    **dict.fromkeys(
        (
            "XSP debit spread",
            "SPX debit spread on the tick",
            "SPX debit spread off the tick",
            "SPX debit spread at $3.05",
        ),
        spread_priced_near,
    ),
    "crypto limit buy": crypto_priced_near,
    **dict.fromkeys(
        ("limit 1", "stop gtc", "stop gfd", "stop gfw", "stop gfm", "raw v2 limit"),
        crypto_api_priced_near,
    ),
}
"""Each request that rests at a price the tool chooses, by the price function its step calls,
made to give a price the market may fill at once. The product order's is pinned in
``test_final_gate_products.py``, since no product module is installed here."""


@pytest.mark.parametrize("request_name", list(NEAR_MARKET))
def test_a_resting_order_priced_near_the_market_is_skipped_before_its_screen(  # noqa: PLR0913, PLR0917 -- fixtures and the case
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    request_name: str,
) -> None:
    target = by_request(request_name)
    NEAR_MARKET[request_name](monkeypatch, target.step)

    cell = run_cell(
        target,
        NONE,
        setup_factory=final_gate_setup,
        scenario_factory=final_gate_scenario,
        http=http,
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )

    assert cell.outcome(target.step) == "skipped, too near the market"
    assert cell.injector.target_sent == 0
    assert cell.prompts.shown.get(target.step, 0) == 0


SELLS = [target for target in TARGETS if target.kind is Kind.ORDER and target.screen == 2]
"""Each round trip's sell, the second screen of its step."""


@pytest.mark.parametrize("target", [pytest.param(target, id=target.step) for target in SELLS])
def test_a_round_trips_sell_screen_shows_no_cost_and_no_cancel(  # noqa: PLR0913, PLR0917 -- fixtures and the case
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    target: Target,
) -> None:
    cell = run_cell(
        target,
        NONE,
        setup_factory=final_gate_setup,
        scenario_factory=final_gate_scenario,
        http=http,
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
    )

    buy, sell = [block for block in screen_blocks(cell.lines) if f"step: {target.step}" in block]
    # A sell costs nothing, and its order fills rather than being cancelled
    assert any(line.startswith("most it can cost: ") for line in buy)
    assert not any(line.startswith("most it can cost: ") for line in sell)
    assert not any("cancelled" in line or "held for" in line for line in sell)


@pytest.mark.parametrize(
    "target",
    [
        pytest.param(target, id=target.step)
        for target in TARGETS
        if target.screen == 1 and target.request.endswith(" buy") and target.points == NO_CANCEL
    ],
)
def test_a_buy_filled_with_no_quantity_stops_with_its_round_trip_unfinished(  # noqa: PLR0913, PLR0917 -- fixtures and the case
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    target: Target,
) -> None:
    # GIVEN the buy read back filled, its filled quantity left out: shares were bought
    filled = {"state": "filled", "cumulative_quantity": None, "quantity": None}
    cell = run_cell(
        target,
        NONE,
        setup_factory=final_gate_setup,
        scenario_factory=final_gate_scenario,
        http=http,
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
        overrides={"rereads": {target.request: [filled]}},
    )

    assert f"stopped at {target.step}: filled with no quantity" in cell.lines
    assert target.step in cell.listed(UNFINISHED)


def product_rows_without_cells() -> list[str]:
    """Each product module's row the matrix has no target, cost row or send cap for."""
    rows = [f"{PRODUCT_ORDER.name} ({step.product})" for step in collect_product_steps()]
    covered = (
        {target.step for target in TARGETS},
        {cost.target.step for cost in COSTS},
        {cap.target.step for cap in SEND_CAPS},
    )
    return [row for row in rows if not all(row in each for each in covered)]


def test_every_product_module_has_its_matrix_rows() -> None:
    # A product module adds a real buy limit: it can't land without its cells
    assert product_rows_without_cells() == []


def test_a_product_module_without_its_matrix_rows_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # GIVEN the product package holding a module that declares a step, and no rows for it
    planted = f"{gate_products.__name__}.aa_planted"
    (tmp_path / "aa_planted.py").write_text(
        "from dataclasses import replace\n"
        "from tests.integration.test_final_gate_products import TEST_STEP\n"
        'STEPS = (replace(TEST_STEP, product="PLANTEDX"),)\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(gate_products, "__path__", [str(tmp_path)])
    try:
        missing = product_rows_without_cells()
    finally:
        sys.modules.pop(planted, None)

    assert missing == [f"{PRODUCT_ORDER.name} (PLANTEDX)"]


def test_a_product_modules_row_runs_as_the_product_order() -> None:
    assert step_of(f"{PRODUCT_ORDER.name} (PLANTEDX)") is PRODUCT_ORDER


def test_a_bank_transfers_default_account_row_runs_as_its_transfer_step() -> None:
    assert step_of(f"$1 withdrawal ({DEFAULT_ROW})").name == "$1 withdrawal"


SECTION_FAMILIES: Mapping[GateSection, Family] = {
    GateSection.CRYPTO_TRADING_API: Family.CRYPTO_API,
    GateSection.WATCHLISTS: Family.WATCHLISTS,
}
"""The scenario a section's steps run in, where it isn't the orders' one."""


@pytest.mark.parametrize("name", list(NO_MONEY))
def test_a_step_reviewed_as_moving_no_money_sends_no_money_request(  # noqa: PLR0913, PLR0917 -- fixtures and the case
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    name: str,
) -> None:
    # GIVEN the step's section run with every screen approved, on the scenario that runs it
    step = next(step for step in STEPS if step.name == name)
    section = GATE_SECTIONS[step.section]
    family = SECTION_FAMILIES.get(section, Family.ORDERS)
    overrides: dict[str, Any] = {}
    if section is GateSection.SESSION:
        answer_refused_then(http, refresh=refresh_answer())
    if name == "no crypto account check":
        # A quote and no crypto account: the check runs, its request inside a refusing window
        overrides["crypto_quote"] = FINAL_GATE_CRYPTO_QUOTE
    cell = run_cell(
        Target(name, "", family, Kind.ORDER, ()),
        NONE,
        setup_factory=final_gate_setup,
        scenario_factory=final_gate_scenario,
        http=http,
        monkeypatch=monkeypatch,
        tmp_path=tmp_path,
        overrides=overrides,
        stored_session=section is GateSection.SESSION,
    )

    # THEN it runs to its reviewed answer, shows its reviewed screens and lets out its reviewed
    # writes, every other step of the section its own, and nothing else leaves: a new screen,
    # or a new request but a GET whatever its URL, fails here
    reviewed = NO_MONEY[name]
    assert (cell.outcome(name) or "").startswith(reviewed.outcome), cell.outcome(name)
    shown, writes = cell.prompts.shown, cell.injector.writes_by_step
    assert shown.get(name, 0) == reviewed.screens
    assert writes[name] == reviewed.writes
    for other, count in shown.items():
        assert count == (NO_MONEY[other].screens if other in NO_MONEY else SCREENS[other]), other
    expected = {
        other: NO_MONEY[other].writes if other in NO_MONEY else SCREENS[other] for other in shown
    }
    assert {other: count for other, count in writes.items() if count} == {
        other: count for other, count in expected.items() if count
    }
    assert cell.injector.money_by_step[name] == 0
