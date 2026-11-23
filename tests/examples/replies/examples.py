"""Replies for the examples page: one registration per task, for its Client and AsyncClient blocks.

Task *k* is blocks ``2k - 1`` and ``2k``, which send the same requests. Each registration
answers the password login's token POST, then its task's requests in order. Every value is
made up or comes from a scrubbed fixture: the suite's synthetic token answer, the holdings and
stock order tests' fixtures, a made-up order id and a made-up refusal reason.
"""

from collections.abc import Callable, Mapping

from tests.accounts.holdings import support as holdings
from tests.conftest import HttpMock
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


TASKS: tuple[Callable[[HttpMock], None], ...] = (
    answer_holdings,
    answer_quotes,
    answer_placement,
    answer_lookup,
    answer_cancel,
    answer_refusal,
)

REPLIES: Mapping[int, Callable[[HttpMock], None]] = {
    number: task for index, task in enumerate(TASKS) for number in (2 * index + 1, 2 * index + 2)
}
