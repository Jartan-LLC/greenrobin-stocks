"""The final-gate run sheet, offline: its steps against the tool's step table, and its content.

The tool reads nothing from the run sheet, so only its ``## Steps`` section is compared, up to
the next ``##`` heading: a section appended after it changes no step. The pick thresholds it
gives are compared with the constants that hold them. The file is read inside each test,
never at import.
"""

import re
from pathlib import Path

import pytest

from tests.integration.final_gate.command import parse_arguments
from tests.integration.final_gate.internal_transfer import READ_BACK_SECONDS
from tests.integration.final_gate.picks import COST_CAP, DAYS_OUT, MIN_BID, SCHEDULE_COST_CAP
from tests.integration.final_gate.safeguards import (
    STOP_TICKS,
)
from tests.integration.final_gate.spread_prices import (
    SCHEDULE_HELD_PRICE,
)
from tests.integration.final_gate.spreads import HOLD_SECONDS, STATE_WAIT_SECONDS
from tests.integration.final_gate.steps import (
    DEPOSIT,
    INTERNAL_TRANSFER,
    PRODUCT_ORDER,
    STEPS,
    WITHDRAWAL,
    XSP_BUY,
    Section,
    Step,
)
from tests.integration.final_gate.transfer_day import INTERNAL_TRANSFERS_A_DAY

pytestmark = pytest.mark.unit

RUN_SHEET = Path(__file__).with_name("final_gate_run_sheet.md")
STEPS_HEADING = "## Steps"
CRYPTO_GATES_HEADING = "## The crypto gates"
ITEM_PREFIX = "- "
NAME_END = " — "
NESTED_LABELS = ("Purpose:", "Safeguard:", "Session:", "Expected answer:")

NAMED_TERMS = (
    "#44",
    "#46",
    "#47",
    "#90",
    "tax-lot limit sell",
    "XSP buy limit",
    "product order",
    "$1 deposit",
    "account_id",
)

CRYPTO_GATES_IN_ORDER = (
    "crypto-section-alone run",
    "the owner opens the crypto account",
    "the full final gate",
)
"""The gates' order: #90's proof alone first, then the account, then the full gate."""


def read_run_sheet() -> str:
    return RUN_SHEET.read_text(encoding="utf-8")


def section(text: str, heading: str) -> list[str]:
    """The lines under ``heading``, up to the next ``##`` heading or the end of the file."""
    lines = text.splitlines()
    start = lines.index(heading) + 1
    end = next(
        (index for index in range(start, len(lines)) if lines[index].startswith("## ")),
        len(lines),
    )
    return lines[start:end]


def step_items(text: str) -> list[tuple[str, list[str]]]:
    """Each top-level item of the Steps section: its name and the lines nested under it."""
    items: list[tuple[str, list[str]]] = []
    for line in section(text, STEPS_HEADING):
        if line.startswith(ITEM_PREFIX):
            name = line.removeprefix(ITEM_PREFIX).split(NAME_END, 1)[0]
            items.append((name, []))
        elif items and line.startswith(" "):
            items[-1][1].append(line)
    return items


def step_names(text: str) -> list[str]:
    return [name for name, _ in step_items(text)]


def names_term(text: str, term: str) -> bool:
    """Whether ``text`` holds ``term`` as a whole term, not inside a longer one."""
    return re.search(rf"(?<![\w-]){re.escape(term)}(?![\w-])", text) is not None


def defined_options(capsys: pytest.CaptureFixture[str]) -> set[str]:
    """Every option ``parse_arguments`` defines, read from its help, ``--help`` apart."""
    with pytest.raises(SystemExit):
        parse_arguments(["--help"])
    return set(re.findall(r"--[a-z][a-z-]*", capsys.readouterr().out)) - {"--help"}


def test_the_steps_section_lists_the_tools_steps_by_name_in_its_order() -> None:
    assert step_names(read_run_sheet()) == [step.name for step in STEPS]


def test_the_transfers_sit_between_the_product_step_and_the_closing_xsp_orders() -> None:
    names = step_names(read_run_sheet())

    deposit = names.index(DEPOSIT.name)
    assert names[deposit - 1] == PRODUCT_ORDER.name
    assert names[deposit + 1] == WITHDRAWAL.name
    assert names[deposit + 2] == INTERNAL_TRANSFER.name
    assert names[deposit + 3] == XSP_BUY.name
    assert names[deposit + 3 :] == [
        step.name for step in STEPS if step.section is Section.INDEX_OPTIONS
    ]


