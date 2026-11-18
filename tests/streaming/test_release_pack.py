"""The changelog's ``[Unreleased]`` names #85, ``stream_quotes`` and each class it exports.

The check reads only the items naming #85, so other writers' lines never affect it.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

CHANGELOG = Path(__file__).parents[2] / "CHANGELOG.md"

EXPORTED = (
    "QuoteStream",
    "AsyncQuoteStream",
    "StockQuoteUpdate",
    "UnknownQuoteSymbolsError",
    "QuoteStreamEndedError",
    "QuoteStreamTimeoutError",
)


def _items_naming_85() -> list[str]:
    text = CHANGELOG.read_text(encoding="utf-8")
    section = text.split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
    # Each top-level list item, its wrapped lines joined.
    items = [
        " ".join(item.split()) for item in re.split(r"\n(?=- )", section) if item.startswith("- ")
    ]
    return [item for item in items if "(#85)" in item]


def test_one_unreleased_line_adds_the_subscription_on_both_clients():
    (item,) = _items_naming_85()

    assert "`stream_quotes(input_symbols)`" in item
    assert "both clients" in item
    assert "not yet confirmed against Robinhood" in item
    assert "exact `Decimal` prices" in item


@pytest.mark.parametrize("name", EXPORTED)
def test_the_line_names_each_exported_class(name: str):
    (item,) = _items_naming_85()

    assert f"`{name}`" in item


def test_the_line_says_it_raises_when_the_stream_ends_or_goes_silent():
    (item,) = _items_naming_85()

    assert "raises `QuoteStreamEndedError` when the stream ends" in item
    assert "`QuoteStreamTimeoutError` after 150 seconds of silence" in item
    assert "never reconnects" in item
