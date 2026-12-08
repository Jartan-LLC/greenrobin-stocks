"""Replies for ``README.md``'s quick start: both blocks send the same requests.

Each block logs in with a password, reads one latest price and places one limit buy, so
it is answered by the token POST, the quote read, then the order's account listing,
instrument and quote reads and the order POST. Every value is made up, taken from the
suite's synthetic token answer and the stock placement tests' scrubbed fixtures.
"""

from collections.abc import Callable, Mapping

from tests.conftest import HttpMock
from tests.sessions.support import TOKEN_URL, token_answer
from tests.stock_orders.placement.support import (
    QUOTES,
    answer_instrument,
    answer_listing,
    answer_post,
    quote,
)

SYMBOL = "AAPL"


def answer_first_program(http: HttpMock) -> None:
    """Answer a password login, ``get_latest_price(SYMBOL)`` and one ``order_buy_limit``."""
    quotes = {"results": [quote(SYMBOL, ask="150.010000", bid="149.990000", last="150.000000")]}
    http.post(TOKEN_URL, json=token_answer())
    http.get(QUOTES, query={"symbols": SYMBOL}, json=quotes)
    answer_listing(http)
    answer_instrument(http, SYMBOL)
    http.get(QUOTES, query={"symbols": SYMBOL}, json=quotes)
    answer_post(http)


REPLIES: Mapping[int, Callable[[HttpMock], None]] = {
    1: answer_first_program,
    2: answer_first_program,
}
