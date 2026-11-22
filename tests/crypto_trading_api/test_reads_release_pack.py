"""The changelog's ``[Unreleased]`` names #86's six reads and five models.

The check reads only the items naming #86 and naming one of these reads, so other writers'
lines never affect it.
"""

import pytest

from tests.crypto_trading_api.support import changelog_item_naming

pytestmark = pytest.mark.unit


def test_one_line_names_the_account_pairs_and_holdings_reads_through_the_official_api():
    item = changelog_item_naming("get_crypto_api_account")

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
    item = changelog_item_naming("get_crypto_api_best_bid_ask")

    assert item.startswith("- Official Crypto Trading API best bid and ask")
    assert "both clients" in item
    for name in ("get_crypto_api_estimated_price", "CryptoApiBidAsk", "CryptoApiEstimatedPrice"):
        assert f"`{name}`" in item
