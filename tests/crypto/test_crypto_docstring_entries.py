"""The app crypto reads' and both crypto APIs' order methods' Raises state what the code raises.

Each check reads both clients' copies, so a twin that drifts fails on its own. The checks hold
structure and numbers, not phrases: an entry names an exception, a figure equals the constant it
echoes.
"""

import pytest

import greenrobin_stocks._crypto_trading_api
from greenrobin_stocks import AsyncClient, Client, UnexpectedResponseError
from greenrobin_stocks._inputs import numeric_input
from tests.docstring_raises import entries, raised

pytestmark = pytest.mark.unit

CLIENTS = (Client, AsyncClient)

# The app crypto reads that page through the pairs list; get_crypto_historicals names
# UnexpectedResponseError for its bars' answer already.
PAGED_READS = (
    "get_crypto_currency_pairs",
    "get_crypto_info",
    "get_crypto_info_by_id",
    "get_crypto_id",
    "get_crypto_quote",
)
APP_ORDER_METHODS = (
    "order_buy_crypto_by_quantity",
    "order_buy_crypto_by_price",
    "order_buy_crypto_limit",
    "order_buy_crypto_limit_by_price",
    "order_sell_crypto_by_quantity",
    "order_sell_crypto_by_price",
    "order_sell_crypto_limit",
    "order_sell_crypto_limit_by_price",
    "order_crypto",
)
OFFICIAL_PLACEMENTS = (
    "order_crypto_api_market",
    "order_crypto_api_limit",
    "order_crypto_api_stop_loss",
    "order_crypto_api_stop_limit",
)


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", PAGED_READS)
def test_each_paged_read_names_the_page_refusal(cls: type, name: str):
    # GIVEN a read that pages through the pairs list, whose paging raises
    # UnexpectedResponseError for a page that isn't one or links off Robinhood's hosts
    # THEN its Raises section names it
    assert UnexpectedResponseError in raised(getattr(cls, name))


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", APP_ORDER_METHODS + OFFICIAL_PLACEMENTS)
def test_each_order_method_gives_the_digit_limit(cls: type, name: str):
    # GIVEN an order method whose numbers go through check_number, which refuses a number
    # with more than _MAX_DIGITS digits on a side
    # THEN its ValueError entry gives that figure
    assert str(numeric_input._MAX_DIGITS) in entries(getattr(cls, name))["ValueError"]


def test_the_official_api_package_docstring_holds_no_tracker_reference():
    assert "#86" not in (greenrobin_stocks._crypto_trading_api.__doc__ or "")
