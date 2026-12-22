"""The official API's symbol reads find the pairs Robinhood refuses a request for.

Robinhood refuses a whole symbol request with a 400 validation error on ``symbol`` when one of
its symbols is unknown; only best bid/ask's answer names which one. Both reads then find each
unknown pair, give it an ``UnknownSymbol`` entry and read the others. The trading-pairs read
halves the refused request until one symbol is left, then resends what follows it; best bid/ask
drops the symbol its answer names and resends the rest. The bodies are the facts' 400 answers
with synthetic symbols.

A search test registers an answer for every contiguous run of the batch it asks for: the 400
for each run holding an unknown pair, the results otherwise, so the test pins what the call
returns and how many requests it sends, not the order of its halves.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiBidAsk,
    CryptoApiTradingPair,
    RequestRefusedError,
    RetryLaterError,
    UnknownSymbol,
)
from greenrobin_stocks._crypto_trading_api.reads import (
    BEST_BID_ASK_PATH,
    SYMBOLS_PER_REQUEST,
    TRADING_PAIRS_PATH,
)
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import keyed, page, pair, quote
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

UNKNOWN = "ZZZQ-USD"


@dataclass(frozen=True)
class Read:
    """One symbol read: its path, how an answer and a refusal are written, and the call."""

    path: str
    model: type[CryptoApiTradingPair | CryptoApiBidAsk]
    answer: Callable[[list[Any]], Any]
    refusal: Callable[[str], dict[str, Any]]
    call: Callable[[Client, list[str]], list[Any]]

    @property
    def url(self) -> str:
        return OFFICIAL_HOST + self.path


def symbol_refusal(detail: str) -> dict[str, Any]:
    return {"type": "validation_error", "errors": [{"detail": detail, "attr": "symbol"}]}


PAIRS = Read(
    path=TRADING_PAIRS_PATH,
    model=CryptoApiTradingPair,
    answer=page,
    refusal=lambda _symbol: symbol_refusal("Select a valid choice."),
    call=lambda client, symbols: client.get_crypto_api_trading_pairs_by_symbols(symbols),
)
BID_ASK = Read(
    path=BEST_BID_ASK_PATH,
    model=CryptoApiBidAsk,
    answer=lambda results: {"results": results},
    refusal=lambda symbol: symbol_refusal(f"Invalid symbol: {symbol}"),
    call=lambda client, symbols: client.get_crypto_api_best_bid_ask(symbols),
)
READS = [pytest.param(PAIRS, id="trading_pairs"), pytest.param(BID_ASK, id="best_bid_ask")]

NOT_ON_SYMBOL = {"type": "validation_error", "errors": [{"detail": "synthetic", "attr": "side"}]}
OTHER_REFUSALS = [
    pytest.param(400, NOT_ON_SYMBOL, id="400-not-on-symbol"),
    pytest.param(400, {"type": "client_error", "errors": []}, id="400-not-validation"),
    pytest.param(500, symbol_refusal("synthetic"), id="500"),
]


def symbols(count: int) -> list[str]:
    return [f"S{n:03d}-USD" for n in range(count)]


def symbol_query(run: list[str]) -> dict[str, str | list[str]]:
    """The query of one request for ``run``, as ``HttpMock`` matches it."""
    return {"symbol": run if len(run) > 1 else run[0]}


def answer(read: Read, http: HttpMock, run: list[str], **reply: Any) -> None:
    """Register one request for ``run``: ``reply`` if given, else a result per symbol."""
    if not reply:
        results = [pair(s) if read is PAIRS else quote(s) for s in run]
        reply = {"json": read.answer(results)}
    http.get(read.url, query=symbol_query(run), **reply)


def refuse(read: Read, http: HttpMock, run: list[str], unknown: str) -> None:
    """Register one request for ``run``, refused as Robinhood refuses ``unknown``."""
    answer(read, http, run, status=400, json=read.refusal(unknown))


def serve_every_run(read: Read, http: HttpMock, batch: list[str], unknown: set[str]) -> None:
    """Register every contiguous run of ``batch``: refused when it holds an unknown pair.

    A refusal names the run's first unknown pair, as best bid/ask names one per answer; for
    best bid/ask each run without its first unknown pairs is registered too, as it resends
    one. Each request's reply depends only on the symbols it sends.
    """
    requests: dict[tuple[str, ...], None] = {}
    for start in range(len(batch)):
        for end in range(start + 1, len(batch) + 1):
            run = batch[start:end]
            requests[tuple(run)] = None
            if read is BID_ASK:
                dropped: list[str] = []
                for symbol in (s for s in run if s in unknown):
                    dropped.append(symbol)
                    rest = tuple(s for s in run if s not in dropped)
                    if rest:
                        requests[rest] = None
    for request in requests:
        first_unknown = next((s for s in request if s in unknown), None)
        if first_unknown is None:
            answer(read, http, list(request))
        else:
            refuse(read, http, list(request), first_unknown)


def sent_symbols(http: HttpMock) -> list[list[str]]:
    """The ``symbol`` values each request carried, in the order sent."""
    return [call.request.url.params.get_list("symbol") for call in http.calls]


def assert_entries(read: Read, entries: list[Any], asked: list[str], unknown: set[str]) -> None:
    """One entry per symbol asked, in order: ``UnknownSymbol`` for the unknown ones."""
    assert len(entries) == len(asked)
    for entry, symbol in zip(entries, asked, strict=True):
        if symbol in unknown:
            assert entry == UnknownSymbol(symbol)
        else:
            assert isinstance(entry, read.model)
            assert entry.symbol == symbol


def search_bound(size: int) -> int:
    """#231's bound on the extra requests for one unknown pair in a request of ``size``."""
    return math.ceil(math.log2(size)) + 1


