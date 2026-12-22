"""Replies for the examples page: one registration per task, for its Client and AsyncClient blocks.

A task's two blocks, ``<task>-client`` and ``<task>-async``, send the same requests. Each
registration answers the token POST of ``login("username")``, whose password prompt the runner
answers, then its task's requests in order. Every value is made up or comes from a scrubbed
fixture: the suite's synthetic token answer, the holdings and stock order tests' fixtures, a
made-up order id and a made-up refusal reason. The official Crypto
Trading API's tasks log in to nothing: each writes the fake keys from
``tests/crypto_trading_api/support.py`` where ``load_crypto_api_keys()`` reads by default, under
the test's home, then answers its signed GETs. The quote stream task scripts the stream's server
end with the stream tests' synthetic messages.
"""

import json
from collections.abc import Mapping
from pathlib import Path

from greenrobin_stocks._crypto_trading_api.keyfile import KEY_FILE_FORMAT, KEY_FILE_VERSION
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.accounts.holdings import support as holdings
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import FAKE_API_KEY, FAKE_PRIVATE_KEY
from tests.examples.runner import Registration
from tests.harness import ScriptedStream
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
from tests.streaming import messages as streaming

SYMBOL = "AAPL"
ORDER_ID = "00000000-0000-4000-8000-000000000001"
REFUSAL = {"detail": "Made-up reason: not enough buying power."}
# The updates the stream task's blocks read before they break; the stream then ends, so a
# block that asks for more fails at once instead of waiting out the stream's bound.
STREAM_UPDATES = (
    streaming.quote("AAPL", bidPrice="150.10", askPrice="150.12"),
    streaming.quote("MSFT", bidPrice="410.50", askPrice="410.55"),
    streaming.quote("AAPL", bidPrice="150.11", askPrice="150.13"),
)
PAIRS_URL = OFFICIAL_HOST + "/api/v2/crypto/trading/trading_pairs/"
BID_ASK_URL = OFFICIAL_HOST + "/api/v2/crypto/marketdata/best_bid_ask/"


def answer_login(http: HttpMock) -> None:
    """Answer ``login("username")``; the runner answers its password prompt."""
    http.post(TOKEN_URL, json=token_answer())


def answer_holdings(http: HttpMock, stream: ScriptedStream) -> None:
    """Answer ``build_holdings()``: the default account holding one active stock."""
    answer_login(http)
    holdings.answer_listing(http, holdings.default_last())
    holdings.answer_account(http, holdings.A, [holdings.by_state("active")[0]])


def answer_quotes(http: HttpMock, stream: ScriptedStream) -> None:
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


def answer_placement(http: HttpMock, stream: ScriptedStream) -> None:
    """Answer ``order_buy_limit(SYMBOL, 1, "150.00")``, the order accepted."""
    answer_placement_reads(http)
    answer_post(http)


def answer_lookup(http: HttpMock, stream: ScriptedStream) -> None:
    """Answer ``get_stock_order_info(ORDER_ID)``."""
    answer_login(http)
    order = order_answer()
    order.update(id=ORDER_ID, url=f"{ORDERS_URL}{ORDER_ID}/", cancel=cancel_url(ORDER_ID))
    http.get(f"{ORDERS_URL}{ORDER_ID}/", json=order)


def answer_cancel(http: HttpMock, stream: ScriptedStream) -> None:
    """Answer ``cancel_stock_order(ORDER_ID)``, the cancel accepted with ``{}``."""
    answer_login(http)
    http.post(cancel_url(ORDER_ID), json=cancel_answer())


def answer_refusal(http: HttpMock, stream: ScriptedStream) -> None:
    """Answer ``order_buy_limit(SYMBOL, 1, "150.00")``, the order refused with a 400."""
    answer_placement_reads(http)
    answer_post(http, status=400, json=REFUSAL)


def answer_stream(http: HttpMock, stream: ScriptedStream) -> None:
    """Answer ``stream_quotes(["AAPL", "MSFT"])``; script the handshake, the updates, a close."""
    answer_login(http)
    symbols = streaming.SYMBOLS
    lookup = streaming.quotes_answer(symbols)
    http.get(streaming.QUOTES_URL, query={"symbols": ",".join(symbols)}, json=lookup)
    http.get(streaming.TOKEN_URL, json=streaming.token_answer())
    stream.text(*streaming.HANDSHAKE)
    # The updates and the close answer the subscription: the close taken before the client
    # sends its subscription would fail the opening.
    stream.after_sent(streaming.subscribes)
    stream.text(*(streaming.feed_data(update) for update in STREAM_UPDATES))
    stream.close(1000)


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


def answer_raw_pages(http: HttpMock, stream: ScriptedStream) -> None:
    """Answer ``get_crypto_api_raw`` on v2's trading pairs: two pages, the first linking on."""
    write_fake_keys()
    later = f"{PAIRS_URL}?cursor=c2"
    first = {"results": [{"symbol": "BTC-USD", "status": "tradable"}], "next": later}
    http.get(PAIRS_URL, query={}, json=first)
    http.get(later, json={"results": [{"symbol": "ETH-USD", "status": "tradable"}], "next": None})


def answer_signed_send(http: HttpMock, stream: ScriptedStream) -> None:
    """Answer the signed GET of v2's best bid and ask that the caller's own client sends."""
    write_fake_keys()
    answer = {"results": [{"symbol": "BTC-USD", "bid_inclusive_of_sell_spread": "60000.00"}]}
    http.get(BID_ASK_URL, query={"symbol": "BTC-USD"}, json=answer)


TASKS: Mapping[str, Registration] = {
    "holdings": answer_holdings,
    "quotes": answer_quotes,
    "stream-quotes": answer_stream,
    "limit-buy": answer_placement,
    "order-lookup": answer_lookup,
    "cancel": answer_cancel,
    "refusal": answer_refusal,
    "crypto-api-raw": answer_raw_pages,
    "signed-request": answer_signed_send,
}

REPLIES: Mapping[str, Registration] = {
    f"{task}-{kind}": answer for task, answer in TASKS.items() for kind in ("client", "async")
}
