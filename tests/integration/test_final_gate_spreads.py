"""The final gate's debit spreads, offline: the account rule, the reads, and each line.

The XSP debit spread, then SPX's on-tick control and SPX's spread off every tick, on the same two
SPX legs, then SPX's spread at $3.05 on two legs of its own, run only on a margin account at
``option_level_3``. Each reads its order until it leaves a waiting state, holds a resting one for
``HOLD_SECONDS``, cancels it, and words what it found; the step's class (``Ended.not_run``) says
whether the line answered its question. Every run takes ``final_gate_setup``'s collaborators and
``final_gate_scenario``'s answers, chooses the option orders alone, and asserts its own steps' lines
only. State words other than those the live order progression showed (``unconfirmed``,
``confirmed``, ``cancelled``) and ``queued`` are synthetic.
"""

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, NamedTuple

import httpx2
import pytest

from tests.conftest import HttpMock
from tests.integration.final_gate import picks
from tests.integration.final_gate.gate import APPROVAL_WORD
from tests.integration.final_gate.output import SCREEN_CLOSE
from tests.integration.final_gate.run import FAILED_EXIT, Ended, run_ended
from tests.integration.final_gate.selection import selecting
from tests.integration.final_gate.spreads import HOLD_SECONDS, STATE_WAIT_SECONDS
from tests.integration.final_gate.steps import POLL_SECONDS, GateSection
from tests.integration.final_gate_offline import (
    FINAL_GATE_HOLD_READS,
    FINAL_GATE_SPX_CHAIN_ID,
    FINAL_GATE_SPX_DEEP_IDS,
    FINAL_GATE_SPX_IDS,
    FINAL_GATE_SPXW_DEEP_IDS,
    FINAL_GATE_SPXW_IDS,
    FINAL_GATE_XSP_ID,
    FINAL_GATE_XSP_SPREAD_ID,
    FinalGateFactory,
    FinalGateRefusal,
    FinalGateRun,
    FinalGateScenario,
    FinalGateScenarioFactory,
    cancelled_ids,
    masked_reason,
    placed,
    refusal,
    with_gate,
)

pytestmark = pytest.mark.unit

API = "https://api.robinhood.com"
APPROVE_ALL = f"{APPROVAL_WORD}\n" * 20
OPTION_ORDERS_ONLY = selecting({GateSection.OPTION_ORDERS}, "--only")
REFUSED_FIELD = "price"

XSP_SPREAD = "XSP debit spread"
CONTROL = "SPX debit spread on the tick"
OFF_TICK = "SPX debit spread off the tick"
SCHEDULE = "SPX debit spread at $3.05"
SPREADS = (XSP_SPREAD, CONTROL, OFF_TICK, SCHEDULE)
NOT_LEVEL_3 = "skipped, gate account not margin at option_level_3 ({}, {})"
CONTROL_NOT_RESTED = "skipped, the on-tick control didn't rest with its price kept"
RESTED = "rested (state confirmed), cancel confirmed, price kept: {}"
REFUSED = "rejected, RequestRefusedError, status 400"
MIN_TICK_DETAIL = "Price does not satisfy the min tick value."
"""The reason Robinhood gave for refusing the off-tick spread's POST in a live run."""

CONFIRMED = {"state": "confirmed", "processed_quantity": "0"}
CANCELLED = {"state": "cancelled", "processed_quantity": "0"}
HELD = [CONFIRMED] * (FINAL_GATE_HOLD_READS + 1)
"""A spread's reads through its hold and its cancel's own re-read, all resting."""


def state(word: str | None, **fields: object) -> dict[str, object]:
    return {"state": word, "processed_quantity": "0", **fields}


@dataclass(frozen=True)
class Ran(FinalGateRun):
    """One run: its collaborators, how it ended, and the scenario it ran."""

    ended: Ended
    scenario: FinalGateScenario

    def unanswered(self, name: str) -> bool:
        """Whether ``name``'s step is listed as not run, which keeps the passing tag."""
        return name in self.ended.not_run

    def after_step(self, name: str) -> str:
        """The line after ``name``'s step line, outside the screens."""
        outside = self.outside
        return outside[outside.index(f"{name}: {self.outcome(name)}") + 1]


def start(
    setup_factory: FinalGateFactory,
    scenario_factory: FinalGateScenarioFactory,
    typed: str = APPROVE_ALL,
    **overrides: Any,
) -> Ran:
    scenario = scenario_factory(**overrides)
    setup = setup_factory(typed, confirm=APPROVAL_WORD)
    arguments = dataclasses.replace(scenario.arguments, selection=OPTION_ORDERS_ONLY)
    ended = run_ended(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)
    return Ran(setup, ended.code, ended, scenario)


