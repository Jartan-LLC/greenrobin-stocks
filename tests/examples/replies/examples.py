"""Replies for the examples page: one registration per task, for its Client and AsyncClient blocks.

Task *k* is blocks ``2k - 1`` and ``2k``, which send the same requests. Each registration
answers the password login's token POST, then its task's requests in order. Every value is
made up or comes from a scrubbed fixture: the suite's synthetic token answer, the holdings and
stock order tests' fixtures, a made-up order id and a made-up refusal reason. The official Crypto
Trading API's tasks log in to nothing: each writes the fake keys from
``tests/crypto_trading_api/support.py`` where ``load_crypto_api_keys()`` reads by default, under
the test's home, then answers its signed GETs.
"""

import json
from collections.abc import Callable, Mapping
from pathlib import Path

from greenrobin_stocks._crypto_trading_api.keyfile import KEY_FILE_FORMAT, KEY_FILE_VERSION
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.accounts.holdings import support as holdings
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import FAKE_API_KEY, FAKE_PRIVATE_KEY
from tests.sessions.support import TOKEN_URL, token_answer
from tests.stock_orders.cancels.support import ORDERS_URL, cancel_answer, cancel_url
from tests.stock_orders.placement.support import (
    QUOTES,
    answer_instrument,
    answer_listing,
    answer_post,
    order_answer,
    quote,
)

SYMBOL = "AAPL"
ORDER_ID = "00000000-0000-4000-8000-000000000001"
REFUSAL = {"detail": "Made-up reason: not enough buying power."}
PAIRS_URL = OFFICIAL_HOST + "/api/v2/crypto/trading/trading_pairs/"
BID_ASK_URL = OFFICIAL_HOST + "/api/v2/crypto/marketdata/best_bid_ask/"


def answer_login(http: HttpMock) -> None:
    """Answer ``login("username", "password")``."""
    http.post(TOKEN_URL, json=token_answer())


def answer_holdings(http: HttpMock) -> None:
    """Answer ``build_holdings()``: the default account holding one active stock."""
    answer_login(http)
    holdings.answer_listing(http, holdings.default_last())
    holdings.answer_account(http, holdings.A, [holdings.by_state("active")[0]])


def answer_quotes(http: HttpMock) -> None:
    """Answer ``get_quotes(["AAPL", "MSFT"])``."""
    answer_login(http)
    quotes = [quote("AAPL"), quote("MSFT")]
    http.get(QUOTES, query={"symbols": "AAPL,MSFT"}, json={"results": quotes})


def answer_placement_reads(http: HttpMock) -> None:
    """Answer the login and the reads ``order_buy_limit(SYMBOL, 1, "150.00")`` sends first."""
    answer_login(http)
    answer_listing(http)
    answer_instrument(http, SYMBOL)
    prices = quote(SYMBOL, ask="150.010000", bid="149.990000", last="150.000000")
    http.get(QUOTES, query={"symbols": SYMBOL}, json={"results": [prices]})


def answer_placement(http: HttpMock) -> None:
    """Answer ``order_buy_limit(SYMBOL, 1, "150.00")``, the order accepted."""
    answer_placement_reads(http)
    answer_post(http)


def answer_lookup(http: HttpMock) -> None:
    """Answer ``get_stock_order_info(ORDER_ID)``."""
    answer_login(http)
    order = order_answer()
    order.update(id=ORDER_ID, url=f"{ORDERS_URL}{ORDER_ID}/", cancel=cancel_url(ORDER_ID))
    http.get(f"{ORDERS_URL}{ORDER_ID}/", json=order)


def answer_cancel(http: HttpMock) -> None:
    """Answer ``cancel_stock_order(ORDER_ID)``, the cancel accepted with ``{}``."""
    answer_login(http)
    http.post(cancel_url(ORDER_ID), json=cancel_answer())


def answer_refusal(http: HttpMock) -> None:
    """Answer ``order_buy_limit(SYMBOL, 1, "150.00")``, the order refused with a 400."""
    answer_placement_reads(http)
    answer_post(http, status=400, json=REFUSAL)


def write_fake_keys() -> None:
    """Write the fake keys where ``load_crypto_api_keys()`` reads by default."""
    path = Path.home() / ".tokens" / "robinhood.crypto-api-keys.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = {
        "format": KEY_FILE_FORMAT,
        "version": KEY_FILE_VERSION,
        "api_key": FAKE_API_KEY,
        "private_key": FAKE_PRIVATE_KEY,
    }
    path.write_text(json.dumps(keys), encoding="utf-8")


def answer_raw_pages(http: HttpMock) -> None:
    """Answer ``get_crypto_api_raw`` on v2's trading pairs: two pages, the first linking on."""
    write_fake_keys()
    later = f"{PAIRS_URL}?cursor=c2"
    first = {"results": [{"symbol": "BTC-USD", "status": "tradable"}], "next": later}
    http.get(PAIRS_URL, query={}, json=first)
    http.get(later, json={"results": [{"symbol": "ETH-USD", "status": "tradable"}], "next": None})


def answer_signed_send(http: HttpMock) -> None:
    """Answer the signed GET of v2's best bid and ask that the caller's own client sends."""
    write_fake_keys()
    answer = {"results": [{"symbol": "BTC-USD", "bid_inclusive_of_sell_spread": "60000.00"}]}
    http.get(BID_ASK_URL, query={"symbol": "BTC-USD"}, json=answer)


TASKS: tuple[Callable[[HttpMock], None], ...] = (
    answer_holdings,
    answer_quotes,
    answer_placement,
    answer_lookup,
    answer_cancel,
    answer_refusal,
    answer_raw_pages,
    answer_signed_send,
)

REPLIES: Mapping[int, Callable[[HttpMock], None]] = {
    number: task for index, task in enumerate(TASKS) for number in (2 * index + 1, 2 * index + 2)
}