# One unknown pair gets an entry, and the others their results (AC-231-entries)


@pytest.mark.parametrize("read", READS)
def test_an_unknown_pair_gets_an_entry_and_the_others_their_results(
    client: Client, http: HttpMock, read: Read
):
    # GIVEN Robinhood refuses every request holding the unknown pair, as it answers live
    asked = ["BTC-USD", UNKNOWN, "ETH-USD"]
    serve_every_run(read, http, asked, {UNKNOWN})

    # WHEN
    entries = read.call(keyed(client), [" btc-usd", UNKNOWN.lower(), "ETH-USD", "BTC-USD"])

    # THEN
    assert_entries(read, entries, asked, {UNKNOWN})
    assert sent_symbols(http)[0] == asked
    assert all(call.request.method == "GET" for call in http.calls)


@pytest.mark.parametrize("read", READS)
def test_one_unknown_symbol_alone_gets_its_entry_with_nothing_more_sent(
    client: Client, http: HttpMock, read: Read
):
    refuse(read, http, [UNKNOWN], UNKNOWN)

    entries = read.call(keyed(client), [UNKNOWN])

    assert entries == [UnknownSymbol(UNKNOWN)]
    assert sent_symbols(http) == [[UNKNOWN]]


@pytest.mark.parametrize("read", READS)
def test_an_unknown_pair_in_a_later_request_keeps_every_entry_in_the_order_asked(
    client: Client, http: HttpMock, read: Read
):
    # GIVEN 150 symbols, the unknown one in the second request of 50
    asked = symbols(150)
    unknown = asked[120]
    answer(read, http, asked[:SYMBOLS_PER_REQUEST])
    serve_every_run(read, http, asked[SYMBOLS_PER_REQUEST:], {unknown})

    entries = read.call(keyed(client), asked)

    assert_entries(read, entries, asked, {unknown})
    sent = sent_symbols(http)
    assert sent[:2] == [asked[:100], asked[100:]]
    assert max(len(run) for run in sent) <= SYMBOLS_PER_REQUEST


# The search's cost (AC-231-bound)