def sent_legs(body: Mapping[str, Any]) -> set[str]:
    return {str(leg["option"]) for leg in body["legs"]}


def spx_url(option_id: str) -> str:
    return f"{API}/options/instruments/{option_id}/"


@pytest.mark.parametrize(
    ("gate", "words"),
    [
        pytest.param(
            {"type": "cash", "effective_option_level": "option_level_2"},
            ("cash", "option_level_2"),
            id="cash-level-2",
        ),
        pytest.param(
            {"type": "cash", "effective_option_level": "option_level_3"},
            ("cash", "option_level_3"),
            id="cash-level-3",
        ),
        pytest.param(
            {"effective_option_level": None}, ("margin", "no options level"), id="margin-no-level"
        ),
        pytest.param(
            {"effective_option_level": "option_level3"},
            ("margin", "option_level3"),
            id="margin-misspelled",
        ),
        pytest.param(
            {"effective_option_level": "option_level_2"},
            ("margin", "option_level_2"),
            id="margin-level-2",
        ),
    ],
)
def test_below_margin_level_3_no_spread_is_sent_and_each_keeps_the_tag(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    gate: dict[str, Any],
    words: tuple[str, str],
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, accounts=with_gate(**gate))

    for name in SPREADS:
        assert ran.outcome(name) == NOT_LEVEL_3.format(*words), name
        assert not ran.screened(name)
        assert placed(http, name) == []
        assert ran.unanswered(name), name
    # THEN no spread leg is picked, and the run passes, its single-leg XSP orders placed
    assert not any(call.request.url.params.get("symbol") == "SPX" for call in http.calls)
    assert not any(line.startswith("SPX off-tick spread") for line in ran.confirmation)
    assert not any(line.startswith("XSP spread option") for line in ran.confirmation)
    assert ran.outcome("XSP buy limit") == "rested (state confirmed), cancel confirmed"
    assert ran.code == 0


