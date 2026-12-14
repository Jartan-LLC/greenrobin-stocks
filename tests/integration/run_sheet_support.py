"""Readers of the final gate's run sheet, for the tests that check its steps against the tool."""

from pathlib import Path

RUN_SHEET = Path(__file__).with_name("final_gate_run_sheet.md")
STEPS_HEADING = "## Steps"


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
