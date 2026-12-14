"""The best bid and ask read on both clients.

One signed GET with the symbols' query and no paging; the results are matched by symbol
through the same rules as the by-symbols pair read. The prices are JSON numbers in v1, written
here from Python floats, so the fixtures keep them to at most 15 significant digits.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiBidAsk,
    RequestRefusedError,
    UnexpectedResponseError,
    UnknownSymbol,
    UnreadableFieldError,
)
from greenrobin_stocks._crypto_trading_api.reads import BEST_BID_ASK_PATH
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    FAKE_VERIFY_KEY,
    assert_signed,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

BID_ASK = OFFICIAL_HOST + BEST_BID_ASK_PATH


def quote(name: str, /, **fields: Any) -> dict[str, Any]:
    return {
        "symbol": name,
        "price": 62345.67,
        "bid_inclusive_of_sell_spread": 62200.1,
        "sell_spread": 0.0023,
        "ask_inclusive_of_buy_spread": 62490.25,
        "buy_spread": 0.0023,
        "timestamp": "2031-04-17T12:30:00.123456-04:00",
        **fields,
    }


def keyed(client: Client) -> Client:
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    return client


def test_one_signed_get_with_the_symbols_matched_by_symbol(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(
        BID_ASK,
        query={"symbol": ["ETH-USD", "BTC-USD", "ZZZ-USD"]},
        json={"results": [quote("BTC-USD"), quote("ETH-USD", price=3456.78)]},
    )

    quotes = keyed(client).get_crypto_api_best_bid_ask(
        [" eth-usd", "BTC-USD", "zzz-usd", "ETH-USD"]
    )

    assert len(quotes) == 3
    eth, btc, unknown = quotes
    assert isinstance(eth, CryptoApiBidAsk)
    assert isinstance(btc, CryptoApiBidAsk)
    assert (eth.symbol, eth.price) == ("ETH-USD", Decimal("3456.78"))
    assert btc.price == Decimal("62345.67")
    assert btc.bid_inclusive_of_sell_spread == Decimal("62200.1")
    assert btc.sell_spread == Decimal("0.0023")
    assert btc.ask_inclusive_of_buy_spread == Decimal("62490.25")
    assert btc.buy_spread == Decimal("0.0023")
    assert btc.timestamp == datetime(2031, 4, 17, 16, 30, 0, 123456, tzinfo=UTC)
    assert btc.timestamp is not None
    assert btc.timestamp.tzinfo is not None
    assert btc.raw["symbol"] == "BTC-USD"
    assert unknown == UnknownSymbol("ZZZ-USD")
    (call,) = http.calls
    assert call.request.method == "GET"
    assert call.request.url.raw_path.decode() == (
        f"{BEST_BID_ASK_PATH}?symbol=ETH-USD&symbol=BTC-USD&symbol=ZZZ-USD"
    )
    assert call.request.content == b""
    assert_signed(
        call.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=harness_run.clock.now()
    )


def test_one_str_is_a_list_of_one(client: Client, http: HttpMock):
    http.get(BID_ASK, query={"symbol": "BTC-USD"}, json={"results": [quote("BTC-USD")]})

    (btc,) = keyed(client).get_crypto_api_best_bid_ask("btc-usd")

    assert isinstance(btc, CryptoApiBidAsk)
    assert btc.symbol == "BTC-USD"


def test_an_empty_iterable_returns_an_empty_list_and_sends_nothing(client: Client, http: HttpMock):
    assert keyed(client).get_crypto_api_best_bid_ask(()) == []
    assert http.calls == []


@pytest.mark.parametrize(
    ("input_symbols", "error"),
    [(None, TypeError), ([b"BTC-USD"], TypeError), (["BTC-USD", ""], ValueError)],
)
def test_a_bad_symbol_raises_before_anything_is_sent(
    client: Client, http: HttpMock, input_symbols: Any, error: type[Exception]
):
    with pytest.raises(error, match="input_symbols"):
        keyed(client).get_crypto_api_best_bid_ask(input_symbols)

    assert http.calls == []


@pytest.mark.parametrize(
    ("results", "detail"),
    [
        pytest.param(
            [quote("BTC-USD"), quote("ETH-USD")],
            "a result's symbol matches no symbol sent",
            id="not-asked",
        ),
        pytest.param(
            [quote("BTC-USD"), quote("BTC-USD")], "two results have the same symbol", id="twice"
        ),
        pytest.param(
            [quote("BTC-USD", symbol=None)],
            "a result's symbol matches no symbol sent",
            id="no-symbol",
        ),
        pytest.param(["synthetic"], "a result isn't an object", id="not-an-object"),
    ],
)
def test_a_result_that_doesnt_fit_raises_unexpected_response(
    client: Client, http: HttpMock, results: list[Any], detail: str
):
    http.get(BID_ASK, query={"symbol": "BTC-USD"}, json={"results": results})

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).get_crypto_api_best_bid_ask("BTC-USD")

    assert str(raised.value).endswith(f": {detail}")
    assert raised.value.status is None
    assert raised.value.body == {"results": results}
    assert raised.value.url == f"{OFFICIAL_HOST}/api/{{id}}/crypto/marketdata/best_bid_ask/"


@pytest.mark.parametrize("answer", [{}, {"results": None}, ["synthetic"]])
def test_an_answer_without_a_results_list_raises_unexpected_response(
    client: Client, http: HttpMock, answer: object
):
    http.get(BID_ASK, query={"symbol": "BTC-USD"}, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).get_crypto_api_best_bid_ask("BTC-USD")

    assert str(raised.value).endswith(": no results list")
    assert (raised.value.status, raised.value.body) == (None, answer)


def test_a_timestamp_without_a_zone_names_the_field(client: Client, http: HttpMock):
    http.get(
        BID_ASK,
        query={"symbol": "BTC-USD"},
        json={"results": [quote("BTC-USD", timestamp="2031-04-17T12:30:00")]},
    )

    with pytest.raises(UnreadableFieldError, match=r"^CryptoApiBidAsk\.timestamp: expected"):
        keyed(client).get_crypto_api_best_bid_ask("BTC-USD")


def test_a_refused_request_raises_for_the_whole_call(client: Client, http: HttpMock):
    http.get(BID_ASK, query={"symbol": "BTC-USD"}, status=400, json={"type": "validation_error"})

    with pytest.raises(RequestRefusedError) as raised:
        keyed(client).get_crypto_api_best_bid_ask("BTC-USD")

    assert raised.value.status == 400


# Robinhood refuses the whole request, as it answers live, for a symbol it doesn't list or
# won't quote, and for more than 100 distinct symbols


@pytest.mark.parametrize(
    ("symbols", "detail"),
    [
        pytest.param(["BTC-USD", "ZZZQ-USD"], "Invalid symbol: ZZZQ-USD", id="unlisted"),
        pytest.param(["BTC-USD", "DAI-USD"], "Invalid symbol: DAI-USD", id="untradable"),
        pytest.param(
            [f"S{n}-USD" for n in range(101)], "Too many symbols requested", id="over-100"
        ),
    ],
)
def test_a_symbol_robinhood_refuses_refuses_the_whole_request(
    client: Client, http: HttpMock, symbols: list[str], detail: str
):
    body = {"type": "validation_error", "errors": [{"attr": "symbol", "detail": detail}]}
    http.get(BID_ASK, query={"symbol": symbols}, status=400, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        keyed(client).get_crypto_api_best_bid_ask(symbols)

    assert (raised.value.status, raised.value.body) == (400, body)
    assert len(http.calls) == 1
