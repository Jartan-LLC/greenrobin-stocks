"""The estimated-price read on both clients.

Every argument is checked, in argument order, before anything is sent, and before the
keys check. The answer must hold exactly one estimate for the symbol, side and quantity
sent; a quantity answered as a JSON number matches at the float's precision. Robinhood
documents no answer form for an unknown symbol, so no answer is mapped to
``UnknownCryptoPairError``: Robinhood's refusal raises as the request path raises it, and an
answer without the entry raises ``UnexpectedResponseError``.
"""

import json
from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiEstimatedPrice,
    CryptoApiKeysMissingError,
    IncompleteResponseError,
    RequestRefusedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._crypto_trading_api.reads import ESTIMATED_PRICE_PATH
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    FAKE_VERIFY_KEY,
    assert_signed,
)
from tests.harness import HarnessRun
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

ESTIMATE = OFFICIAL_HOST + ESTIMATED_PRICE_PATH


def estimate(quantity: object, *, name: str = "BTC-USD", side: str = "ask") -> dict[str, Any]:
    return {
        "symbol": name,
        "side": side,
        "price": 62490.25,
        "quantity": quantity,
        "bid_inclusive_of_sell_spread": 62200.1,
        "sell_spread": 0.0023,
        "ask_inclusive_of_buy_spread": 62490.25,
        "buy_spread": 0.0023,
        "timestamp": "2031-04-17T12:30:00Z",
    }


def keyed(client: Client) -> Client:
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    return client


def answers(http: HttpMock, quantity: str, results: list[Any], *, side: str = "ask") -> None:
    http.get(
        ESTIMATE,
        query={"symbol": "BTC-USD", "side": side, "quantity": quantity},
        json={"results": results},
    )


# One estimate, the quantity sent exactly as given


