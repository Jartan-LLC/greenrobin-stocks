"""A pair lookup reads only its match key of a listed pair's nested currency, not its siblings."""

import re
from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client, CryptoCurrencyPair, UnreadableFieldError
from greenrobin_stocks._models.base import build
from tests.conftest import HttpMock
from tests.crypto.support import (
    DOGE_PAIR_ID,
    PAIRS_URL,
    QUOTE_PAIR_ID,
    on_client,
    page,
    pair,
    sent_requests,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit


def btc_pair_whose_asset_has(field: str, value: Any) -> dict[str, Any]:
    result = pair("BTC", QUOTE_PAIR_ID)
    result["asset_currency"][field] = value
    return result


# A listed pair before DOGE whose asset currency holds an unreadable field beside its code,
# with the message a full build of it raises.
UNREADABLE_ASSET_SIBLINGS = [
    pytest.param(
        btc_pair_whose_asset_has("id", "not-a-uuid"),
        r"^CryptoCurrencyPair\.asset_currency\.id: expected a hyphenated UUID"
        f"; {re.escape(ANSWER_CLAUSE)}$",
        id="asset-id-not-a-uuid",
    ),
    pytest.param(
        btc_pair_whose_asset_has("display_code", 5),
        r"^CryptoCurrencyPair\.asset_currency\.display_code: expected a string"
        f"; {re.escape(ANSWER_CLAUSE)}$",
        id="asset-display-code-a-number",
    ),
]
LOOKUPS = [
    pytest.param(on_client(lambda c: c.get_crypto_info("DOGE").id), id="get_crypto_info"),
    pytest.param(on_client(lambda c: c.get_crypto_id("DOGE")), id="get_crypto_id"),
]


@pytest.mark.parametrize("lookup", LOOKUPS)
@pytest.mark.parametrize(("other", "message"), UNREADABLE_ASSET_SIBLINGS)
def test_an_unreadable_asset_sibling_doesn_t_stop_a_lookup_by_code(
    client: Client,
    http: HttpMock,
    lookup: Callable[[Client], object],
    other: dict[str, Any],
    message: str,
):
    with pytest.raises(UnreadableFieldError, match=message):
        build(CryptoCurrencyPair, other)
    http.get(PAIRS_URL, query={}, json=page(other, pair("DOGE", DOGE_PAIR_ID)))

    assert lookup(client) == DOGE_PAIR_ID
    assert sent_requests(http) == [("GET", PAIRS_URL)]
