"""The official API's symbol reads send their symbols in requests of at most 100.

Both the trading-pairs read and best bid/ask split the distinct symbols into consecutive
requests of at most ``SYMBOLS_PER_REQUEST``, in the order asked, and match each request's
results against the symbols that request sent. Every registration pins its request's exact
query, so a request carrying other symbols, or in another order, meets no reply.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiBidAsk,
    CryptoApiTradingPair,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownSymbol,
)
from greenrobin_stocks._crypto_trading_api.reads import (
    BEST_BID_ASK_PATH,
    SYMBOLS_PER_REQUEST,
    TRADING_PAIRS_PATH,
)
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import PAGE_2, keyed, page, pair, quote
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class Read:
    """One symbol read: its path, how a request's answer is written, and the call."""

    path: str
    model: type[CryptoApiTradingPair | CryptoApiBidAsk]
    answer: Callable[[list[Any]], Any]
    call: Callable[[Client, list[str]], list[Any]]

    @property
    def url(self) -> str:
        return OFFICIAL_HOST + self.path


PAIRS = Read(
    path=TRADING_PAIRS_PATH,
    model=CryptoApiTradingPair,
    answer=page,
    call=lambda client, symbols: client.get_crypto_api_trading_pairs_by_symbols(symbols),
)
BID_ASK = Read(
    path=BEST_BID_ASK_PATH,
    model=CryptoApiBidAsk,
    answer=lambda results: {"results": results},
    call=lambda client, symbols: client.get_crypto_api_best_bid_ask(symbols),
)
READS = [pytest.param(PAIRS, id="trading_pairs"), pytest.param(BID_ASK, id="best_bid_ask")]


def symbols(count: int) -> list[str]:
    return [f"S{n:03d}-USD" for n in range(count)]


def result(read: Read, symbol: str) -> dict[str, Any]:
    return pair(symbol) if read is PAIRS else quote(symbol)


def symbol_query(chunk: list[str]) -> dict[str, str | list[str]]:
    """The query of one request for ``chunk``, as ``HttpMock`` matches it."""
    return {"symbol": chunk if len(chunk) > 1 else chunk[0]}


def answer_all(read: Read, http: HttpMock, chunk: list[str]) -> None:
    """Register one request for ``chunk``, answered with a result per symbol."""
    results = [result(read, s) for s in chunk]
    http.get(read.url, query=symbol_query(chunk), json=read.answer(results))


def sent_symbols(http: HttpMock) -> list[list[str]]:
    """The ``symbol`` values each request carried, in the order sent."""
    return [call.request.url.params.get_list("symbol") for call in http.calls]


def assert_matched(read: Read, entries: list[Any], asked: list[str]) -> None:
    assert len(entries) == len(asked)
    for entry, symbol in zip(entries, asked, strict=True):
        assert isinstance(entry, read.model)
        assert entry.symbol == symbol


def test_the_cap_is_100_symbols():
    assert SYMBOLS_PER_REQUEST == 100


@pytest.mark.parametrize("read", READS)
def test_250_symbols_go_out_as_three_requests_matched_in_the_order_asked(
    client: Client, http: HttpMock, read: Read
):
    # GIVEN three requests of 100, 100 and 50 symbols, each answered in reverse order and
    # leaving out its slice's second symbol
    asked = symbols(250)
    chunks = [asked[0:100], asked[100:200], asked[200:250]]
    left_out = {chunk[1] for chunk in chunks}
    for chunk in chunks:
        results = [result(read, s) for s in reversed(chunk) if s not in left_out]
        http.get(read.url, query={"symbol": chunk}, json=read.answer(results))

    # WHEN
    entries = read.call(keyed(client), asked)

    # THEN
    assert sent_symbols(http) == chunks
    assert [len(chunk) for chunk in sent_symbols(http)] == [100, 100, 50]
    assert len(entries) == 250
    for entry, symbol in zip(entries, asked, strict=True):
        if symbol in left_out:
            assert entry == UnknownSymbol(symbol)
        else:
            assert isinstance(entry, read.model)
            assert entry.symbol == symbol


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(
    ("count", "sizes"), [pytest.param(100, [100], id="100"), pytest.param(101, [100, 1], id="101")]
)
def test_100_symbols_send_one_request_and_101_send_two(
    client: Client, http: HttpMock, read: Read, count: int, sizes: list[int]
):
    asked = symbols(count)
    answer_all(read, http, asked[:100])
    if count > 100:
        answer_all(read, http, asked[100:])

    entries = read.call(keyed(client), asked)

    assert [len(chunk) for chunk in sent_symbols(http)] == sizes
    assert_matched(read, entries, asked)


@pytest.mark.parametrize("read", READS)
def test_repeated_symbols_are_chunked_by_distinct_symbol(
    client: Client, http: HttpMock, read: Read
):
    # GIVEN 250 inputs naming 150 distinct symbols, the repeats in another letter case
    distinct = symbols(150)
    inputs = distinct + [s.lower() for s in distinct[:100]]
    assert len(inputs) == 250
    answer_all(read, http, distinct[:100])
    answer_all(read, http, distinct[100:])

    entries = read.call(keyed(client), inputs)

    assert sent_symbols(http) == [distinct[:100], distinct[100:]]
    assert_matched(read, entries, distinct)


@pytest.mark.parametrize("read", READS)
def test_a_refused_later_request_raises_and_sends_no_more(
    client: Client, http: HttpMock, read: Read
):
    asked = symbols(250)
    answer_all(read, http, asked[:100])
    # A refusal that isn't about an unknown symbol: no error on ``symbol``
    body = {"type": "validation_error", "errors": [{"attr": "side", "detail": "synthetic"}]}
    http.get(read.url, query={"symbol": asked[100:200]}, status=400, json=body)
    answer_all(read, http, asked[200:])

    with pytest.raises(RequestRefusedError) as raised:
        read.call(keyed(client), asked)

    assert (raised.value.status, raised.value.body) == (400, body)
    assert sent_symbols(http) == [asked[:100], asked[100:200]]


@pytest.mark.parametrize("read", READS)
def test_a_result_naming_a_symbol_another_request_sent_raises(
    client: Client, http: HttpMock, read: Read
):
    # GIVEN the first request's answer leaves out its first symbol, and the second request's
    # answer names it: the call asked for it, but not in that request
    asked = symbols(150)
    first, second = asked[:100], asked[100:]
    http.get(
        read.url,
        query={"symbol": first},
        json=read.answer([result(read, s) for s in first[1:]]),
    )
    misplaced = read.answer([result(read, s) for s in [*second, first[0]]])
    http.get(read.url, query={"symbol": second}, json=misplaced)

    with pytest.raises(UnexpectedResponseError) as raised:
        read.call(keyed(client), asked)

    assert str(raised.value).endswith(
        f": a result's symbol matches no symbol sent; {ANSWER_CLAUSE}"
    )
    assert len(http.calls) == 2


def test_the_pairs_read_follows_a_requests_pages_before_the_next_request(
    client: Client, http: HttpMock
):
    asked = symbols(101)
    first = asked[:100]
    http.get(PAIRS.url, query={"symbol": first}, json=page([pair(s) for s in first[:50]], PAGE_2))
    http.get(PAGE_2, json=page([pair(s) for s in first[50:]]))
    answer_all(PAIRS, http, asked[100:])

    entries = keyed(client).get_crypto_api_trading_pairs_by_symbols(asked)

    assert sent_symbols(http) == [first, [], asked[100:]]
    assert http.calls[1].request.url.params.get("cursor") == "synthetic-c2"
    assert_matched(PAIRS, entries, asked)
