"""The changelog's ``[Unreleased]`` names each class the reads export, its product and #84.

The check reads only the items that name the reads' classes, so other writers' lines
never affect it.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

CHANGELOG = Path(__file__).parents[2] / "CHANGELOG.md"

# Each exported class, and the product words an item naming it must hold.
PRODUCTS = {
    "FuturesContract": ("futures",),
    "FuturesQuote": ("futures",),
    "EventContractQuote": ("event-contract",),
    "UnknownContract": ("futures", "event-contract"),
    "UnknownContractError": ("futures", "event-contract"),
    "FuturesAccount": ("futures",),
    "FuturesPosition": ("futures",),
    "FuturesAmount": ("futures",),
    "FuturesRealizedPnl": ("futures",),
    "FuturesOrderLeg": ("futures",),
    "FuturesOrder": ("futures",),
    "FuturesPnl": ("futures",),
    "EventContractAccount": ("event-contract",),
    "EventContractPosition": ("event-contract",),
    "EventContractOrderLeg": ("event-contract",),
    "EventContractOrder": ("event-contract",),
}


def _unreleased_items() -> list[str]:
    text = CHANGELOG.read_text(encoding="utf-8")
    section = text.split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
    # Each top-level list item, its wrapped lines joined.
    return [
        " ".join(item.split()) for item in re.split(r"\n(?=- )", section) if item.startswith("- ")
    ]


@pytest.mark.parametrize("name", PRODUCTS)
def test_each_class_has_an_unreleased_line_naming_its_product_and_84(name: str):
    items = [item for item in _unreleased_items() if f"`{name}`" in item and "(#84)" in item]

    for product in PRODUCTS[name]:
        assert any(product in item.lower() for item in items), (name, product)
