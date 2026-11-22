"""The run-sheet's drift-check section, offline: where it sits and what it tells the owner.

Only the drift-check section is read, from its heading to the end of the file: the order steps
before it are checked by their own test. The file is read inside each test, never
at import.
"""

import re

import pytest

from tests.integration import drift_report, live_run
from tests.integration.setup_session import SETUP_COMMAND
from tests.integration.test_final_gate_run_sheet import STEPS_HEADING, read_run_sheet, section

pytestmark = pytest.mark.unit

DRIFT_HEADING = "## Drift check"

NAMED_TERMS = (
    "make drift-check",
    "make -C",
    "crontab",
    "owner's machine",
    "stored session",
    "never in CI",
    "names and counts",
    "not declared",
    "not received",
    "drift-check: ",
    SETUP_COMMAND,
)

EXIT_MEANINGS = (
    (0, ("passed or was skipped",)),
    (1, ("failed",)),
    (int(live_run.STOP_RETURNCODE), ("stopped", "interrupted run", "collection error")),
    (drift_report.NO_READ_EXIT, ("no read ran",)),
)
"""Each exit code the drift check can give, and the words of its meaning on its own line."""

CRONTAB_ENTRY = re.compile(r"^\s*(?:[\d*/,-]+\s+){5}make -C \S+ drift-check >> \S+ 2>&1$")
"""A five-field schedule running the target from the checkout and appending to a log."""


def drift_section() -> list[str]:
    return section(read_run_sheet(), DRIFT_HEADING)


def flattened(lines: list[str]) -> str:
    """Wrapped prose as one line: one space between words, whatever the breaks and indents."""
    return " ".join(" ".join(lines).split())


def exit_item(code: int) -> str:
    """The section's list item for ``code``, its wrapped lines joined; empty when it has none."""
    lines = drift_section()
    start = next(
        (index for index, line in enumerate(lines) if line.startswith(f"- `{code}`")), None
    )
    if start is None:
        return ""
    end = next(
        (index for index in range(start + 1, len(lines)) if not lines[index].startswith("  ")),
        len(lines),
    )
    return flattened(lines[start:end])


def test_the_drift_check_section_is_the_last_and_comes_after_the_steps() -> None:
    headings = [line for line in read_run_sheet().splitlines() if line.startswith("## ")]

    assert headings.count(DRIFT_HEADING) == 1
    assert headings[-1] == DRIFT_HEADING
    assert headings.index(STEPS_HEADING) < headings.index(DRIFT_HEADING)


@pytest.mark.parametrize("term", NAMED_TERMS)
def test_the_section_names_the_target_where_it_runs_and_what_it_reports(term: str) -> None:
    assert term in flattened(drift_section())


@pytest.mark.parametrize(
    ("code", "meaning"), EXIT_MEANINGS, ids=[str(code) for code, _ in EXIT_MEANINGS]
)
def test_each_exit_code_is_on_a_line_with_its_meaning(code: int, meaning: tuple[str, ...]) -> None:
    item = exit_item(code)

    assert item, f"no line for exit code {code}"
    assert [words for words in meaning if words not in item] == []


def test_the_section_gives_a_crontab_entry_running_the_target_from_the_checkout() -> None:
    assert [line for line in drift_section() if CRONTAB_ENTRY.match(line)] != []