def test_a_section_appended_after_the_steps_changes_no_step() -> None:
    # GIVEN the run sheet with a later section whose top-level items aren't steps
    text = read_run_sheet()
    appended = f"{text}\n## A later section\n\n- not a step — appended later\n"

    # THEN the Steps section still gives the tool's steps, and only them
    assert step_names(appended) == step_names(text) == [step.name for step in STEPS]


@pytest.mark.parametrize("step", STEPS, ids=lambda step: step.name)
def test_each_step_has_its_purpose_safeguard_session_and_expected_answer(step: Step) -> None:
    nested = dict(step_items(read_run_sheet()))[step.name]

    for label in NESTED_LABELS:
        nested_line = rf"  - {re.escape(label)}(?: |$)"
        assert any(re.match(nested_line, line) for line in nested), label


@pytest.mark.parametrize(
    "threshold",
    [
        f"at least {DAYS_OUT} days out (`DAYS_OUT`)",
        f"at least ${MIN_BID} (`MIN_BID`)",
        f"at most ${COST_CAP} (`COST_CAP`)",
        f"at least {STOP_TICKS} ticks above the ask (`STOP_TICKS`)",
        f"at most ${SCHEDULE_COST_CAP.normalize():f} (`SCHEDULE_COST_CAP`)",
        f"at least ${2 * SCHEDULE_HELD_PRICE}, twice ${SCHEDULE_HELD_PRICE}",
    ],
)
def test_the_run_sheet_gives_each_pick_threshold_as_its_constant_holds_it(threshold: str) -> None:
    assert threshold in " ".join(read_run_sheet().split())


def test_the_run_sheet_gives_the_other_option_orders_cash_as_the_cost_cap() -> None:
    text = " ".join(read_run_sheet().split())

    (figure,) = re.findall(
        r"option orders other than the SPX debit spread at \$3\.05 each cost at most \$(\d+)", text
    )

    assert int(figure) == COST_CAP


def test_the_run_sheet_asks_for_a_few_dollars_more_settled_than_the_schedule_cap() -> None:
    figures = re.findall(r"about \$(\d+) settled", " ".join(read_run_sheet().split()))

    assert figures
    assert all(SCHEDULE_COST_CAP < int(about) <= SCHEDULE_COST_CAP + 10 for about in figures)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("STATE_WAIT_SECONDS", STATE_WAIT_SECONDS),
        ("HOLD_SECONDS", HOLD_SECONDS),
        ("INTERNAL_TRANSFERS_A_DAY", INTERNAL_TRANSFERS_A_DAY),
        ("READ_BACK_SECONDS", READ_BACK_SECONDS),
    ],
)
def test_the_run_sheet_gives_each_wait_and_limit_it_names_as_its_constant_holds_it(
    name: str, value: int
) -> None:
    named = re.findall(rf"(\d+) [a-z ]+ \(`{name}`\)", " ".join(read_run_sheet().split()))

    assert named
    assert set(named) == {str(value)}


def test_the_spreads_screen_note_gives_the_hold_as_its_constant_holds_it() -> None:
    assert f"held for {HOLD_SECONDS} seconds after it rests" in read_run_sheet()


@pytest.mark.parametrize("term", NAMED_TERMS)
def test_the_run_sheet_names_the_fixed_issues_the_step_labels_and_account_id(
    term: str,
) -> None:
    assert names_term(read_run_sheet(), term)


def test_the_run_sheet_names_every_option_the_command_defines(
    capsys: pytest.CaptureFixture[str],
) -> None:
    options = defined_options(capsys)
    text = read_run_sheet()

    assert "--only" in options
    assert [option for option in sorted(options) if not names_term(text, option)] == []


def test_the_crypto_gates_section_orders_the_gates_and_says_when_90_is_still_owed() -> None:
    # Wrapped prose: one space between words, whatever the line breaks and indents.
    gates = " ".join(" ".join(section(read_run_sheet(), CRYPTO_GATES_HEADING)).split())

    positions = [gates.find(gate) for gate in CRYPTO_GATES_IN_ORDER]
    assert -1 not in positions, positions
    assert positions == sorted(positions)
    assert "--only crypto" in gates
    assert "still owed" in gates
