"""Replies for ``README.md``'s quick look, and the first program the getting-started page runs.

The quick look logs in, with the runner answering the password prompt, reads one latest price
and builds the default account's holdings, so it is answered by the token POST, the quote read,
then the account listing and the holdings reads. The first program, whose two blocks on the
getting-started page take ``answer_first_program`` from here, logs in, reads one latest price
and places one limit buy, so it is answered by the token POST, the quote read, then the order's
account listing, instrument and quote reads and the order POST. Every value is made up, taken
from the suite's synthetic token answer and the holdings and stock placement tests' scrubbed
fixtures.
"""

from collections.abc import Mapping

from tests.accounts.holdings import support as holdings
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


def answer_quick_look(http: HttpMock, stream: ScriptedStream) -> None:
    """Answer a password login, ``get_latest_price(SYMBOL)`` and ``build_holdings()``."""
    quotes = {"results": [quote(SYMBOL, ask="150.010000", bid="149.990000", last="150.000000")]}
    http.post(TOKEN_URL, json=token_answer())
    http.get(QUOTES, query={"symbols": SYMBOL}, json=quotes)
    holdings.answer_listing(http, holdings.default_last())
    holdings.answer_account(http, holdings.A, [holdings.by_state("active")[0]])


REPLIES: Mapping[str, Registration] = {"quick-look": answer_quick_look}
