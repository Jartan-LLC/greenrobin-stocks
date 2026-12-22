"""The final gate's wait for held cash, offline: a buy after a cancelled order of the run.

Robinhood may keep a cancelled order's cash held for a while. Before each gate-account buy, while
an order the run sent and cancelled may still hold cash, the desk waits a bounded time for the
gate account's ``cash_held_for_orders`` to fall back to its level from before that order, then
takes the buy's usual checks. Every run takes ``final_gate_setup``'s collaborators and
``final_gate_scenario``'s answers. :func:`holding` changes the gate account's listing entry from
one request of the run on, as Robinhood would show a hold, and records each listing read it
answers.
"""

import dataclasses
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx2
import pytest

from tests.conftest import HttpMock
from tests.harness import FakeClock
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.run import Ended, run_ended
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.spreads import HOLD_SECONDS, LIBRARY_REFUSED
from tests.integration.final_gate.steps import POLL_SECONDS, GateSection
from tests.integration.final_gate_offline import (
    FINAL_GATE_GATE_NUMBER,
    FINAL_GATE_ORDER_IDS,
    FinalGateFactory,
    FinalGateRun,
    FinalGateScenarioFactory,
    final_gate_order_key,
    placed,
    refusal,
    with_gate,
)

pytestmark = pytest.mark.unit

API = "https://api.robinhood.com"
APPROVE = f"{APPROVAL_WORD}\n"
APPROVE_ALL = APPROVE * 20
OPTION_ORDERS_ONLY = selecting({GateSection.OPTION_ORDERS}, "--only")
STOCK_ORDERS_ONLY = selecting({GateSection.STOCK_ORDERS}, "--only")

CONTROL = "SPX debit spread on the tick"
OFF_TICK = "SPX debit spread off the tick"
XSP_SPREAD = "XSP debit spread"
SCHEDULE = "SPX debit spread at $3.05"
SENT_SPREADS = (CONTROL, XSP_SPREAD, SCHEDULE)
"""The spreads a default run sends: the library refuses the off-tick one before any POST."""
SCREENS_BEFORE_OFF_TICK = 6
"""The approval screens an option-orders run shows before the off-tick spread's: the equity
option's, the four single-leg XSP orders' and the control's."""
RESTED = "rested (state confirmed), cancel confirmed, price kept: yes"
REFUSED = "rejected, RequestRefusedError, status 400"
CASH_SHORT = "skipped, settled cash short"
WAIT_LINE = "waiting up to 60 seconds for the gate account's held cash to fall back"
NOT_BACK_LINE = (
    "held cash not back to its level from before the earlier order after 60 seconds; the "
    "step's checks go on"
)
HELD = "310.0000"
RELEASED = "0.0000"
"""The scenario's held cash before any hold, which a released hold falls back to."""
READ_CAP = 40
"""The most listing reads a test answers after its trigger: a wait that never ends fails it."""
LISTING = "/accounts/"
"""The account listing's path, which every read of the gate account's cash goes through."""


@dataclass(frozen=True)
class ListingRead:
    """One read of the account listing after the trigger, as :func:`holding` answered it.

    Attributes:
        at: The fake clock's time at the read.
        held: The gate account's ``cash_held_for_orders`` answered; ``None`` for a failed read.
        after: The key of the last order POST before the read, or ``None`` before any.
    """

    at: float
    held: str | None
    after: str | None


@dataclass
class Holding:
    """What :func:`holding` answers from its trigger on, and what it saw.

    Attributes:
        trigger: The request after which the listing answers change.
        held: The held figure each listing read after the trigger answers, in order, the last
            repeating.
        cash: The gate account's ``cash`` from the trigger on; the scenario's when ``None``.
        failing: The listing read after the trigger, counted from 1, answered with a 500.
        reads: Each listing read after the trigger.
        clock: The run's clock, set once the setup is built.
    """

    trigger: Callable[[httpx2.Request], bool]
    held: Sequence[str]
    cash: str | None = None
    failing: int | None = None
    reads: list[ListingRead] = field(default_factory=list[ListingRead])
    clock: FakeClock | None = None