def test_on_margin_level_3_the_four_spreads_rest_in_order_and_answer(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    for name in SPREADS:
        assert ran.outcome(name) == RESTED.format("yes"), name
        assert not ran.unanswered(name), name
        assert ran.scenario.order_ids[name] in cancelled_ids(http), name
    names = [line.split(": ", 1)[0] for line in ran.outside]
    assert names.index(XSP_SPREAD) < names.index(CONTROL) < names.index(OFF_TICK)
    assert names.index(OFF_TICK) < names.index(SCHEDULE)
    ((control,), (off_tick,)) = placed(http, CONTROL), placed(http, OFF_TICK)
    assert sent_legs(control) == sent_legs(off_tick) == {spx_url(i) for i in FINAL_GATE_SPX_IDS}
    assert (control["price"], off_tick["price"]) == ("0.05", "0.09")
    # 0.09 is off the five-cent ticks, which Robinhood may re-price it to: the hold may reach 0.10
    assert "most it can cost: 10.000000" in ran.lines[ran.lines.index(f"step: {OFF_TICK}") :]
    for name in SPREADS:
        screen = ran.lines[ran.lines.index(f"step: {name}") :]
        screen = screen[: screen.index(SCREEN_CLOSE)]
        assert "it is held for 30 seconds after it rests, then cancelled" in screen, name
        assert "it is cancelled at once after it rests" not in screen, name
    assert ran.ended.not_run == ()
    assert ran.code == 0


def test_the_spx_legs_and_the_why_are_on_the_confirmation_screen(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    why = (
        "the narrowest strike gap whose spread prices off and above the legs' and the "
        "multi-leg tick at a cost of at most $100, also with each leg's quote moved against "
        "it by its bid-ask width, at least a cent"
    )
    assert (
        f"SPX spread bought leg: SPX 2026-01-16 call 5800, bid 0.30, ask 0.32 ({why})"
        in ran.confirmation
    )
    assert (
        f"SPX spread sold leg: SPX 2026-01-16 call 5805, bid 0.10, ask 0.12 ({why})"
        in ran.confirmation
    )
    at_schedule = (
        "the narrowest strike gap at which $3.05, a net price on the multi-leg tick and off each "
        "leg's tick, and $3.10, the price it may be re-priced to, are at most half the spread's "
        "bid, at a cost of at most $310.00, also with each leg's quote moved against it by its "
        "bid-ask width, at least a cent"
    )
    assert (
        "SPX $3.05 spread bought leg: SPX 2026-01-16 call 5700, bid 110.00, ask 110.20 "
        f"({at_schedule})" in ran.confirmation
    )
    assert (
        "SPX $3.05 spread sold leg: SPX 2026-01-16 call 5710, bid 100.00, ask 100.20 "
        f"({at_schedule})" in ran.confirmation
    )


def test_a_spread_waits_out_unconfirmed_and_queued_then_holds_and_rests(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # The wait's last read is the first that rests; the hold's reads follow it
    reads = [state("unconfirmed"), state("queued"), CONFIRMED, *HELD, CANCELLED]
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        answers={CONTROL: state("unconfirmed")},
        order_reads={CONTROL: reads},
    )

    assert ran.outcome(CONTROL) == RESTED.format("yes")
    assert ran.outcome(OFF_TICK) == RESTED.format("yes")


WAIT_READS = STATE_WAIT_SECONDS // POLL_SECONDS
"""The re-reads of a wait that ends with the order still waiting."""


@pytest.mark.parametrize(
    ("answer", "reads", "line"),
    [
        pytest.param(
            "queued",
            [*[state("queued")] * (WAIT_READS + 1), CANCELLED],
            "state queued when its wait ended",
            id="waiting-at-the-end",
        ),
        pytest.param(
            "pending",
            [state("pending"), CANCELLED],
            "state pending when its wait ended",
            id="another-word",
        ),
        pytest.param(
            "confirmed",
            [CONFIRMED, state("queued"), state("queued"), CANCELLED],
            "state queued during the hold",
            id="during-the-hold",
        ),
        pytest.param(
            "confirmed",
            [*HELD[:-1], state("queued"), CANCELLED],
            "state queued at the cancel",
            id="at-the-cancel",
        ),
        pytest.param(
            "confirmed",
            [*HELD[:-1], state(None), CANCELLED],
            "state none at the cancel",
            id="no-word-at-the-cancel",
        ),
    ],
)
def test_a_spread_in_another_open_state_is_cancelled_and_leaves_its_question_open(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    answer: str,
    reads: list[dict[str, object]],
    line: str,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        answers={XSP_SPREAD: state(answer)},
        order_reads={XSP_SPREAD: reads},
    )

    assert ran.outcome(XSP_SPREAD) == f"{line}, price kept: yes"
    assert ran.unanswered(XSP_SPREAD)
    assert ran.scenario.order_ids[XSP_SPREAD] in cancelled_ids(http)
    assert not any(row.startswith("still open") for row in ran.outside)


def test_the_wait_and_the_hold_poll_on_the_fake_clock(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        answers={XSP_SPREAD: state("queued")},
        order_reads={XSP_SPREAD: [state("queued"), CONFIRMED, *HELD, CANCELLED]},
    )

    assert ran.outcome(XSP_SPREAD) == RESTED.format("yes")
    # A wait poll after each queued state, the answer's and the first read's, then each
    # spread's hold
    hold_polls = HOLD_SECONDS // POLL_SECONDS
    assert ran.setup.clock.waits == [POLL_SECONDS] * (2 + len(SPREADS) * hold_polls)


@pytest.mark.parametrize("name", SPREADS)
@pytest.mark.parametrize(
    ("word", "line"),
    [
        pytest.param("rejected", "placed, then rejected", id="rejected"),
        pytest.param("failed", "placed, then failed", id="failed"),
        pytest.param("cancelled", "placed, then cancelled by Robinhood", id="cancelled"),
    ],
)
def test_a_placement_answer_robinhood_ended_is_a_line_with_no_price_word_and_no_stop(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    name: str,
    word: str,
    line: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, answers={name: state(word)})

    assert ran.outcome(name) == line
    assert ran.scenario.order_ids[name] not in cancelled_ids(http)
    assert not any(row.startswith(("still open", "stopped at")) for row in ran.outside)
    answers = name == OFF_TICK and word == "rejected"
    assert ran.unanswered(name) is not answers
    if name == XSP_SPREAD:
        # The SPX spreads still run after an XSP spread Robinhood ended
        assert ran.outcome(CONTROL) == RESTED.format("yes")
    if name == CONTROL:
        assert ran.outcome(OFF_TICK) == ran.outcome(SCHEDULE) == CONTROL_NOT_RESTED
    assert ran.code == 0


@pytest.mark.parametrize(
    ("reads", "line"),
    [
        pytest.param(
            [CONFIRMED, state("rejected")],
            "placed, then rejected, price kept: yes",
            id="in-the-hold",
        ),
        pytest.param(
            [CONFIRMED, state("failed")],
            "placed, then failed, price kept: yes",
            id="failed-in-the-hold",
        ),
        pytest.param(
            [CONFIRMED, state("cancelled")],
            "placed, then cancelled by Robinhood, price kept: yes",
            id="cancelled-in-the-hold",
        ),
        pytest.param(
            [*[state("queued")] * WAIT_READS, state("rejected")],
            "placed, then rejected, price kept: yes",
            id="the-cancels-re-read-decides",
        ),
        pytest.param(
            [*HELD, state("rejected")],
            "placed, then rejected after the cancel was sent, price kept: yes",
            id="after-the-cancel",
        ),
        pytest.param(
            [*HELD, state("failed")],
            "placed, then failed after the cancel was sent, price kept: yes",
            id="failed-after-the-cancel",
        ),
    ],
)
def test_robinhood_ending_a_spread_at_any_read_is_a_line_and_takes_it_off_the_open_list(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    reads: list[dict[str, object]],
    line: str,
) -> None:
    answer = {XSP_SPREAD: state("queued")} if reads[0]["state"] == "queued" else {}
    ran = start(
        final_gate_setup, final_gate_scenario, answers=answer, order_reads={XSP_SPREAD: reads}
    )

    assert ran.outcome(XSP_SPREAD) == line
    assert ran.unanswered(XSP_SPREAD)
    assert not any(row.startswith(("still open", "stopped at")) for row in ran.outside)
    assert ran.outcome(CONTROL) == RESTED.format("yes")


def test_an_off_tick_rejection_after_the_cancel_leaves_the_step_open(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(
        final_gate_setup, final_gate_scenario, order_reads={OFF_TICK: [*HELD, state("rejected")]}
    )

    assert ran.outcome(OFF_TICK) == (
        "placed, then rejected after the cancel was sent, price kept: yes"
    )
    assert ran.unanswered(OFF_TICK)


@pytest.mark.parametrize(
    ("answer", "read", "kept"),
    [
        pytest.param({}, {}, "yes", id="both-the-price-sent"),
        pytest.param({"price": "0.10"}, {}, "no", id="the-answer-repriced"),
        pytest.param({}, {"price": "0.10"}, "no", id="the-re-read-repriced"),
        pytest.param({"price": None}, {}, "unknown", id="no-price-in-the-answer"),
        pytest.param({}, {"price": None}, "unknown", id="no-price-in-the-re-read"),
    ],
)
def test_the_off_tick_line_names_whether_the_price_was_kept_and_only_unknown_stays_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    answer: dict[str, object],
    read: dict[str, object],
    kept: str,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        answers={OFF_TICK: {**CONFIRMED, **answer}},
        order_reads={OFF_TICK: [*[{**CONFIRMED, **read}] * len(HELD), {**CANCELLED, **read}]},
    )

    assert ran.outcome(OFF_TICK) == RESTED.format(kept)
    assert ran.unanswered(OFF_TICK) is (kept == "unknown")


@pytest.mark.parametrize("kept", ["no", "unknown"])
def test_a_control_whose_price_isnt_shown_kept_leaves_the_off_tick_spread_unsent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    kept: str,
) -> None:
    price = "0.10" if kept == "no" else None
    ran = start(
        final_gate_setup, final_gate_scenario, answers={CONTROL: {**CONFIRMED, "price": price}}
    )

    assert ran.outcome(CONTROL) == RESTED.format(kept)
    assert ran.unanswered(CONTROL)
    assert ran.outcome(OFF_TICK) == CONTROL_NOT_RESTED
    assert placed(http, OFF_TICK) == []


@pytest.mark.parametrize("kept", ["no", "unknown"])
def test_the_xsp_spreads_rest_answers_whatever_its_price_word(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    kept: str,
) -> None:
    price = "0.01" if kept == "no" else None
    ran = start(
        final_gate_setup, final_gate_scenario, answers={XSP_SPREAD: {**CONFIRMED, "price": price}}
    )

    assert ran.outcome(XSP_SPREAD) == RESTED.format(kept)
    assert not ran.unanswered(XSP_SPREAD)


@pytest.mark.parametrize(
    ("word", "filled", "cause", "lists"),
    [
        pytest.param(
            "cancelled",
            "1",
            "partly filled",
            ["still open", "round trip unfinished"],
            id="cancelled-filled",
        ),
        pytest.param(
            "rejected",
            "1",
            "partly filled",
            ["still open", "round trip unfinished"],
            id="rejected-filled",
        ),
        pytest.param("filled", "1", "filled", ["round trip unfinished"], id="filled"),
    ],
)
def test_a_filled_quantity_outranks_the_state_word_and_stops_the_run(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    word: str,
    filled: str,
    cause: str,
    lists: list[str],
) -> None:
    try:
        ran = start(
            final_gate_setup,
            final_gate_scenario,
            order_reads={XSP_SPREAD: [CONFIRMED, state(word, processed_quantity=filled)]},
        )
    except Exception as error:
        pytest.fail(f"the run crashed on the fill instead of stopping on it: {error!r}")

    tail = ran.outside[-1 - len(lists) :]
    assert tail[0] == f"stopped at {XSP_SPREAD}: {cause}"
    assert [line.split(":", 1)[0] for line in tail[1:]] == lists
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param(
            {"answers": {CONTROL: refusal(REFUSED_FIELD, 503)}}, id="a-5xx-after-the-post"
        ),
        pytest.param({"cancels": {CONTROL: httpx2.ReadTimeout("planted")}}, id="a-failed-cancel"),
    ],
)
def test_any_other_failure_of_a_spread_stops_the_run_with_it_listed_open(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    overrides: dict[str, Any],
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, **overrides)

    assert ran.outside[-2].startswith(f"stopped at {CONTROL}: ")
    assert ran.outside[-1] == f"still open: {CONTROL}"
    assert ran.outcome(OFF_TICK) is None
    assert ran.code == FAILED_EXIT


