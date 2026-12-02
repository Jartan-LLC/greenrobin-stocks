"""The trading-pair reads on both clients.

Every request is checked as the mock received it: a signed GET to the v1 path, with the
exact query, and no body. Pages follow ``next`` links on the official host only.
"""

from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiTradingPair,
    RequestFailedError,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownSymbol,
)
from greenrobin_stocks._crypto_trading_api.reads import TRADING_PAIRS_PATH
from greenrobin_stocks._crypto_trading_api.signed import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    FAKE_VERIFY_KEY,
    assert_signed,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

PAIRS = OFFICIAL_HOST + TRADING_PAIRS_PATH
PAGE_2 = f"{PAIRS}?cursor=synthetic-c2"
PAGE_3 = f"{PAIRS}?cursor=synthetic-c3"
NO_QUERY: dict[str, str] = {}


def pair(name: str, /, **fields: Any) -> dict[str, Any]:
    """A synthetic v1 pair: decimal strings with trailing zeros kept."""
    asset, _, quote = name.partition("-")
    return {
        "symbol": name,
        "asset_code": asset,
        "quote_code": quote,
        "quote_increment": "0.010000",
        "asset_increment": "0.000000010",
        "min_order_size": "0.000001000",
        "max_order_size": "20.0000000000",
        "status": "tradable",
        **fields,
    }


def page(results: list[Any], next_link: str | None = None) -> dict[str, Any]:
    return {"next": next_link, "previous": None, "results": results}


def keyed(client: Client) -> Client:
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    return client


def assert_signed_gets(http: HttpMock, run: HarnessRun, raw_paths: list[str]) -> None:
    """Every call a signed GET with no body, to the paths and queries given, in order."""
    assert [c.request.url.raw_path.decode() for c in http.calls] == raw_paths
    for call in http.calls:
        assert call.request.method == "GET"
        assert call.request.url.host == "trading.robinhood.com"
        assert call.request.content == b""
        assert_signed(
            call.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=run.clock.now()
        )


def three_pages(http: HttpMock, *, query: dict[str, Any], results: list[list[Any]]) -> None:
    http.get(PAIRS, query=query, json=page(results[0], PAGE_2))
    http.get(PAGE_2, json=page(results[1], PAGE_3))
    http.get(PAGE_3, json=page(results[2]))


# Every pair from every page, flat, in Robinhood's order


