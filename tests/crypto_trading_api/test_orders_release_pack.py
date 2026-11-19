"""The changelog's ``[Unreleased]`` names #86's order methods and their exports (AC-001-10, AC-002-8).

The check reads only the items naming #86 and naming one of these methods, so other
writers' lines never affect it.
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


def test_one_line_names_the_four_placements_through_the_official_api():
    item = _item_naming("order_crypto_api_market")

    assert item.startswith("- Official Crypto Trading API crypto orders on both clients")
    for name in (
        "order_crypto_api_limit",
        "order_crypto_api_stop_loss",
        "order_crypto_api_stop_limit",
        "CryptoApiOrder",
        "CryptoApiPairUnusableError",
        "CryptoApiOrderSentError",
    ):
        assert f"`{name}`" in item
    assert "the order is sent once" in item
    assert "naming the client order id" in item


def test_one_line_names_the_five_order_calls():
    item = _item_naming("get_all_crypto_api_orders")

    assert item.startswith("- Official Crypto Trading API order list with filters")
    assert "both clients" in item
    for name in (
        "get_all_open_crypto_api_orders",
        "get_crypto_api_order_info",
        "cancel_crypto_api_order",
        "cancel_all_crypto_api_orders",
    ):
        assert f"`{name}`" in item