@pytest.mark.parametrize("name", SPREADS)
def test_a_4xx_refusal_of_a_spreads_post_is_a_line_with_its_reason_and_no_stop(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    name: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, answers={name: refusal(REFUSED_FIELD)})

    assert ran.outcome(name) == REFUSED
    assert ran.after_step(name) == masked_reason(REFUSED_FIELD)
    assert ran.unanswered(name)
    assert len(placed(http, name)) == 1
    assert not any(row.startswith(("still open", "stopped at")) for row in ran.outside)
    later = SPREADS[SPREADS.index(name) + 1 :]
    if name in {XSP_SPREAD, OFF_TICK}:
        assert [ran.outcome(step) for step in later] == [RESTED.format("yes")] * len(later)
    if name == CONTROL:
        assert ran.outcome(OFF_TICK) == ran.outcome(SCHEDULE) == CONTROL_NOT_RESTED
    assert ran.code == 0


@pytest.mark.parametrize(
    ("detail", "answered"),
    [
        pytest.param(MIN_TICK_DETAIL, True, id="the-min-tick"),
        pytest.param(MIN_TICK_DETAIL.upper(), True, id="the-min-tick-in-capitals"),
        pytest.param("Not enough buying power.", False, id="buying-power"),
        pytest.param("Price does not satisfy the tick size.", False, id="the-tick-reworded"),
    ],
)
def test_the_off_tick_posts_refusal_answers_only_when_its_reason_names_the_min_tick(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    detail: str,
    answered: bool,
) -> None:
    refused = FinalGateRefusal(400, {"detail": detail})
    ran = start(final_gate_setup, final_gate_scenario, answers={OFF_TICK: refused})

    assert ran.outcome(OFF_TICK) == REFUSED
    assert ran.after_step(OFF_TICK) == f"reason: detail: {detail}"
    assert ran.unanswered(OFF_TICK) is not answered
    assert not any(row.startswith(("still open", "stopped at")) for row in ran.outside)
    assert ran.code == 0