def holding(http: HttpMock, monkeypatch: pytest.MonkeyPatch, plant: Holding) -> None:
    """Answer the gate account's listing entry as ``plant`` says from its trigger on.

    Wraps ``http.handle``, as the scenario's own answers do, so it must be called after the
    scenario is registered and before the setup is built, which binds the handler.
    """
    handle = http.handle
    triggered = False
    last_post: list[str] = []

    def held_answer(request: httpx2.Request) -> httpx2.Response:
        nonlocal triggered
        listing = request.method == "GET" and request.url.path == LISTING
        if triggered and listing:
            return answer_listing(request)
        answer = handle(request)
        if request.method == "POST" and request.url.path.endswith("/orders/"):
            body: dict[str, Any] = json.loads(request.content)
            last_post.append(final_gate_order_key(str(request.url), body))
        triggered = triggered or plant.trigger(request)
        return answer

    def answer_listing(request: httpx2.Request) -> httpx2.Response:
        number = len(plant.reads) + 1
        if number > READ_CAP:
            pytest.fail(f"{READ_CAP} listing reads after the trigger: the wait never ended")
        assert plant.clock is not None
        after = last_post[-1] if last_post else None
        if number == plant.failing:
            plant.reads.append(ListingRead(plant.clock.now(), None, after))
            return httpx2.Response(500, json={"detail": "planted"})
        held = plant.held[min(number, len(plant.held)) - 1]
        plant.reads.append(ListingRead(plant.clock.now(), held, after))
        page = handle(request).json()
        for entry in page["results"]:
            if entry["account_number"] == FINAL_GATE_GATE_NUMBER:
                entry["cash_held_for_orders"] = held
                if plant.cash is not None:
                    entry["cash"] = plant.cash
        return httpx2.Response(200, json=page)

    monkeypatch.setattr(http, "handle", held_answer)


def cancel_of(order_id: str) -> Callable[[httpx2.Request], bool]:
    """A trigger on the cancel of the order ``order_id``."""
    return lambda request: request.url.path.endswith(f"/{order_id}/cancel/")


def post_of(key: str) -> Callable[[httpx2.Request], bool]:
    """A trigger on the POST of ``key``'s order."""

    def posted(request: httpx2.Request) -> bool:
        if request.method != "POST" or not request.url.path.endswith("/orders/"):
            return False
        return final_gate_order_key(str(request.url), json.loads(request.content)) == key

    return posted


@dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run: its collaborators, how it ended, and what its listing plant saw."""

    ended: Ended
    plant: Holding | None

    def at(self, line: str) -> int:
        """The index of ``line`` among every line the run wrote, which must hold it."""
        assert line in self.lines, line
        return self.lines.index(line)

    def reads_after(self, key: str) -> list[ListingRead]:
        """The listing reads after the trigger whose last order POST was ``key``'s."""
        assert self.plant is not None
        return [read for read in self.plant.reads if read.after == key]