def test_the_quantity_is_sent_as_its_plain_decimal_never_rounded(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    answers(http, "0.00012300", [estimate(0.000123)])

    result = keyed(client).get_crypto_api_estimated_price(" btc-usd", Decimal("0.00012300"), "ask")

    assert isinstance(result, CryptoApiEstimatedPrice)
    assert (result.symbol, result.side) == ("BTC-USD", "ask")
    assert result.price == Decimal("62490.25")
    assert result.quantity == Decimal("0.000123")
    assert result.bid_inclusive_of_sell_spread == Decimal("62200.1")
    assert result.sell_spread == Decimal("0.0023")
    assert result.ask_inclusive_of_buy_spread == Decimal("62490.25")
    assert result.buy_spread == Decimal("0.0023")
    assert result.raw["quantity"] == 0.000123
    (call,) = http.calls
    assert call.request.method == "GET"
    assert call.request.url.raw_path.decode() == (
        f"{ESTIMATED_PRICE_PATH}?symbol=BTC-USD&side=ask&quantity=0.00012300"
    )
    assert call.request.content == b""
    assert_signed(
        call.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=harness_run.clock.now()
    )


@pytest.mark.parametrize(
    ("quantity", "sent", "answered"),
    [(2, "2", 2), ("1.50", "1.50", "1.5"), (Decimal("1E-7"), "0.0000001", 1e-07)],
)
def test_an_int_a_str_and_a_decimal_are_accepted(
    client: Client, http: HttpMock, quantity: object, sent: str, answered: object
):
    answers(http, sent, [estimate(answered, side="bid")], side="bid")

    result = keyed(client).get_crypto_api_estimated_price("BTC-USD", quantity, "bid")  # pyright: ignore[reportArgumentType]

    assert result.side == "bid"


# The quantity refused before anything is sent


@pytest.mark.parametrize(
    ("quantity", "error", "match"),
    [
        (True, TypeError, "quantity must be a Decimal, a str or an int, not bool"),
        (0.5, TypeError, r"quantity must be a Decimal, a str or an int, not float; to pass"),
        ([1], TypeError, "quantity must be a Decimal, a str or an int, not list"),
        ("1,5", ValueError, "quantity must be a finite decimal number, not '1,5'"),
        (Decimal("NaN"), ValueError, "quantity must be a finite decimal number"),
        (Decimal("-Infinity"), ValueError, "quantity must be a finite decimal number"),
        (0, ValueError, "^quantity must be greater than zero, not 0$"),
        ("-1.50", ValueError, r"^quantity must be greater than zero, not -1\.50$"),
        (Decimal("-1E-8"), ValueError, r"^quantity must be greater than zero, not -0\.00000001$"),
    ],
)
def test_a_bad_quantity_raises_naming_it_and_sends_nothing(
    client: Client, http: HttpMock, quantity: object, error: type[Exception], match: str
):
    with pytest.raises(error, match=match):
        keyed(client).get_crypto_api_estimated_price("BTC-USD", quantity, "ask")  # pyright: ignore[reportArgumentType]

    assert http.calls == []


# The side refused before anything is sent


@pytest.mark.parametrize(
    ("side", "error", "match"),
    [
        (1, TypeError, "^side must be a str, not int$"),
        (None, TypeError, "^side must be a str, not NoneType$"),
        ("both", ValueError, "^side must be one of 'bid', 'ask', not 'both'$"),
        ("BID", ValueError, "^side must be one of 'bid', 'ask', not 'BID'$"),
        ("", ValueError, "^side must be one of 'bid', 'ask', not ''$"),
        (" ask", ValueError, "^side must be one of 'bid', 'ask', not ' ask'$"),
    ],
)
def test_a_bad_side_raises_listing_both_sides_and_sends_nothing(
    client: Client, http: HttpMock, side: object, error: type[Exception], match: str
):
    with pytest.raises(error, match=match):
        keyed(client).get_crypto_api_estimated_price("BTC-USD", "1", side)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


# The symbol refused before sending; an unknown one raises


@pytest.mark.parametrize(
    ("symbol", "error", "match"),
    [
        (5, TypeError, "^symbol must be a str, not int$"),
        (["BTC-USD"], TypeError, "^symbol must be a str, not list$"),
        ("   ", ValueError, "^symbol must not be empty or blank$"),
    ],
)
def test_a_bad_symbol_raises_and_sends_nothing(
    client: Client, http: HttpMock, symbol: object, error: type[Exception], match: str
):
    with pytest.raises(error, match=match):
        keyed(client).get_crypto_api_estimated_price(symbol, "1", "ask")  # pyright: ignore[reportArgumentType]

    assert http.calls == []


def test_the_arguments_are_checked_in_order_before_the_keys(
    logged_out_client: Client, http: HttpMock
):
    with pytest.raises(TypeError, match=r"^symbol"):
        logged_out_client.get_crypto_api_estimated_price(5, 0, None)  # pyright: ignore[reportArgumentType]
    with pytest.raises(ValueError, match=r"^quantity"):
        logged_out_client.get_crypto_api_estimated_price("BTC-USD", 0, None)  # pyright: ignore[reportArgumentType]
    with pytest.raises(TypeError, match=r"^side"):
        logged_out_client.get_crypto_api_estimated_price("BTC-USD", 1, None)  # pyright: ignore[reportArgumentType]
    with pytest.raises(CryptoApiKeysMissingError):
        logged_out_client.get_crypto_api_estimated_price("BTC-USD", 1, "ask")

    assert http.calls == []


def test_an_answer_without_the_entry_raises_unexpected_response(client: Client, http: HttpMock):
    answers(http, "1", [])

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).get_crypto_api_estimated_price("BTC-USD", "1", "ask")

    assert str(raised.value).endswith(
        f": the answer doesn't hold exactly one estimate; {ANSWER_CLAUSE}"
    )
    assert (raised.value.status, raised.value.body) == (None, {"results": []})


def test_a_refusal_of_an_unknown_symbol_raises_as_the_request_path_does(
    client: Client, http: HttpMock
):
    http.get(ESTIMATE, status=404, json={"type": "client_error", "errors": []})

    with pytest.raises(RequestRefusedError) as raised:
        keyed(client).get_crypto_api_estimated_price("ZZZ-USD", "1", "ask")

    assert raised.value.status == 404