@pytest.mark.parametrize("name", [XSP_SPREAD, CONTROL])
def test_a_min_tick_refusal_of_the_xsp_spread_or_the_control_leaves_it_open(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory, name: str
) -> None:
    refused = FinalGateRefusal(400, {"detail": MIN_TICK_DETAIL})
    ran = start(final_gate_setup, final_gate_scenario, answers={name: refused})

    assert ran.outcome(name) == REFUSED
    assert ran.unanswered(name)


# Each step's legs read again at its send at a spread bid of 2.90: the price, about 1.45,
# costs some $145, over the $100 cap. The off-tick step's legs move only after the control's
# own send read them, so the control rests first.
_REQUOTED = (("5.00", "5.10"), ("2.00", "2.10"))


class _Requote(NamedTuple):
    name: str
    legs: tuple[str, str]
    unmoved_reads: int
    """How many of each leg's single reads keep the scenario's quote."""
    held_back: tuple[str, ...]


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            _Requote(XSP_SPREAD, (FINAL_GATE_XSP_ID, FINAL_GATE_XSP_SPREAD_ID), 0, ()), id="xsp"
        ),
        pytest.param(_Requote(CONTROL, FINAL_GATE_SPX_IDS, 0, (OFF_TICK, SCHEDULE)), id="control"),
        pytest.param(_Requote(OFF_TICK, FINAL_GATE_SPX_IDS, 1, ()), id="off-tick"),
    ],
)
def test_a_spread_requoted_above_its_cost_cap_at_the_send_is_skipped_and_nothing_sent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    case: _Requote,
) -> None:
    # GIVEN the step's legs picked as the scenario quotes them, then read again at its send at
    # a spread bid of 2.90
    moved = dict(zip(case.legs, _REQUOTED, strict=True))
    reads: dict[str, int] = {}
    scenario = final_gate_scenario()
    handle = http.handle

    def requoted(request: httpx2.Request) -> httpx2.Response:
        answer = handle(request)
        if not request.url.path.endswith("/marketdata/options/"):
            return answer
        results = answer.json()["results"]
        if len(results) != 1 or results[0]["instrument_id"] not in moved:
            return answer
        option_id = results[0]["instrument_id"]
        reads[option_id] = reads.get(option_id, 0) + 1
        if reads[option_id] <= case.unmoved_reads:
            return answer
        bid, ask = moved[option_id]
        return httpx2.Response(
            200, json={"results": [{**results[0], "bid_price": bid, "ask_price": ask}]}
        )

    monkeypatch.setattr(http, "handle", requoted)
    setup = final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD)
    arguments = dataclasses.replace(scenario.arguments, selection=OPTION_ORDERS_ONLY)

    # WHEN the run reaches the step
    ended = run_ended(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    # THEN the step is skipped before its screen, nothing is sent, and the steps after the
    # control wait when it is the control
    ran = Ran(setup, ended.code, ended, scenario)
    assert ran.outcome(case.name) == "skipped, costs more than $100"
    assert not ran.screened(case.name)
    assert placed(http, case.name) == []
    for later in case.held_back:
        assert ran.outcome(later) == CONTROL_NOT_RESTED


def test_the_schedule_spread_whose_leg_multiplier_rises_at_the_send_is_skipped_over_its_cap(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # GIVEN the $3.05 legs picked at a multiplier of 100, then read at its send at 101: $3.10
    # held times 101 is over the $310 cap
    scenario = final_gate_scenario()
    handle = http.handle
    records = {f"/options/instruments/{option_id}/" for option_id in FINAL_GATE_SPX_DEEP_IDS}

    def raised(request: httpx2.Request) -> httpx2.Response:
        answer = handle(request)
        if request.method != "GET" or request.url.path not in records:
            return answer
        return httpx2.Response(200, json={**answer.json(), "trade_value_multiplier": "101.0000"})

    monkeypatch.setattr(http, "handle", raised)
    setup = final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD)
    arguments = dataclasses.replace(scenario.arguments, selection=OPTION_ORDERS_ONLY)

    ended = run_ended(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    ran = Ran(setup, ended.code, ended, scenario)
    assert ran.outcome(SCHEDULE) == "skipped, costs more than $310.00"
    assert not ran.screened(SCHEDULE)
    assert placed(http, SCHEDULE) == []


def test_the_spx_steps_need_no_xsp_pick(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    scenario = final_gate_scenario(
        option_quotes={"0e000002-0000-4000-8000-0000000000e2": (None, None)}
    )
    setup = final_gate_setup(APPROVE_ALL, confirm=APPROVAL_WORD)
    arguments = dataclasses.replace(
        scenario.arguments,
        selection=OPTION_ORDERS_ONLY,
        xsp_option_id=None,
        xsp_spread_option_id=None,
    )

    ended = run_ended(arguments, client=setup.client, gate=setup.gate, clock=setup.clock)

    ran = Ran(setup, ended.code, ended, scenario)
    xsp_buy = ran.outcome("XSP buy limit")
    assert xsp_buy is not None
    assert xsp_buy.startswith("skipped, no usable contract")
    assert ran.outcome(CONTROL) == RESTED.format("yes")
    assert ran.outcome(OFF_TICK) == RESTED.format("yes")


def test_the_xsp_buy_limits_rejection_ends_the_spx_steps_too(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        answers={"XSP buy limit": refusal(REFUSED_FIELD, 403)},
    )

    for name in (CONTROL, OFF_TICK, SCHEDULE):
        assert ran.outcome(name) is None, name
        assert name in ran.ended.not_run, name
    assert ran.code == 0


def test_the_off_tick_spread_short_of_cash_for_its_own_debit_is_skipped(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN settled cash of 7.00: the control's 5.00 is covered, the off-tick spread's 9.00 not
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        accounts=with_gate(cash="7.00", unsettled_funds="0.00"),
    )

    assert ran.outcome(CONTROL) == RESTED.format("yes")
    assert ran.outcome(OFF_TICK) == "skipped, settled cash short"
    assert ran.unanswered(OFF_TICK)


def test_an_off_tick_spread_declined_after_a_qualifying_control_keeps_the_tag(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    # GIVEN every screen approved but the off-tick spread's, which the equity option, the XSP
    # orders, the XSP spread and the control come before
    screens = 8
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        f"{APPROVAL_WORD}\n" * (screens - 1) + "no\n",
    )

    assert ran.outcome(CONTROL) == RESTED.format("yes")
    assert ran.outcome(OFF_TICK) == "declined"
    assert ran.unanswered(OFF_TICK)


def test_the_legs_come_from_spxw_under_the_spx_symbol_when_no_spx_call_is_tradable(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    every_spx_call = (*FINAL_GATE_SPX_IDS, *FINAL_GATE_SPX_DEEP_IDS)
    untradable = {option_id: {"rhs_tradability": "untradable"} for option_id in every_spx_call}
    ran = start(final_gate_setup, final_gate_scenario, options=untradable)

    (off_tick,) = placed(http, OFF_TICK)
    assert sent_legs(off_tick) == {spx_url(i) for i in FINAL_GATE_SPXW_IDS}
    assert ran.outcome(OFF_TICK) == RESTED.format("yes")
    (at_schedule,) = placed(http, SCHEDULE)
    assert sent_legs(at_schedule) == {spx_url(i) for i in FINAL_GATE_SPXW_DEEP_IDS}


def test_the_series_constant_set_to_spxw_sends_spxw_legs_under_the_spx_symbol(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(picks, "SPX_LEGS_SERIES", "SPXW")
    start(final_gate_setup, final_gate_scenario)

    (control,) = placed(http, CONTROL)
    assert sent_legs(control) == {spx_url(i) for i in FINAL_GATE_SPXW_IDS}
    chain_reads = [
        call.request.url.params.get("chain_symbol")
        for call in http.calls
        if "/options/instruments/" in call.request.url.path
    ]
    assert "SPX" in chain_reads


def test_with_no_tradable_index_call_the_spx_steps_skip_naming_why(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    every_call = (
        *FINAL_GATE_SPX_IDS,
        *FINAL_GATE_SPX_DEEP_IDS,
        *FINAL_GATE_SPXW_IDS,
        *FINAL_GATE_SPXW_DEEP_IDS,
    )
    untradable = {option_id: {"tradability": "untradable"} for option_id in every_call}
    ran = start(final_gate_setup, final_gate_scenario, options=untradable)

    reason = "skipped, no usable contract: no tradable index pair"
    assert ran.outcome(CONTROL) == reason
    assert ran.outcome(OFF_TICK) == reason
    assert ran.outcome(SCHEDULE) == reason
    assert ran.unanswered(OFF_TICK)
    assert ran.unanswered(SCHEDULE)


def test_the_spx_pick_reads_spxs_own_chain(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    start(final_gate_setup, final_gate_scenario)

    searched = {
        call.request.url.params.get("chain_id")
        for call in http.calls
        if call.request.url.path == "/options/instruments/" and call.request.method == "GET"
    }
    assert FINAL_GATE_SPX_CHAIN_ID in searched


def test_an_xsp_order_rests_on_any_open_state_and_names_its_word(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        answers={"XSP buy limit by contract": state("queued")},
        rereads={
            "XSP buy limit by contract": [
                state("queued"),
                state("pending"),
                state("pending"),
                CANCELLED,
            ]
        },
        before_cancel={"XSP buy limit by contract": {"state": "queued"}},
    )

    assert ran.outcome("XSP buy limit by contract") == "rested (state pending), cancel confirmed"


def test_an_xsp_orders_rejection_before_its_cancel_stops_naming_the_word(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        before_cancel={"XSP buy limit by contract": {"state": "rejected"}},
    )

    assert ran.outside[-1] == "stopped at XSP buy limit by contract: rejected"
    assert ran.code == FAILED_EXIT


def test_the_schedule_spread_sends_three_oh_five_on_its_own_deep_legs_and_answers(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario)

    (sent,) = placed(http, SCHEDULE)
    assert sent["price"] == "3.05"
    assert sent_legs(sent) == {spx_url(i) for i in FINAL_GATE_SPX_DEEP_IDS}
    screen = ran.lines[ran.lines.index(f"step: {SCHEDULE}") :]
    screen = screen[: screen.index(SCREEN_CLOSE)]
    # Robinhood may re-price $3.05 to the legs' ten-cent tick: the hold may reach $3.10
    assert "most it can cost: 310.000000" in screen
    assert "it is held for 30 seconds after it rests, then cancelled" in screen
    assert ran.outcome(SCHEDULE) == RESTED.format("yes")
    assert not ran.unanswered(SCHEDULE)
    assert ran.scenario.order_ids[SCHEDULE] in cancelled_ids(http)


@pytest.mark.parametrize(
    ("cash", "sent"),
    [
        pytest.param("310.00", True, id="settled-cash-covers-its-hold"),
        pytest.param("309.99", False, id="a-cent-short"),
    ],
)
def test_the_schedule_spread_needs_settled_cash_for_its_whole_debit(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
    cash: str,
    sent: bool,
) -> None:
    ran = start(
        final_gate_setup,
        final_gate_scenario,
        accounts=with_gate(cash=cash, unsettled_funds="0.00"),
    )

    assert ran.outcome(CONTROL) == ran.outcome(OFF_TICK) == RESTED.format("yes")
    if sent:
        assert ran.outcome(SCHEDULE) == RESTED.format("yes")
    else:
        assert ran.outcome(SCHEDULE) == "skipped, settled cash short"
        assert ran.unanswered(SCHEDULE)
        assert not ran.screened(SCHEDULE)
    assert len(placed(http, SCHEDULE)) == int(sent)


def test_a_control_not_rested_leaves_the_schedule_spread_unsent(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    ran = start(
        final_gate_setup, final_gate_scenario, answers={CONTROL: {**CONFIRMED, "price": "0.10"}}
    )

    assert ran.outcome(SCHEDULE) == CONTROL_NOT_RESTED
    assert ran.unanswered(SCHEDULE)
    assert placed(http, SCHEDULE) == []


def test_the_off_tick_spreads_refusal_doesnt_hold_back_the_schedule_spread(
    final_gate_setup: FinalGateFactory, final_gate_scenario: FinalGateScenarioFactory
) -> None:
    refused = FinalGateRefusal(400, {"detail": MIN_TICK_DETAIL})
    ran = start(final_gate_setup, final_gate_scenario, answers={OFF_TICK: refused})

    assert ran.outcome(OFF_TICK) == REFUSED
    assert ran.outcome(SCHEDULE) == RESTED.format("yes")


@pytest.mark.parametrize(
    ("answer", "kept"),
    [
        pytest.param({}, "yes", id="taken-on-the-multi-leg-tick"),
        pytest.param({"price": "3.10"}, "no", id="repriced-onto-the-legs-tick"),
        pytest.param({"price": None}, "unknown", id="no-price-shown"),
    ],
)
def test_the_schedule_spreads_rest_answers_when_its_price_word_is_read(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    answer: dict[str, object],
    kept: str,
) -> None:
    ran = start(final_gate_setup, final_gate_scenario, answers={SCHEDULE: {**CONFIRMED, **answer}})

    assert ran.outcome(SCHEDULE) == RESTED.format(kept)
    assert ran.unanswered(SCHEDULE) is (kept == "unknown")


@pytest.mark.parametrize(
    ("detail", "answered"),
    [
        pytest.param(MIN_TICK_DETAIL, True, id="the-min-tick"),
        pytest.param("Not enough buying power.", False, id="buying-power"),
    ],
)
def test_the_schedule_spreads_post_refusal_answers_only_when_its_reason_names_the_min_tick(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    detail: str,
    answered: bool,
) -> None:
    refused = FinalGateRefusal(400, {"detail": detail})
    ran = start(final_gate_setup, final_gate_scenario, answers={SCHEDULE: refused})

    assert ran.outcome(SCHEDULE) == REFUSED
    assert ran.after_step(SCHEDULE) == f"reason: detail: {detail}"
    assert ran.unanswered(SCHEDULE) is not answered
    assert ran.code == 0


def test_deep_legs_over_the_schedule_cost_cap_pick_no_schedule_pair(
    final_gate_setup: FinalGateFactory,
    final_gate_scenario: FinalGateScenarioFactory,
    http: HttpMock,
) -> None:
    # GIVEN a multiplier of 101 on both deep calls, the only ones a $3.05 spread can buy: it
    # would cost $308.05
    over = {key: {"trade_value_multiplier": "101.0000"} for key in FINAL_GATE_SPX_DEEP_IDS}
    ran = start(final_gate_setup, final_gate_scenario, options=over)

    assert ran.outcome(SCHEDULE) == (
        "skipped, no usable contract: no pair of the expiration prices a spread at $3.05 on "
        "the multi-leg tick and off each leg's tick at most $310.00, also with each leg's "
        "quote moved against it by its bid-ask width, at least a cent"
    )
    assert placed(http, SCHEDULE) == []
    assert ran.outcome(OFF_TICK) == RESTED.format("yes")