def start(  # noqa: PLR0913 -- the fixtures, the plant and the run's choices
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    plant: Holding | None = None,
    *,
    typed: str = APPROVE_ALL,
    selection: Any = OPTION_ORDERS_ONLY,
    **overrides: Any,
) -> Ran:
    scenario = scenario_factory(**overrides)
    if plant is not None:
        holding(http, monkeypatch, plant)
    setup = setup_factory(typed, confirm=APPROVAL_WORD)
    if plant is not None:
        plant.clock = setup.clock
    arguments = dataclasses.replace(scenario.arguments, selection=selection)
    ended = run_ended(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    return Ran(setup, ended.code, ended, plant)


CONTROL_CANCEL = cancel_of(FINAL_GATE_ORDER_IDS[CONTROL])
"""A trigger on the on-tick control's cancel: the off-tick spread's cash check comes next."""
XSP_SPREAD_CANCEL = cancel_of(FINAL_GATE_ORDER_IDS[XSP_SPREAD])
"""A trigger on the XSP spread's cancel: the spread at $3.05, the next buy, comes next."""


def test_a_buy_after_a_cancelled_order_waits_until_held_cash_falls_back(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN the XSP spread's $310 still held at the first two listing reads after its cancel,
    # and released from the third on
    plant = Holding(XSP_SPREAD_CANCEL, [HELD, HELD, RELEASED])

    # WHEN the spread at $3.05, the next buy, is reached
    ran = start(final_gate_setup, final_gate_scenario, http, monkeypatch, plant)

    # THEN it says it waits, re-reads two polls apart until the hold falls back, then is sent
    # and rests
    assert ran.at(WAIT_LINE) < ran.at(f"step: {SCHEDULE}")
    before_post = ran.reads_after(XSP_SPREAD)
    assert [read.held for read in before_post] == [HELD, HELD, RELEASED, RELEASED]
    assert before_post[2].at - before_post[0].at == 2 * POLL_SECONDS
    assert len(placed(http, SCHEDULE)) == 1
    assert ran.outcome(SCHEDULE) == RESTED
    assert NOT_BACK_LINE not in ran.lines
    assert ran.code == 0


def test_the_bound_passed_writes_the_line_and_the_step_goes_on(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN the XSP spread's $310 held from its cancel on, never released
    plant = Holding(XSP_SPREAD_CANCEL, [HELD])

    ran = start(final_gate_setup, final_gate_scenario, http, monkeypatch, plant)

    # THEN the spread at $3.05 waits at most 60 seconds over at most 30 re-reads, says the hold
    # isn't back, then takes its checks, its screen and its POST, and rests
    assert ran.at(WAIT_LINE) < ran.at(NOT_BACK_LINE) < ran.at(f"step: {SCHEDULE}")
    first, *rereads, _placement = ran.reads_after(XSP_SPREAD)
    assert 1 <= len(rereads) <= 30
    assert rereads[-1].at - first.at <= 60
    assert len(placed(http, SCHEDULE)) == 1
    assert ran.outcome(SCHEDULE) == RESTED
    assert not any(line.endswith(CASH_SHORT) for line in ran.outside)
    assert ran.code == 0


def test_a_short_account_at_the_bound_still_skips_as_settled_cash_short(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN, from the XSP spread's cancel on, $310 held and never released, and cash showing
    # the hold: $2.00 settled, the scenario's $12.04 unsettled kept
    plant = Holding(XSP_SPREAD_CANCEL, [HELD], cash="14.04")

    ran = start(final_gate_setup, final_gate_scenario, http, monkeypatch, plant)

    # THEN the spread at $3.05, whose debit is more than $2.00, waits out the bound, then is
    # skipped on its cash check with no screen
    assert ran.at(WAIT_LINE) < ran.at(NOT_BACK_LINE) < ran.at(f"{SCHEDULE}: {CASH_SHORT}")
    assert not ran.screened(SCHEDULE)
    assert placed(http, SCHEDULE) == []


def test_a_failed_read_during_the_wait_skips_the_step_as_not_read(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN $310 held from the XSP spread's cancel on, and a 500 at the second listing read
    # after it, the wait's first re-read
    plant = Holding(XSP_SPREAD_CANCEL, [HELD], failing=2)

    ran = start(final_gate_setup, final_gate_scenario, http, monkeypatch, plant)

    # THEN the spread at $3.05 is skipped as its gate account read failed, with nothing sent
    assert ran.at(WAIT_LINE) < ran.at(f"{SCHEDULE}: {ran.outcome(SCHEDULE)}")
    outcome = ran.outcome(SCHEDULE)
    assert outcome is not None
    assert outcome.startswith("skipped, gate account not read, ")
    assert "status 500" in outcome
    assert not ran.screened(SCHEDULE)
    assert placed(http, SCHEDULE) == []


def test_a_failed_first_read_keeps_the_record_for_the_next_buy(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN a 500 at the first listing read after the control's cancel, the off-tick spread's
    # cash check, then $310 held at the second read and released from the third
    plant = Holding(CONTROL_CANCEL, [HELD, HELD, RELEASED], failing=1)

    ran = start(final_gate_setup, final_gate_scenario, http, monkeypatch, plant)

    # THEN the off-tick spread is skipped as short with no screen, and the XSP spread, the next
    # buy, still waits for the control's hold before it is sent
    assert ran.outcome(OFF_TICK) == CASH_SHORT
    assert not ran.screened(OFF_TICK)
    assert ran.at(f"{OFF_TICK}: {CASH_SHORT}") < ran.at(WAIT_LINE) < ran.at(f"step: {XSP_SPREAD}")
    assert len(placed(http, XSP_SPREAD)) == 1
    assert ran.outcome(XSP_SPREAD) == RESTED


def listing_reads_between_posts(http: HttpMock) -> list[int]:
    """The listing reads between each order POST and the one before it, from the second on."""
    counts: list[int] = []
    since: int | None = None
    for call in http.calls:
        request = call.request
        if request.method == "GET" and request.url.path == LISTING and since is not None:
            since += 1
        elif request.method == "POST" and request.url.path.endswith("/orders/"):
            if since is not None:
                counts.append(since)
            since = 0
    return counts


@pytest.mark.parametrize(
    "held", [pytest.param(RELEASED, id="none-held"), pytest.param("50.0000", id="held-outside")]
)
def test_no_record_means_no_extra_read_and_no_line(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    held: str,
) -> None:
    # GIVEN held cash that never moves: none, or $50 an order outside the run holds
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        http,
        monkeypatch,
        accounts=with_gate(cash_held_for_orders=held),
    )

    # THEN no buy waits: each order step reads the listing twice, at its cash check and at its
    # placement, the off-tick spread, which the library refuses before its placement read,
    # once between the control's POST and the XSP spread's, and the clock moves only through
    # each spread's hold
    assert WAIT_LINE not in ran.lines
    assert all(ran.outcome(name) == RESTED for name in SENT_SPREADS)
    assert ran.outcome(OFF_TICK) == LIBRARY_REFUSED
    between = listing_reads_between_posts(http)
    assert between == [2] * (len(between) - 2) + [3, 2]
    spreads_sent = sum(len(placed(http, name)) for name in SENT_SPREADS)
    hold_polls = HOLD_SECONDS // POLL_SECONDS
    assert ran.setup.clock.waits == [POLL_SECONDS] * (spreads_sent * hold_polls)


@pytest.mark.parametrize(
    ("typed", "answers", "outcome", "posts"),
    [
        pytest.param(APPROVE_ALL, {XSP_SPREAD: refusal("price")}, REFUSED, 1, id="a-400"),
        pytest.param(
            APPROVE * (SCREENS_BEFORE_OFF_TICK + 1) + "no\n" + APPROVE_ALL,
            {},
            "declined",
            0,
            id="declined",
        ),
    ],
)
def test_the_record_is_taken_where_send_returns_an_order(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    typed: str,
    answers: dict[str, Any],
    outcome: str,
    posts: int,
) -> None:
    # GIVEN $310 held from the third listing read after the control's cancel on: the off-tick
    # spread's and the XSP spread's cash checks read none held, and every read after them $310
    plant = Holding(CONTROL_CANCEL, [RELEASED, RELEASED, HELD])

    # WHEN the XSP spread, sent through the desk, returns no order: Robinhood refuses its POST,
    # or its screen is declined
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        http,
        monkeypatch,
        plant,
        typed=typed,
        answers=answers,
    )

    # THEN it records nothing, so the spread at $3.05 doesn't wait and is sent
    assert ran.outcome(XSP_SPREAD) == outcome
    assert len(placed(http, XSP_SPREAD)) == posts
    assert WAIT_LINE not in ran.lines
    assert len(placed(http, SCHEDULE)) == 1
    assert ran.outcome(SCHEDULE) == RESTED


def test_the_record_is_cleared_after_release(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN $310 held at the first listing read after the control's cancel, the off-tick
    # spread's cash check, released at the second, then $50 held for good from the third, the
    # XSP spread's cash check, whose screen is declined
    plant = Holding(CONTROL_CANCEL, [HELD, RELEASED, "50.0000"])
    typed = APPROVE * (SCREENS_BEFORE_OFF_TICK + 1) + "no\n" + APPROVE_ALL

    ran = start(final_gate_setup, final_gate_scenario, http, monkeypatch, plant, typed=typed)

    # THEN the off-tick spread waits once, the XSP spread doesn't wait for the $50 to fall back
    # and is declined, recording nothing, and the spread at $3.05 doesn't wait either: it is sent
    assert ran.lines.count(WAIT_LINE) == 1
    assert ran.at(WAIT_LINE) < ran.at(f"step: {OFF_TICK}") < ran.at(f"{XSP_SPREAD}: declined")
    assert len(placed(http, SCHEDULE)) == 1
    assert ran.outcome(SCHEDULE) == RESTED


def test_a_round_trip_records_nothing(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN $5 held from the penny round trip's buy POST on, as its fill leaves nothing to
    # cancel
    plant = Holding(post_of("penny round trip buy"), ["5.0000"])

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        http,
        monkeypatch,
        plant,
        selection=STOCK_ORDERS_ONLY,
    )

    # THEN the fractional round trip's buy, the next buy, doesn't wait
    assert ran.outcome("penny round trip") == "filled"
    assert WAIT_LINE not in ran.lines
    assert ran.outcome("fractional round trip") == "filled"


def test_a_sell_between_keeps_the_record(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN $310 held from the cancel of the limit buy with trailing zeros on, then released;
    # the limit sell and the stop-loss sell, which need no cash, come between it and the
    # stop-limit buy, each reading the listing twice, so the stop-limit buy's cash check is the
    # fifth read and the wait's first re-read the sixth
    trailing_zeros = cancel_of(FINAL_GATE_ORDER_IDS["limit buy with trailing zeros"])
    plant = Holding(trailing_zeros, [*[HELD] * 5, RELEASED])

    ran = start(
        final_gate_setup,
        final_gate_scenario,
        http,
        monkeypatch,
        plant,
        selection=STOCK_ORDERS_ONLY,
    )

    # THEN the sells leave the buy's record, so the stop-limit buy waits before its screen
    assert ran.outcome("limit sell") == ran.outcome("stop-loss sell") == "rested, cancel confirmed"
    assert ran.at(WAIT_LINE) < ran.at("step: stop-limit buy")
    assert ran.outcome("stop-limit buy") == "rested, cancel confirmed"
