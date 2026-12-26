"""An app crypto order goes to the one USD pair its symbol names, or raises before the quote read.

Orders are sized in US dollars, so among the pairs the symbol names only one quoted in USD can
take one. A DOGE pair quoted in another currency listed first is passed over; two USD pairs or
none raise ``UnusableCryptoDataError`` after the account and pairs reads, with no quote read
and no POST; a pair form quoted in another currency is refused before any request.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client, UnusableCryptoDataError
from greenrobin_stocks._crypto.order_errors import NO_USD_PAIR, SEVERAL_USD_PAIRS
from tests.conftest import HttpMock
from tests.crypto.support import (
    ACCOUNTS_URL,
    DOGE_PAIR_ID,
    EUR_PAIR_ID,
    ORDERS_URL,
    PAIRS_URL,
    SECOND_USD_PAIR_ID,
    assert_nothing_logged,
    on_symbol,
    order_pair,
    order_quote,
    order_reply,
    pairs_page,
    posted_body,
    quote_url,
    quoted_pair,
    register_order_reads,
    sent_requests,
    watch_logs,
)

pytestmark = pytest.mark.unit

# A market and a limit order method, each with whether it reads the quote.
ORDERS: list[Any] = [
    pytest.param(
        on_symbol(lambda c, s: c.order_buy_crypto_by_quantity(s, "10")),
        True,
        id="order_buy_crypto_by_quantity",
    ),
    pytest.param(
        on_symbol(lambda c, s: c.order_buy_crypto_limit(s, "10", "0.010000")),
        False,
        id="order_buy_crypto_limit",
    ),
]
SYMBOLS = ["DOGE", " doge-usd "]


@pytest.mark.parametrize(("order", "market"), ORDERS)
@pytest.mark.parametrize("symbol", SYMBOLS)
def test_the_order_goes_to_the_usd_pair_listed_after_another_currency_s(
    client: Client,
    http: HttpMock,
    order: Callable[[Client, str], object],
    market: bool,
    symbol: str,
):
    # GIVEN a DOGE pair quoted in euros listed before the DOGE/USD pair
    pairs = pairs_page(quoted_pair("EUR", EUR_PAIR_ID), order_pair())
    register_order_reads(http, pairs=pairs, quote=order_quote() if market else None)
    http.post(ORDERS_URL, json=order_reply())

    # WHEN the order is placed
    order(client, symbol)

    # THEN its quote and its POST name the USD pair
    quote = [("GET", quote_url(DOGE_PAIR_ID))] if market else []
    assert sent_requests(http) == [
        ("GET", ACCOUNTS_URL),
        ("GET", PAIRS_URL),
        *quote,
        ("POST", ORDERS_URL),
    ]
    assert posted_body(http)["currency_pair_id"] == DOGE_PAIR_ID


# No single USD pair: refused after the pairs read, before the quote read and the POST

# Each case: the pairs page, the reason, the symbol. The pair form names no pair of an asset
# listed in euros only: that is an unknown pair, not this refusal.
REFUSALS: list[Any] = [
    *(
        pytest.param(
            (
                pairs_page(order_pair(), quoted_pair("USD", SECOND_USD_PAIR_ID)),
                SEVERAL_USD_PAIRS,
                symbol,
            ),
            id=f"two-usd-pairs-{symbol.strip()}",
        )
        for symbol in SYMBOLS
    ),
    pytest.param(
        (pairs_page(quoted_pair("EUR", EUR_PAIR_ID)), NO_USD_PAIR, "DOGE"), id="no-usd-pair"
    ),
]


@pytest.mark.parametrize(("order", "market"), ORDERS)
@pytest.mark.parametrize("refusal", REFUSALS)
def test_no_single_usd_pair_raises_after_the_account_and_pairs_reads_only(
    client: Client,
    http: HttpMock,
    order: Callable[[Client, str], object],
    market: bool,
    refusal: tuple[dict[str, Any], str, str],
):
    pairs, reason, symbol = refusal
    register_order_reads(http, pairs=pairs, quote=order_quote() if market else None)
    http.post(ORDERS_URL, json=order_reply())

    with pytest.raises(UnusableCryptoDataError) as raised:
        order(client, symbol)

    error = raised.value
    assert (error.symbol, error.crypto_id, error.field, error.reason) == (
        symbol,
        None,
        "CryptoCurrencyPair.quote_currency",
        reason,
    )
    assert error.args == (
        f"can't place a crypto order for {symbol!r}: CryptoCurrencyPair.quote_currency {reason}",
    )
    assert sent_requests(http) == [("GET", ACCOUNTS_URL), ("GET", PAIRS_URL)]


# A pair form quoted in another currency is refused before any request

REFUSED_PAIRS = ["DOGE-EUR", " doge-eur ", "BTC-USDC"]
METHODS: list[Any] = [pytest.param(order.values[0], id=order.id) for order in ORDERS] + [
    pytest.param(
        on_symbol(lambda c, s: c.order_crypto(s, "1", "sell", amount_in="price")),
        id="order_crypto",
    ),
]


@pytest.mark.parametrize("order", METHODS)
@pytest.mark.parametrize("symbol", REFUSED_PAIRS)
def test_a_pair_quoted_in_another_currency_is_refused_with_nothing_sent(
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    order: Callable[[Client, str], object],
    symbol: str,
):
    watch_logs(caplog)

    with pytest.raises(ValueError, match=r"^symbol must be") as raised:
        order(client, symbol)

    assert str(raised.value) == (
        f"symbol must be an asset code or a pair quoted in USD, not {symbol!r}: crypto orders "
        "are sized in US dollars"
    )
    assert http.calls == []
    assert_nothing_logged(caplog)
