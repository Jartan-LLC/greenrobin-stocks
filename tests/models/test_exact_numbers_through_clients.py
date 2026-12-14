"""Exact model numbers through client methods, with ``.raw`` and the raw requests kept plain.

Each case runs on ``Client`` and ``AsyncClient`` through the harness; ``HttpMock`` answers
with the raw bytes of a JSON body holding numbers of more than 15 significant digits, which
a Python float can't hold.
"""

import json
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import Client, CryptoApiBidAsk
from greenrobin_stocks._crypto_trading_api.reads import BEST_BID_ASK_PATH, ESTIMATED_PRICE_PATH
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.accounts.history.support import (
    DEFAULT,
    chart,
    received_points,
    register_history,
    register_listing,
)
from tests.accounts.history.support import listing as account_listing
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import keyed
from tests.models.test_exact_decode import leaves

pytestmark = pytest.mark.unit

JSON = {"Content-Type": "application/json"}
LONG_PRICE = "62345.6789012345678901"
LONG_SPREAD = "0.00230000000000000001"
BID_ASK = OFFICIAL_HOST + BEST_BID_ASK_PATH
BID_ASK_RAW_PATH = BEST_BID_ASK_PATH + "?symbol=BTC-USD"
BID_ASK_BODY = (
    '{"results": [{"symbol": "BTC-USD", "price": ' + LONG_PRICE + ", "
    '"bid_inclusive_of_sell_spread": 62200.1, "sell_spread": ' + LONG_SPREAD + ", "
    '"ask_inclusive_of_buy_spread": 62490.25, "buy_spread": 0.0023, '
    '"timestamp": "2031-04-17T12:30:00.123456-04:00", "sequence": 12345678901234567890}]}'
).encode()
ORDERS_PATH = "/api/v2/crypto/trading/orders/?account_number=X1"
ORDERS = OFFICIAL_HOST + "/api/v2/crypto/trading/orders/"
PLACED = {"id": "c0ffee00-0000-4000-8000-000000000001", "state": "open"}
ESTIMATE = OFFICIAL_HOST + ESTIMATED_PRICE_PATH


def number_types(value: object) -> set[type]:
    """The types of every number leaf of a decoded JSON value."""
    return {
        type(leaf)
        for leaf in leaves(value)
        if not isinstance(leaf, (str, bool)) and leaf is not None
    }


def answer_bid_ask(http: HttpMock) -> None:
    http.get(BID_ASK, query={"symbol": "BTC-USD"}, body=BID_ASK_BODY, headers=JSON)


# The official API's typed read


def test_a_typed_read_keeps_every_digit_while_its_raw_stays_plain(client: Client, http: HttpMock):
    answer_bid_ask(http)

    (quote,) = keyed(client).get_crypto_api_best_bid_ask(["BTC-USD"])

    assert isinstance(quote, CryptoApiBidAsk)
    assert str(quote.price) == LONG_PRICE
    assert str(quote.sell_spread) == LONG_SPREAD
    assert quote.raw == json.loads(BID_ASK_BODY)["results"][0]
    assert number_types(quote.raw) == {int, float}


def test_a_typed_reads_raw_dumps_as_the_plain_decode_does(client: Client, http: HttpMock):
    answer_bid_ask(http)

    (quote,) = keyed(client).get_crypto_api_best_bid_ask(["BTC-USD"])

    assert isinstance(quote, CryptoApiBidAsk)
    assert json.dumps(quote.raw) == json.dumps(json.loads(BID_ASK_BODY)["results"][0])


# The raw requests


def test_a_raw_get_returns_plain_ints_and_floats(client: Client, http: HttpMock):
    answer_bid_ask(http)

    value = keyed(client).get_crypto_api_raw(BID_ASK_RAW_PATH)

    assert value == json.loads(BID_ASK_BODY)
    assert number_types(value) == {int, float}


def test_a_value_read_by_a_raw_get_posts_back_as_the_plain_decode_does(
    client: Client, http: HttpMock
):
    answer_bid_ask(http)
    http.post(ORDERS, status=201, json=PLACED)
    keyed(client)
    value: Any = client.get_crypto_api_raw(BID_ASK_RAW_PATH)

    client.post_crypto_api_raw(ORDERS_PATH, json=value)
    client.post_crypto_api_raw(ORDERS_PATH, json=json.loads(BID_ASK_BODY))

    posted, plain = (call.request.content for call in http.calls if call.request.method == "POST")
    assert posted == plain


# The estimated price's echo check, whose float comparison stays


def test_a_quantity_echoed_to_a_floats_precision_still_matches(client: Client, http: HttpMock):
    sent = Decimal("0.12345678901234567891")
    echoed = repr(float(sent))
    body = (
        '{"results": [{"symbol": "BTC-USD", "side": "ask", "price": 62490.25, '
        '"quantity": ' + echoed + "}]}"
    )
    http.get(ESTIMATE, body=body, headers=JSON)

    result = keyed(client).get_crypto_api_estimated_price("BTC-USD", sent, "ask")

    assert result.quantity == Decimal(echoed)
    assert result.quantity != sent


# A routine that rebuilds the payload around the decoded leaves (E-9)


def test_a_history_point_rebuilt_by_its_routine_reads_every_digit(client: Client, http: HttpMock):
    payload = chart()
    received_points(payload)[0]["y"] = "Y-PLACEHOLDER"
    body = json.dumps(payload).replace('"Y-PLACEHOLDER"', LONG_PRICE).encode()
    register_listing(http, account_listing())
    register_history(http, DEFAULT, body=body, headers=JSON)

    series = client.get_historical_portfolio()

    assert series.points is not None
    point = series.points[0]
    assert str(point.y) == LONG_PRICE
    assert point.raw["y"] == float(LONG_PRICE)
    assert type(point.raw["y"]) is float