@pytest.mark.parametrize("size", [2, 7, SYMBOLS_PER_REQUEST])
@pytest.mark.parametrize("where", ["first", "middle", "last"])
def test_the_trading_pairs_search_sends_at_most_log2_n_plus_1_more_requests(
    client: Client, http: HttpMock, size: int, where: str
):
    # GIVEN one unknown pair in a request of ``size`` symbols
    asked = symbols(size)
    unknown = asked[{"first": 0, "middle": size // 2, "last": size - 1}[where]]
    serve_every_run(PAIRS, http, asked, {unknown})

    # WHEN
    entries = PAIRS.call(keyed(client), asked)

    # THEN
    assert_entries(PAIRS, entries, asked, {unknown})
    extra = len(http.calls) - 1
    assert 1 <= extra <= search_bound(size)
    assert all(len(run) <= size for run in sent_symbols(http))


@pytest.mark.parametrize("size", [2, 7, SYMBOLS_PER_REQUEST])
@pytest.mark.parametrize("where", ["first", "middle", "last"])
def test_best_bid_ask_resends_the_others_once_when_its_answer_names_the_pair(
    client: Client, http: HttpMock, size: int, where: str
):
    # GIVEN the refusal names the unknown pair, and the other symbols are answered
    asked = symbols(size)
    unknown = asked[{"first": 0, "middle": size // 2, "last": size - 1}[where]]
    others = [s for s in asked if s != unknown]
    refuse(BID_ASK, http, asked, unknown)
    answer(BID_ASK, http, others)

    entries = BID_ASK.call(keyed(client), asked)

    assert_entries(BID_ASK, entries, asked, {unknown})
    assert sent_symbols(http) == [asked, others]


def test_best_bid_ask_searches_when_its_answer_names_no_symbol_sent(client: Client, http: HttpMock):
    # GIVEN every refusal's detail names a symbol the request didn't send
    asked = symbols(7)
    unknown = asked[3]
    for start in range(len(asked)):
        for end in range(start + 1, len(asked) + 1):
            run = asked[start:end]
            if unknown in run:
                refuse(BID_ASK, http, run, "OTHER-USD")
            else:
                answer(BID_ASK, http, run)

    entries = BID_ASK.call(keyed(client), asked)

    assert_entries(BID_ASK, entries, asked, {unknown})
    assert 1 <= len(http.calls) - 1 <= search_bound(len(asked))


# Several unknown pairs in one request (AC-231-several)


@pytest.mark.parametrize(
    "positions",
    [pytest.param([2, 7], id="apart"), pytest.param([3, 4], id="adjacent"), [0, 5, 9]],
)
def test_the_trading_pairs_search_finds_every_unknown_pair(
    client: Client, http: HttpMock, positions: list[int]
):
    asked = symbols(10)
    unknown = {asked[i] for i in positions}
    serve_every_run(PAIRS, http, asked, unknown)

    entries = PAIRS.call(keyed(client), asked)

    assert_entries(PAIRS, entries, asked, unknown)
    assert len(http.calls) - 1 <= len(unknown) * search_bound(len(asked))


def test_best_bid_ask_sends_one_more_request_per_unknown_pair(client: Client, http: HttpMock):
    # GIVEN three unknown pairs; each refusal names the first one left in its request
    asked = symbols(10)
    unknown = [asked[1], asked[4], asked[8]]
    requests = [[s for s in asked if s not in unknown[:dropped]] for dropped in range(4)]
    for run, named in zip(requests, unknown, strict=False):
        refuse(BID_ASK, http, run, named)
    answer(BID_ASK, http, requests[-1])

    entries = BID_ASK.call(keyed(client), asked)

    assert_entries(BID_ASK, entries, asked, set(unknown))
    assert sent_symbols(http) == requests


@pytest.mark.parametrize("read", READS)
def test_every_symbol_unknown_gives_every_entry(client: Client, http: HttpMock, read: Read):
    asked = symbols(5)
    serve_every_run(read, http, asked, set(asked))

    entries = read.call(keyed(client), asked)

    assert entries == [UnknownSymbol(s) for s in asked]


# Any other refusal raises for the whole call (AC-231-not-symbol)


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(("status", "body"), OTHER_REFUSALS)
def test_another_refusal_of_the_first_request_raises_and_sends_nothing_more(
    client: Client, http: HttpMock, read: Read, status: int, body: dict[str, Any]
):
    asked = ["BTC-USD", UNKNOWN]
    answer(read, http, asked, status=status, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        read.call(keyed(client), asked)

    assert (raised.value.status, raised.value.body) == (status, body)
    assert sent_symbols(http) == [asked]


@pytest.mark.parametrize(("status", "body"), OTHER_REFUSALS)
def test_another_refusal_of_a_trading_pairs_search_request_raises_and_sends_nothing_more(
    client: Client, http: HttpMock, status: int, body: dict[str, Any]
):
    # GIVEN the first request is refused for an unknown pair, and every request the search
    # sends is refused another way
    asked = ["BTC-USD", "ETH-USD", UNKNOWN, "SOL-USD"]
    refuse(PAIRS, http, asked, UNKNOWN)
    for start in range(len(asked)):
        for end in range(start + 1, len(asked) + 1):
            if asked[start:end] != asked:
                answer(PAIRS, http, asked[start:end], status=status, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        PAIRS.call(keyed(client), asked)

    assert (raised.value.status, raised.value.body) == (status, body)
    assert len(http.calls) == 2


@pytest.mark.parametrize(("status", "body"), OTHER_REFUSALS)
def test_another_refusal_of_a_best_bid_ask_resend_raises_and_sends_nothing_more(
    client: Client, http: HttpMock, status: int, body: dict[str, Any]
):
    asked = ["BTC-USD", UNKNOWN, "ETH-USD"]
    others = ["BTC-USD", "ETH-USD"]
    refuse(BID_ASK, http, asked, UNKNOWN)
    answer(BID_ASK, http, others, status=status, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        BID_ASK.call(keyed(client), asked)

    assert (raised.value.status, raised.value.body) == (status, body)
    assert sent_symbols(http) == [asked, others]


# The rate limit while searching (AC-231-429)

RATE_LIMITED = {"status": 429, "headers": {"Retry-After": "2"}}


def search_request(read: Read, asked: list[str]) -> list[str]:
    """The first request the search sends for ``UNKNOWN`` in ``asked``."""
    return asked[:1] if read is PAIRS else [s for s in asked if s != UNKNOWN]


@pytest.mark.parametrize("read", READS)
def test_a_429_while_searching_is_waited_out(
    client: Client, harness_run: HarnessRun, http: HttpMock, read: Read
):
    # GIVEN the search's first request is answered 429 once, then answered
    asked = ["BTC-USD", UNKNOWN]
    refuse(read, http, asked, UNKNOWN)
    retried = search_request(read, asked)
    answer(read, http, retried, **RATE_LIMITED)
    answer(read, http, retried)
    start = harness_run.clock.now()

    entries = read.call(keyed(client), asked)

    assert_entries(read, entries, asked, {UNKNOWN})
    assert sent_symbols(http) == [asked, retried, retried]
    assert harness_run.clock.now() >= start + 2


@pytest.mark.parametrize("read", READS)
def test_a_429_past_the_retries_while_searching_raises_for_the_whole_call(
    client: Client, http: HttpMock, read: Read
):
    asked = ["BTC-USD", UNKNOWN]
    refuse(read, http, asked, UNKNOWN)
    retried = search_request(read, asked)
    answer(read, http, retried, **RATE_LIMITED)

    with pytest.raises(RetryLaterError) as raised:
        read.call(keyed(client), asked)

    assert raised.value.status == 429
    sent = sent_symbols(http)
    assert sent[0] == asked
    assert len(sent) > 2
    assert all(run == retried for run in sent[1:])
