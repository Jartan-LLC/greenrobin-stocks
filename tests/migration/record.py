"""The migration trial's record, ``trial.md``, and the rule map it holds.

``test_trial.py`` and ``test_guide.py`` both read the rule map: one ties it to the sample's
calls, the other checks each rule it names against the guide.
"""

import re
from dataclasses import dataclass
from pathlib import Path

RECORD = Path(__file__).parent / "trial.md"

MAP_HEADER = "| Rule | Sample line | Call | Caller decision |"


@dataclass(frozen=True)
class Row:
    """One row of the rule map."""

    rules: str
    line: int
    call: str
    caller_decision: bool


def rule_map(record: str) -> dict[int, Row]:
    """The rule map's rows by sample line; a malformed or repeated row fails the test."""
    section = record.split("\n## Rule map\n", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in section.split("\n") if line.startswith("|")]
    assert lines[:2] == [MAP_HEADER, "| --- | --- | --- | --- |"], ("rule map header", lines[:2])
    rows: dict[int, Row] = {}
    for line in lines[2:]:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        form = len(cells) == 4 and cells[1].isdigit() and cells[3] in ("yes", "no")
        assert form, ("rule map row not in the form Rule | line | `call` | yes or no", line)
        number = int(cells[1])
        assert number not in rows, f"sample line {number}: two rule map rows"
        call = re.fullmatch(r"`([^`]+)`", cells[2])
        assert call, f"sample line {number}: the Call cell is not one code span"
        rows[number] = Row(cells[0], number, call.group(1), cells[3] == "yes")
    return rows