# An answer that isn't exactly the estimate asked for


@pytest.mark.parametrize(
    ("results", "detail"),
    [
        pytest.param([estimate("1"), estimate("1")], "doesn't hold exactly one estimate", id="two"),
        pytest.param([estimate("1", name="ETH-USD")], "isn't for the symbol", id="another-symbol"),
        pytest.param([estimate("1", side="bid")], "isn't for the symbol", id="another-side"),
        pytest.param([estimate("1.0001")], "isn't for the symbol", id="another-quantity"),
        pytest.param([estimate(1.0001)], "isn't for the symbol", id="another-json-number-quantity"),
    ],
)
def test_an_answer_that_isnt_the_estimate_asked_raises_unexpected_response(
    client: Client, http: HttpMock, results: list[Any], detail: str
):
    answers(http, "1", results)

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).get_crypto_api_estimated_price("BTC-USD", "1", "ask")

    assert detail in str(raised.value)
    assert (raised.value.status, raised.value.body) == (None, {"results": results})


@pytest.mark.parametrize("field", ["symbol", "side", "quantity"])
def test_an_estimate_without_a_field_it_is_matched_by_raises_incomplete_response(
    client: Client, http: HttpMock, field: str
):
    answers(http, "1", [{**estimate("1"), field: None}])

    with pytest.raises(IncompleteResponseError) as raised:
        keyed(client).get_crypto_api_estimated_price("BTC-USD", "1", "ask")

    assert (raised.value.field, raised.value.subject) == (field, "BTC-USD")


@pytest.mark.parametrize("answer", [{}, {"results": {}}, ["synthetic"]])
def test_an_answer_without_a_results_list_raises_unexpected_response(
    client: Client, http: HttpMock, answer: object
):
    http.get(ESTIMATE, json=answer)

    with pytest.raises(UnexpectedResponseError) as raised:
        keyed(client).get_crypto_api_estimated_price("BTC-USD", "1", "ask")

    assert str(raised.value).endswith(f": the answer has no results list; {ANSWER_CLAUSE}")
    assert (raised.value.status, raised.value.body) == (None, answer)


# A JSON-number quantity matches at the float's precision


def raw_answer(http: HttpMock, quantity_text: str) -> None:
    body = json.dumps({"results": [estimate("QUANTITY")]}).replace('"QUANTITY"', quantity_text)
    http.get(ESTIMATE, body=body, headers={"Content-Type": "application/json"})


def test_a_longer_quantity_answered_as_a_json_number_matches_its_own_entry(
    client: Client, http: HttpMock
):
    raw_answer(http, "0.12345678901234567891")

    result = keyed(client).get_crypto_api_estimated_price(
        "BTC-USD", Decimal("0.12345678901234567891"), "ask"
    )

    assert isinstance(result.raw["quantity"], float)
    assert result.quantity == Decimal("0.12345678901234567891")
    (call,) = http.calls
    assert call.request.url.params["quantity"] == "0.12345678901234567891"


def test_a_quantity_that_differs_within_float_precision_doesnt_match(
    client: Client, http: HttpMock
):
    raw_answer(http, "0.123456789013")

    with pytest.raises(UnexpectedResponseError):
        keyed(client).get_crypto_api_estimated_price("BTC-USD", Decimal("0.123456789012"), "ask")


# Robinhood answers 500 for a symbol it doesn't list or won't quote, as it does live


@pytest.mark.parametrize("symbol", ["ZZZQ-USD", "DAI-USD"])
def test_a_symbol_robinhood_doesnt_list_or_quote_raises_its_500(
    client: Client, http: HttpMock, symbol: str
):
    body = {"type": "server_error", "errors": [{"attr": None, "detail": "synthetic"}]}
    http.get(ESTIMATE, status=500, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        keyed(client).get_crypto_api_estimated_price(symbol, "1", "ask")

    assert type(raised.value) is RequestRefusedError
    assert (raised.value.status, raised.value.body) == (500, body)
    assert len(http.calls) == 1
