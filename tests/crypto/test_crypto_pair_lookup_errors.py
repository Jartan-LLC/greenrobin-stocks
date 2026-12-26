"""App crypto's pair-lookup errors name the asset code the lookup matched.

The lookup trims and upper-cases the symbol before comparing it with each pair's asset code,
so the not-found error's ``symbol`` and the "has no id" error's subject are that code, not
the caller's text.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client, IncompleteResponseError, UnknownCryptoPairError
from tests.conftest import HttpMock
from tests.crypto.support import (
    ACCOUNTS_URL,
    DOGE_PAIR_ID,
    PAIRS_URL,
    on_symbol,
    pair,
    pairs_page,
    register_order_reads,
    sent_requests,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

SYMBOL = " btc "
CODE = "BTC"

READS: list[Any] = [
    pytest.param(on_symbol(lambda c, s: c.get_crypto_info(s)), id="get_crypto_info"),
    pytest.param(on_symbol(lambda c, s: c.get_crypto_id(s)), id="get_crypto_id"),
    pytest.param(on_symbol(lambda c, s: c.get_crypto_quote(s)), id="get_crypto_quote"),
    pytest.param(on_symbol(lambda c, s: c.get_crypto_historicals(s)), id="get_crypto_historicals"),
]

ID_READS: list[Any] = READS[1:]


@pytest.mark.parametrize("lookup", READS)
def test_a_read_of_an_unlisted_code_names_the_code_it_matched(
    client: Client, http: HttpMock, lookup: Callable[[Client, str], object]
):
    http.get(PAIRS_URL, query={}, json=pairs_page(pair("DOGE", DOGE_PAIR_ID)))

    with pytest.raises(UnknownCryptoPairError) as raised:
        lookup(client, SYMBOL)

    assert raised.value.symbol == CODE
    assert raised.value.crypto_id is None
    assert str(raised.value) == "no crypto pair has asset code 'BTC'"
    assert sent_requests(http) == [("GET", PAIRS_URL)]


def test_an_order_for_an_unlisted_code_names_the_code_it_matched(client: Client, http: HttpMock):
    register_order_reads(http)

    with pytest.raises(UnknownCryptoPairError) as raised:
        client.order_buy_crypto_by_quantity(SYMBOL, "1")

    assert raised.value.symbol == CODE
    assert str(raised.value) == "no crypto pair has asset code 'BTC'"
    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", PAIRS_URL)]


@pytest.mark.parametrize("lookup", ID_READS)
def test_a_matched_pair_without_an_id_names_the_code_it_matched(
    client: Client, http: HttpMock, lookup: Callable[[Client, str], object]
):
    without_id = pair(CODE, DOGE_PAIR_ID)
    del without_id["id"]
    http.get(PAIRS_URL, query={}, json=pairs_page(without_id))

    with pytest.raises(IncompleteResponseError) as raised:
        lookup(client, SYMBOL)

    assert (raised.value.field, raised.value.subject) == ("id", CODE)
    assert str(raised.value) == f"Robinhood's answer for 'BTC' has no id; {ANSWER_CLAUSE}"
    assert sent_requests(http) == [("GET", PAIRS_URL)]
