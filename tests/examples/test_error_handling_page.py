"""The error-handling page has an entry for every exception class the package exports.

The page's canonical text ships in the sdist under ``tests/examples/pages/``, so the test
reads it there. It checks only that each exported exception has a heading: an exception a
later change exports fails it until that change adds the exception's entry.
"""

import inspect
from pathlib import Path

import greenrobin_stocks

PAGE = Path(__file__).parent / "pages" / "error-handling.md"


def _headings(markdown: str) -> set[str]:
    """The text of every level-2 and level-3 heading outside fenced blocks."""
    headings: set[str] = set()
    fence: str | None = None
    for line in markdown.splitlines():
        stripped = line.strip()
        if fence is not None:
            if stripped and stripped == fence[0] * len(stripped) and len(stripped) >= len(fence):
                fence = None
            continue
        if stripped.startswith(("```", "~~~")):
            fence = stripped[: len(stripped) - len(stripped.lstrip(stripped[0]))]
            continue
        level, _, text = line.partition(" ")
        if level in {"##", "###"}:
            headings.add(text.strip())
    return headings


def _exported_exceptions() -> set[str]:
    return {
        name
        for name in greenrobin_stocks.__all__
        if inspect.isclass(exported := getattr(greenrobin_stocks, name))
        and issubclass(exported, BaseException)
    }


def test_every_exported_exception_has_an_entry() -> None:
    headings = _headings(PAGE.read_text(encoding="utf-8"))

    missing = _exported_exceptions() - headings

    assert not missing, f"no heading on {PAGE.name} for: {', '.join(sorted(missing))}"
