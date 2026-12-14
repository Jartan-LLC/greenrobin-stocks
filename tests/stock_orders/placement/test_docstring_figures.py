"""The collar and place figures the placement and tax-lot docstrings state equal their constants.

Each figure is found by a pattern over the docstring with its whitespace collapsed, so a figure
wrapped across lines is found, and compared with the constant the library sends or checks by.
Any percentage or decimal-place count no pattern claims is reported too, so a figure reworded
past the patterns fails instead of going unchecked.
"""

import inspect
import re
from decimal import Decimal

import pytest

from greenrobin_stocks import AsyncClient, Client
from greenrobin_stocks._stock_orders._placement.bodies import MARKET_BUY_COLLAR
from greenrobin_stocks._stock_orders._placement.increments import (
    BELOW_ONE_PLACES,
    FROM_ONE_PLACES,
    QUANTITY_PLACES,
)
from tests.client.reference_page_support import words
from tests.stock_orders.placement.support import METHODS

pytestmark = pytest.mark.unit

NAMES = (*METHODS, "order_sell_tax_lot")
CLIENTS = (Client, AsyncClient)

NUMBER = r"(\d+(?:\.\d+)?)"

# Each figure kind: the pattern whose first group is the stated number, and the constant's value.
FIGURES: dict[str, tuple[re.Pattern[str], Decimal]] = {
    "collar percentage": (
        re.compile(rf"{NUMBER}% collar"),
        (Decimal(MARKET_BUY_COLLAR) * 100).normalize(),
    ),
    "collar value": (re.compile(rf"preset_percent_limit {NUMBER}"), Decimal(MARKET_BUY_COLLAR)),
    "below-$1 places": (
        re.compile(rf"below \$1 takes at most {NUMBER} decimal places"),
        Decimal(BELOW_ONE_PLACES),
    ),
    "from-$1 places": (re.compile(rf"from \$1 up at most {NUMBER}"), Decimal(FROM_ONE_PLACES)),
    "quantity places": (
        re.compile(rf"(?:up to|more than|quantity takes at most) {NUMBER} decimal places"),
        Decimal(QUANTITY_PLACES),
    ),
}

# What counts as a figure; each one in a docstring must sit inside a FIGURES match.
STATED = re.compile(rf"{NUMBER}%|{NUMBER} decimal places")


def doc_text(cls: type, name: str) -> str:
    return words(inspect.getdoc(getattr(cls, name)) or "")


def figures(text: str) -> list[tuple[str, re.Match[str]]]:
    """Every figure the patterns find in ``text``, with its kind."""
    return [
        (kind, match) for kind, (pattern, _) in FIGURES.items() for match in pattern.finditer(text)
    ]


def wrong_figures(text: str) -> list[str]:
    """Each figure in ``text`` that differs from its constant, and each one no pattern claims."""
    found = figures(text)
    wrong = [
        f"{kind}: {match.group(1)}, not {FIGURES[kind][1]}"
        for kind, match in found
        if Decimal(match.group(1)) != FIGURES[kind][1]
    ]
    unclaimed = [
        f"unclaimed: {stated.group(0)}"
        for stated in STATED.finditer(text)
        if not any(
            match.start() <= stated.start() and stated.end() <= match.end() for _, match in found
        )
    ]
    return wrong + unclaimed


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", NAMES)
def test_every_figure_equals_its_constant(cls: type, name: str):
    assert wrong_figures(doc_text(cls, name)) == []


@pytest.mark.parametrize("cls", CLIENTS)
def test_every_figure_kind_is_found(cls: type):
    found = {kind for name in NAMES for kind, _ in figures(doc_text(cls, name))}

    assert found == set(FIGURES)


# The checker reports a wrong figure: order's docstring states every kind


WRONG = {
    "collar percentage": "6",
    "collar value": "0.06",
    "below-$1 places": str(BELOW_ONE_PLACES + 1),
    "from-$1 places": str(FROM_ONE_PLACES + 1),
    "quantity places": str(QUANTITY_PLACES + 1),
}


@pytest.mark.parametrize("kind", FIGURES)
def test_a_changed_figure_is_reported(kind: str):
    # GIVEN order's docstring with this kind's first figure changed to a wrong number
    text = doc_text(Client, "order")
    match = FIGURES[kind][0].search(text)
    assert match is not None, kind
    changed = text[: match.start(1)] + WRONG[kind] + text[match.end(1) :]

    # THEN that figure alone is reported
    assert wrong_figures(changed) == [f"{kind}: {WRONG[kind]}, not {FIGURES[kind][1]}"]


def test_an_unclaimed_figure_is_reported():
    text = doc_text(Client, "order") + " The order pays a 7% fee."

    assert wrong_figures(text) == ["unclaimed: 7%"]
