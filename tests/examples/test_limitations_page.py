"""The Limitations page's "Response fields" lists agree with the models and their tests.

The page names, model by model, keys that are only in ``.raw`` and declared fields that were
read only in some conditions. Those lists are kept by hand, so these tests read them: a key the
page puts in ``.raw`` must be no declared field, a field the page says was read only in some
conditions must be declared, and the lists of ``ClosedTaxLot`` and ``AccountMarginBalance``
must be the keys their own tests build into ``.raw``. The page's canonical text ships in the
sdist under ``tests/examples/pages/``, so the tests read it there.
"""

import re
from pathlib import Path

import pytest

import greenrobin_stocks
from greenrobin_stocks._models.base import Model, declared_fields
from tests.accounts.records.test_tax_lots import CLOSED_LOT_UNNAMED
from tests.accounts.selection.test_models import MARGIN_NULL_ONLY, MARGIN_RAW_ONLY

pytestmark = pytest.mark.unit

PAGE = Path(__file__).parent / "pages" / "limitations.md"

LINK = r"\[`(?P<model>\w+)`\]\(project:#greenrobin_stocks\.(?P=model)\)"
NAMES = r"`\w+`(?:(?:,| and|, and) `\w+`)*"
# "[`Model`](...)'s `a`, `b` and `c`": keys a paragraph says are only in .raw.
OWNED = re.compile(LINK + rf"'s (?P<keys>{NAMES})")
# "These [`Model`](...) fields were read only ...: `a` and `b`", or
# "[`Model`](...)'s `a` was read only ...": declared fields read in some conditions only.
READ_ONLY = re.compile(
    rf"(?:These {LINK} fields were read only [^:]*: (?P<keys>{NAMES})"
    rf"|{LINK.replace('model', 'single')}'s (?P<key>`\w+`) was read only)"
)


def paragraphs() -> list[str]:
    """The "Response fields" section's paragraphs, each joined onto one line."""
    text = PAGE.read_text(encoding="utf-8")
    section = text.split("\n### Response fields\n", 1)[1].split("\n### ", 1)[0]
    return [" ".join(paragraph.split()) for paragraph in section.strip().split("\n\n")]


def model(name: str) -> type[Model]:
    found = getattr(greenrobin_stocks, name)
    assert issubclass(found, Model), name
    return found


def raw_only_keys() -> dict[str, set[str]]:
    """Each model the page names keys of as only in ``.raw``, with those keys."""
    keys: dict[str, set[str]] = {}
    for paragraph in paragraphs():
        if "only in `.raw`" in paragraph:
            for match in OWNED.finditer(paragraph):
                keys.setdefault(match["model"], set()).update(re.findall(r"`(\w+)`", match["keys"]))
    return keys


def read_only_fields() -> dict[str, set[str]]:
    """Each model the page names fields of as read only in some conditions, with them."""
    fields: dict[str, set[str]] = {}
    for paragraph in paragraphs():
        for match in READ_ONLY.finditer(paragraph):
            name = match["model"] or match["single"]
            names = match["keys"] or match["key"]
            fields.setdefault(name, set()).update(re.findall(r"`(\w+)`", names))
    return fields


def test_the_lists_are_found():
    assert {"AccountMarginBalance", "ClosedTaxLot", "StockOrder"} <= raw_only_keys().keys()
    assert {"MarketHours", "OptionInstrument", "StockInstrument"} <= read_only_fields().keys()


def test_no_key_the_page_puts_in_raw_is_a_declared_field():
    declared = {
        f"{name}.{key}"
        for name, keys in raw_only_keys().items()
        for key in keys
        if key in declared_fields(model(name))
    }

    assert declared == set()


def test_every_field_the_page_says_was_read_only_in_some_conditions_is_declared():
    undeclared = {
        f"{name}.{key}"
        for name, keys in read_only_fields().items()
        for key in keys
        if key not in declared_fields(model(name))
    }

    assert undeclared == set()


def test_the_closed_lots_list_is_the_keys_its_tests_keep_in_raw():
    assert raw_only_keys()["ClosedTaxLot"] == set(CLOSED_LOT_UNNAMED)


def test_the_margin_balances_list_is_the_set_keys_its_tests_keep_in_raw():
    set_once = set(MARGIN_RAW_ONLY) - set(MARGIN_NULL_ONLY)

    assert raw_only_keys()["AccountMarginBalance"] == set_once
