"""Replies for ``README.md``, which has no runnable block.

Its quick start points to the getting-started page, whose two blocks run the first program
and take ``answer_first_program`` from here. That program logs in with the username only, the
runner answering the password prompt, reads one latest price and places one limit buy, so it is
answered by the token POST, the quote read, then the order's account listing, instrument and
quote reads and the order POST. Every value is made up, taken from the suite's synthetic token
answer and the stock placement tests' scrubbed fixtures.
"""

from collections.abc import Mapping

from tests.conftest import HttpMock
from tests.examples.runner import Registration
from tests.harness import ScriptedStream
from tests.sessions.support import TOKEN_URL, token_answer
from tests.stock_orders.placement.support import (
    QUOTES,
    answer_instrument,
    answer_listing,
    answer_post,
    quote,
)

SYMBOL = "AAPL"


def answer_first_program(http: HttpMock, stream: ScriptedStream) -> None:
    """Answer ``login("username")``, ``get_latest_price(SYMBOL)`` and one ``order_buy_limit``."""
    quotes = {"results": [quote(SYMBOL, ask="150.010000", bid="149.990000", last="150.000000")]}
    http.post(TOKEN_URL, json=token_answer())
    http.get(QUOTES, query={"symbols": SYMBOL}, json=quotes)
    answer_listing(http)
    answer_instrument(http, SYMBOL)
    http.get(QUOTES, query={"symbols": SYMBOL}, json=quotes)
    answer_post(http)


REPLIES: Mapping[str, Registration] = {}
