"""The changelog names #86's order methods and their exports.

The check reads only the items naming #86 and naming one of these methods, so other
writers' lines never affect it.
"""

import pytest

from tests.crypto_trading_api.support import changelog_item_naming

pytestmark = pytest.mark.unit


def test_one_line_names_the_four_placements_through_the_official_api():
    item = changelog_item_naming("order_crypto_api_market")

    for name in (
        "order_crypto_api_limit",
        "order_crypto_api_stop_loss",
        "order_crypto_api_stop_limit",
        "CryptoApiOrder",
        "CryptoApiPairUnusableError",
        "CryptoApiOrderSentError",
    ):
        assert f"`{name}`" in item


def test_one_line_names_the_five_order_calls():
    item = changelog_item_naming("get_all_crypto_api_orders")

    for name in (
        "get_all_open_crypto_api_orders",
        "get_crypto_api_order_info",
        "cancel_crypto_api_order",
        "cancel_all_crypto_api_orders",
    ):
        assert f"`{name}`" in item