def test_every_pair_from_three_pages_in_order_with_exact_increments(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    three_pages(
        http,
        query=NO_QUERY,
        results=[[pair("BTC-USD"), pair("ETH-USD")], [pair("DOGE-USD")], [pair("SOL-USD")]],
    )

    pairs = keyed(client).get_crypto_api_trading_pairs()

    assert [p.symbol for p in pairs] == ["BTC-USD", "ETH-USD", "DOGE-USD", "SOL-USD"]
    assert all(isinstance(p, CryptoApiTradingPair) for p in pairs)
    first = pairs[0]
    assert first.asset_increment is not None
    assert first.asset_increment.as_tuple() == Decimal("0.000000010").as_tuple()
    assert first.quote_increment == Decimal("0.010000")
    assert first.min_order_size == Decimal("0.000001000")
    assert first.max_order_size == Decimal("20.0000000000")
    assert_signed_gets(
        http,
        harness_run,
        [
            TRADING_PAIRS_PATH,
            f"{TRADING_PAIRS_PATH}?cursor=synthetic-c2",
            f"{TRADING_PAIRS_PATH}?cursor=synthetic-c3",
        ],
    )


def test_no_pairs_give_an_empty_list(client: Client, http: HttpMock):
    http.get(PAIRS, query=NO_QUERY, json=page([]))

    assert keyed(client).get_crypto_api_trading_pairs() == []


# A page that fails, has no results, or links off the host raises


def read_all(client: Client) -> object:
    return client.get_crypto_api_trading_pairs()


def read_some(client: Client) -> object:
    return client.get_crypto_api_trading_pairs_by_symbols(["BTC-USD"])


READS = [pytest.param(read_all, id="all"), pytest.param(read_some, id="by_symbols")]


def first_page(http: HttpMock, read: object, next_link: str) -> None:
    query = NO_QUERY if read is read_all else {"symbol": "BTC-USD"}
    http.get(PAIRS, query=query, json=page([pair("BTC-USD")], next_link))


@pytest.mark.parametrize("read", READS)
def test_a_failing_later_page_raises_and_returns_nothing(client: Client, http: HttpMock, read: Any):
    first_page(http, read, PAGE_2)
    http.get(PAGE_2, status=500, json={"type": "server_error", "errors": []})

    with pytest.raises(RequestFailedError) as raised:
        read(keyed(client))

    assert getattr(raised.value, "status", None) == 500
    assert len(http.calls) == 2


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize("answer", [{"next": None}, {"results": "synthetic"}, ["synthetic"]])
def test_a_later_page_without_results_raises(
    client: Client, http: HttpMock, read: Any, answer: object
):
    first_page(http, read, PAGE_2)
    http.get(PAGE_2, json=answer)

    with pytest.raises(UnexpectedResponseError):
        read(keyed(client))

    assert len(http.calls) == 2


@pytest.mark.parametrize("read", READS)
def test_a_next_link_off_the_host_is_never_sent(client: Client, http: HttpMock, read: Any):
    first_page(http, read, "https://elsewhere.example.com/api/v1/crypto/trading/trading_pairs/")

    with pytest.raises(UnexpectedResponseError):
        read(keyed(client))

    assert len(http.calls) == 1


# The pairs of the symbols named


def test_one_str_is_one_symbol_trimmed_and_upper_cased(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(PAIRS, query={"symbol": "BTC-USD"}, json=page([pair("BTC-USD")]))

    pairs = keyed(client).get_crypto_api_trading_pairs_by_symbols("  btc-usd ")

    assert [p.symbol for p in pairs if isinstance(p, CryptoApiTradingPair)] == ["BTC-USD"]
    assert len(pairs) == 1
    assert_signed_gets(http, harness_run, [f"{TRADING_PAIRS_PATH}?symbol=BTC-USD"])


def test_symbols_are_sent_once_in_first_asked_order_and_matched_by_symbol(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    query = {"symbol": ["ETH-USD", "BTC-USD", "DOGE-USD"]}
    http.get(PAIRS, query=query, json=page([pair("DOGE-USD"), pair("BTC-USD")], PAGE_2))
    http.get(PAGE_2, json=page([pair("ETH-USD", min_order_size="0.0100")]))

    pairs = keyed(client).get_crypto_api_trading_pairs_by_symbols(
        iter(["eth-usd", "BTC-USD", " ETH-USD", "doge-usd"])
    )

    assert [p.symbol for p in pairs if isinstance(p, CryptoApiTradingPair)] == [
        "ETH-USD",
        "BTC-USD",
        "DOGE-USD",
    ]
    eth = pairs[0]
    assert isinstance(eth, CryptoApiTradingPair)
    assert eth.min_order_size == Decimal("0.0100")
    assert_signed_gets(
        http,
        harness_run,
        [
            f"{TRADING_PAIRS_PATH}?symbol=ETH-USD&symbol=BTC-USD&symbol=DOGE-USD",
            f"{TRADING_PAIRS_PATH}?cursor=synthetic-c2",
        ],
    )


# A symbol the answer leaves out is marked in place


def test_a_symbol_left_out_holds_unknown_symbol_in_its_place(client: Client, http: HttpMock):
    http.get(PAIRS, query={"symbol": ["ZZZ-USD", "BTC-USD"]}, json=page([pair("BTC-USD")]))

    pairs = keyed(client).get_crypto_api_trading_pairs_by_symbols(["zzz-usd", "BTC-USD"])

    assert pairs[0] == UnknownSymbol("ZZZ-USD")
    assert isinstance(pairs[1], CryptoApiTradingPair)
    assert pairs[1].symbol == "BTC-USD"
    assert len(pairs) == 2


# Nothing sent for no symbols or a bad one


def test_an_empty_iterable_returns_an_empty_list_and_sends_nothing(client: Client, http: HttpMock):
    assert keyed(client).get_crypto_api_trading_pairs_by_symbols([]) == []
    assert http.calls == []


@pytest.mark.parametrize(
    ("input_symbols", "error", "match"),
    [
        (5, TypeError, "input_symbols must be a str or an iterable of str, not int"),
        (["BTC-USD", 5], TypeError, r"input_symbols\[1\] must be a str, not int"),
        (["BTC-USD", "  "], ValueError, r"input_symbols\[1\] is empty after trimming"),
        ("", ValueError, "input_symbols is empty after trimming"),
    ],
)
def test_a_bad_symbol_raises_before_anything_is_sent(
    client: Client, http: HttpMock, input_symbols: Any, error: type[Exception], match: str
):
    with pytest.raises(error, match=match):
        keyed(client).get_crypto_api_trading_pairs_by_symbols(input_symbols)

    assert http.calls == []


# An answer that doesn't fit the symbols sent


@pytest.mark.parametrize(
    ("results", "detail"),
    [
        pytest.param(
            [pair("BTC-USD"), pair("ETH-USD")],
            "a result's symbol matches no symbol sent",
            id="not-asked",
        ),
        pytest.param(
            [pair("BTC-USD"), pair("BTC-USD")], "two results have the same symbol", id="twice"
        ),
        pytest.param(
            [pair("BTC-USD", symbol=None)],
            "a result's symbol matches no symbol sent",
            id="no-symbol",
        ),
        pytest.param(
            [pair("BTC-USD", symbol="")],
            "a result's symbol matches no symbol sent",
            id="empty-symbol",
        ),
        pytest.param(["synthetic"], "a result isn't an object", id="not-an-object"),
    ],
)
def test_a_result_that_doesnt_fit_raises_unexpected_response(
    client: Client, http: HttpMock, results: list[Any], detail: str
):
    http.get(PAIRS, query={"symbol": "BTC-USD"}, json=page(results))

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).get_crypto_api_trading_pairs_by_symbols("BTC-USD")

    assert str(raised.value).endswith(f": {detail}")
    assert (raised.value.status, raised.value.body) == (None, results)
    assert raised.value.url == f"{OFFICIAL_HOST}/api/{{id}}/crypto/trading/trading_pairs/"


def test_a_duplicate_across_pages_raises_unexpected_response(client: Client, http: HttpMock):
    http.get(PAIRS, query={"symbol": "BTC-USD"}, json=page([pair("BTC-USD")], PAGE_2))
    http.get(PAGE_2, json=page([pair("BTC-USD")]))

    with pytest.raises(UnexpectedResponseError, match=r"two results have the same symbol$"):
        keyed(client).get_crypto_api_trading_pairs_by_symbols("BTC-USD")


# Robinhood refuses the whole request, as it answers live, for a symbol it doesn't list; its
# detail (synthetic here) doesn't name the symbol


def test_a_symbol_robinhood_doesnt_list_refuses_the_whole_request(client: Client, http: HttpMock):
    body = {"type": "validation_error", "errors": [{"attr": "symbol", "detail": "synthetic"}]}
    http.get(PAIRS, query={"symbol": ["BTC-USD", "ZZZQ-USD"]}, status=400, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        keyed(client).get_crypto_api_trading_pairs_by_symbols(["BTC-USD", "ZZZQ-USD"])

    assert type(raised.value) is RequestRefusedError
    assert (raised.value.status, raised.value.body) == (400, body)
    assert len(http.calls) == 1
