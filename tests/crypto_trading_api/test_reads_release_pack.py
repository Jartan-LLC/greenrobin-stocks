"""The changelog's ``[Unreleased]`` names #86's six reads and five models (AC-001-8, AC-002-6).

The check reads only the items naming #86 and naming one of these reads, so other writers'
lines never affect it.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

CHANGELOG = Path(__file__).parents[2] / "CHANGELOG.md"


def _items_naming_86() -> list[str]:
    text = CHANGELOG.read_text(encoding="utf-8")
    section = text.split("## [Unreleased]", 1)[1].split("\n## [", 1)[0]
    # Each top-level list item, its wrapped lines joined.
    items = [
        " ".join(item.split()) for item in re.split(r"\n(?=- )", section) if item.startswith("- ")
    ]
    return [item for item in items if "(#86)" in item]


def _item_naming(name: str) -> str:
    (item,) = [item for item in _items_naming_86() if f"`{name}`" in item]
    return item


def test_one_line_names_the_account_pairs_and_holdings_reads_through_the_official_api():
    item = _item_naming("get_crypto_api_account")

    assert item.startswith("- Official Crypto Trading API reads")
    assert "both clients" in item
    for name in (
        "get_crypto_api_trading_pairs",
        "get_crypto_api_trading_pairs_by_symbols",
        "get_crypto_api_holdings",
        "CryptoApiAccount",
        "CryptoApiTradingPair",
        "CryptoApiHolding",
    ):
        assert f"`{name}`" in item


def test_one_line_names_the_best_bid_ask_and_estimated_price_reads():
    item = _item_naming("get_crypto_api_best_bid_ask")

    assert item.startswith("- Official Crypto Trading API best bid and ask")
    assert "both clients" in item
    for name in ("get_crypto_api_estimated_price", "CryptoApiBidAsk", "CryptoApiEstimatedPrice"):
        assert f"`{name}`" in item
