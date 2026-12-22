"""The error-handling page against the package: its entries, headings, targets and attributes.

The page's canonical text ships in the sdist under ``tests/examples/pages/``. Its walk is the
one the example runner holds for the whole run, and ``tests/examples/error_handling.py``'s
checks read it. Each entry must name a direct base of its class, so re-parenting a class fails
until the page follows, and an exception a later change exports fails until it has an entry.
Every built-in the page lists has an entry and a row in "Which exception to catch".
The ``DefaultAccountError`` entry is held to the bank transfers' sentence on which error a
given number raises first. Each check is also shown to report a planted breach, and only it.
"""

import greenrobin_stocks
from tests.banking.transfers.support import CHECKED_FIRST
from tests.examples.error_handling import (
    NOT_EXPORTED,
    PAGE_PATH,
    entries,
    exported_exceptions,
    headings,
    planted,
    section,
    stated_bases,
    unheld_attributes,
    unknown_headings,
    unresolved_targets,
)
from tests.examples.runner import project_walks

PAGE = project_walks()[PAGE_PATH]


def test_the_page_is_the_walk_the_runner_holds() -> None:
    assert PAGE is project_walks()[PAGE_PATH]


def test_every_exported_exception_has_an_entry() -> None:
    missing = exported_exceptions() - headings(PAGE)

    assert not missing, f"no heading on {PAGE_PATH} for: {', '.join(sorted(missing))}"


def test_every_built_in_the_page_lists_has_an_entry() -> None:
    missing = NOT_EXPORTED.keys() - headings(PAGE)

    assert not missing, f"no heading on {PAGE_PATH} for: {', '.join(sorted(missing))}"


def test_every_built_in_has_a_row_in_which_exception_to_catch() -> None:
    table = section(PAGE, "Which exception to catch")

    missing = [name for name in NOT_EXPORTED if f"`{name}`" not in table]

    assert not missing, f"no row in 'Which exception to catch' for: {', '.join(missing)}"


def test_every_entry_names_a_direct_base_of_its_class() -> None:
    stated = stated_bases(PAGE)

    unstated = exported_exceptions() - stated.keys()
    wrong = {
        name: base
        for name, base in stated.items()
        if base not in {parent.__name__ for parent in getattr(greenrobin_stocks, name).__bases__}
    }

    assert not unstated, f"no 'derives from' on {PAGE_PATH} for: {', '.join(sorted(unstated))}"
    assert not wrong, f"{PAGE_PATH} names a base that isn't a direct base: {wrong}"


def test_the_default_account_error_entry_says_a_transfers_number_is_checked_first() -> None:
    entry = entries(PAGE)["DefaultAccountError"]

    assert CHECKED_FIRST.replace("``", "`") in " ".join(entry.split())


def test_the_page_has_no_breach() -> None:
    assert unknown_headings(PAGE) == []
    assert unresolved_targets(PAGE) == []
    assert unheld_attributes(PAGE) == []


def test_a_heading_naming_no_exception_is_reported() -> None:
    page = planted(PAGE, "### RetryLaterError", "### NoSuchError")

    assert unknown_headings(page) == ["NoSuchError"]


def test_a_target_naming_no_exported_name_is_reported() -> None:
    page = planted(PAGE, "### RetryLaterError", "See [it](project:#greenrobin_stocks.NoSuchName).")

    assert unresolved_targets(page) == ["NoSuchName"]


def test_a_target_naming_no_member_is_reported() -> None:
    target = "project:#greenrobin_stocks.RetryLaterError.no_such_member"
    page = planted(PAGE, "### RetryLaterError", f"See [it]({target}).")

    assert unresolved_targets(page) == ["RetryLaterError.no_such_member"]


def test_an_attribute_the_class_lacks_is_reported() -> None:
    page = planted(PAGE, "### RetryLaterError", "`no_such_attribute` holds the wait.")

    assert unheld_attributes(page) == ["RetryLaterError.no_such_attribute"]


def test_an_it_carries_clause_naming_an_attribute_the_class_lacks_is_reported() -> None:
    page = planted(PAGE, "### RetryLaterError", "It carries `retry_after` and `no_such_attribute`.")

    assert unheld_attributes(page) == ["RetryLaterError.no_such_attribute"]
