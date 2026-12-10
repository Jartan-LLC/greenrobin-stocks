"""The error-handling page has an entry for every exception class the package exports.

The page's canonical text ships in the sdist under ``tests/examples/pages/``, so the test
reads it there. It checks that each exported exception has a heading, so an exception a
later change exports fails it until that change adds the exception's entry, and that the
base class each entry names is one of the class's direct bases, so re-parenting a class
fails it until the page follows. It also holds the ``DefaultAccountError`` entry to the bank
transfers' sentence on which error a given number raises first.
"""

import inspect
import re
from pathlib import Path

import greenrobin_stocks
from tests.banking.transfers.test_transfer_surface import CHECKED_FIRST
from tests.examples.test_examples import closes, opening_fence

PAGE = Path(__file__).parent / "pages" / "error-handling.md"

# An entry opens with its linked class name, then the base it derives from.
_STATED_BASE = re.compile(
    r"\[`(?P<name>\w+)`\]\(project:#greenrobin_stocks\.(?P=name)\)\s+derives\s+from\s+`(?P<base>\w+)`"
)


def _headings(markdown: str) -> set[str]:
    """The text of every level-2 and level-3 heading outside fenced blocks."""
    headings: set[str] = set()
    fence: str | None = None
    for line in markdown.splitlines():
        if fence is not None:
            if closes(line, fence):
                fence = None
            continue
        if (opening := opening_fence(line)) is not None:
            fence = opening[2]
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


def test_every_entry_names_a_direct_base_of_its_class() -> None:
    stated = {
        match["name"]: match["base"]
        for match in _STATED_BASE.finditer(PAGE.read_text(encoding="utf-8"))
    }

    unstated = _exported_exceptions() - stated.keys()
    wrong = {
        name: base
        for name, base in stated.items()
        if base not in {parent.__name__ for parent in getattr(greenrobin_stocks, name).__bases__}
    }

    assert not unstated, f"no 'derives from' on {PAGE.name} for: {', '.join(sorted(unstated))}"
    assert not wrong, f"{PAGE.name} names a base that isn't a direct base: {wrong}"


def test_the_default_account_error_entry_says_a_transfers_number_is_checked_first() -> None:
    entry = PAGE.read_text(encoding="utf-8").split("\n### DefaultAccountError\n", 1)[1]
    entry = entry.split("\n### ", 1)[0]

    assert CHECKED_FIRST.replace("``", "`") in " ".join(entry.split())
