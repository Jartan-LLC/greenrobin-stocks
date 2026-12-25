"""Placement checks before the POST on both clients.

Stage 1 refuses input that needs no data before any request; stage 2 refuses a value off
the pair's increment, an unknown pair and an unusable increment after the pair read and
before any POST, so the mock receives nothing or only the pair read.
"""

import json
import re
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    CryptoApiKeysMissingError,
    CryptoApiOrder,
    RequestRefusedError,
    UnknownCryptoPairError,
    UnusableCryptoDataError,
)
from tests.client.exceptions_support import pickled
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    PAIR_READ_PATH,
    PAIRS_URL,
    PLACEMENT_URL,
    SYMBOL,
    doge_pair,
    keyed,
    methods_sent,
    order,
    page,
    serve_pair,
)
from tests.crypto_trading_api.support import build_keyed_client, finish
from tests.harness import FakeClock

pytestmark = pytest.mark.unit

# Each placement with valid arguments, which a case overrides one at a time.
DEFAULTS: dict[str, dict[str, Any]] = {
    "order_crypto_api_market": {"symbol": SYMBOL, "quantity": "100", "side": "buy"},
    "order_crypto_api_limit": {
        "symbol": SYMBOL,
        "quantity_or_price": "100",
        "side": "buy",
        "limit_price": "0.123400",
        "amount_in": "quantity",
    },
    "order_crypto_api_stop_loss": {
        "symbol": SYMBOL,
        "quantity_or_price": "100",
        "side": "buy",
        "stop_price": "0.120000",
        "amount_in": "quantity",
        "time_in_force": "gtc",
    },
    "order_crypto_api_stop_limit": {
        "symbol": SYMBOL,
        "quantity_or_price": "100",
        "side": "buy",
        "limit_price": "0.123400",
        "stop_price": "0.120000",
        "amount_in": "quantity",
        "time_in_force": "gtc",
    },
}
NUMERIC = ("quantity", "quantity_or_price", "limit_price", "stop_price")
KEYWORD_ONLY = ("amount_in", "time_in_force", "client_order_id")


def placer(method: str, **overrides: Any) -> Callable[[Client | AsyncClient], Any]:
    arguments = {**DEFAULTS[method], **overrides}
    positional = [value for name, value in arguments.items() if name not in KEYWORD_ONLY]
    keywords = {name: value for name, value in arguments.items() if name in KEYWORD_ONLY}
    return lambda client: getattr(client, method)(*positional, **keywords)


def cases(names: tuple[str, ...]) -> list[Any]:
    return [
        pytest.param(method, name, id=f"{method.removeprefix('order_crypto_api_')}-{name}")
        for method, defaults in DEFAULTS.items()
        for name in names
        if name in defaults
    ]


# The numeric rule, before anything is sent


@pytest.mark.parametrize(
    "refusal",
    [
        pytest.param(
            (0.5, TypeError, r"must be a Decimal, a str or an int, not float"), id="float"
        ),
        pytest.param((True, TypeError, r"must be a Decimal, a str or an int, not bool"), id="bool"),
        pytest.param(([1], TypeError, r"must be a Decimal, a str or an int, not list"), id="list"),
        pytest.param(
            (None, TypeError, r"must be a Decimal, a str or an int, not NoneType"), id="none"
        ),
        pytest.param(("1,5", ValueError, r"must be a finite decimal number"), id="malformed"),
        pytest.param(("NaN", ValueError, r"must be a finite decimal number"), id="nan"),
        pytest.param(
            (Decimal("Infinity"), ValueError, r"must be a finite decimal number"), id="inf"
        ),
    ],
)
@pytest.mark.parametrize(("method", "name"), cases(NUMERIC))
def test_a_number_the_numeric_rule_refuses_raises_naming_it_and_sends_nothing(
    client: Client,
    http: HttpMock,
    method: str,
    name: str,
    refusal: tuple[object, type[Exception], str],
):
    value, error, match = refusal

    with pytest.raises(error, match=rf"^{name} {match}"):
        placer(method, **{name: value})(keyed(client))

    assert http.calls == []


# Zero or below, the choices and the symbol, before anything is sent


@pytest.mark.parametrize("value", ["0", 0, "-0.000001"])
@pytest.mark.parametrize(("method", "name"), cases(NUMERIC))
def test_a_number_zero_or_below_raises_naming_it_and_sends_nothing(
    client: Client, http: HttpMock, method: str, name: str, value: object
):
    shown = str(value)

    with pytest.raises(ValueError, match=rf"^{name} must be greater than zero, not {shown}$"):
        placer(method, **{name: value})(keyed(client))

    assert http.calls == []


CHOICES = {
    "side": (
        "side must be a str, not int",
        "side must be one of 'buy', 'sell', not 'BUY'",
        "BUY",
    ),
    "amount_in": (
        "amount_in must be a str, not int",
        "amount_in must be one of 'quantity', 'price', not 'dollars'",
        "dollars",
    ),
    "time_in_force": (
        "time_in_force must be a str, one of 'gtc', 'gfd', 'gfw' or 'gfm', not int",
        "time_in_force must be one of 'gtc', 'gfd', 'gfw' or 'gfm', not 'ioc'",
        "ioc",
    ),
}


@pytest.mark.parametrize(("method", "name"), cases(tuple(CHOICES)))
def test_a_choice_of_another_type_raises_type_error_naming_its_values(
    client: Client, http: HttpMock, method: str, name: str
):
    message, _, _ = CHOICES[name]

    with pytest.raises(TypeError) as raised:
        placer(method, **{name: 5})(keyed(client))

    assert str(raised.value) == message
    assert http.calls == []


@pytest.mark.parametrize(("method", "name"), cases(tuple(CHOICES)))
def test_a_choice_outside_its_values_raises_value_error_naming_them(
    client: Client, http: HttpMock, method: str, name: str
):
    _, message, value = CHOICES[name]

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        placer(method, **{name: value})(keyed(client))

    assert http.calls == []


@pytest.mark.parametrize(("method", "name"), cases(tuple(CHOICES)))
def test_a_str_subclass_cant_pass_a_choice_by_its_own_equality(
    client: Client, http: HttpMock, method: str, name: str
):
    class Equal(str):
        __slots__ = ()

        def __eq__(self, other: object) -> bool:
            return True

        __hash__ = str.__hash__

    _, message, value = CHOICES[name]

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        placer(method, **{name: Equal(value)})(keyed(client))

    assert http.calls == []


@pytest.mark.parametrize(("method", "name"), cases(("amount_in", "time_in_force")))
def test_none_for_an_option_is_refused_not_taken_as_its_default(
    client: Client, http: HttpMock, method: str, name: str
):
    type_message, _, _ = CHOICES[name]
    message = type_message.removesuffix("int") + "NoneType"

    with pytest.raises(TypeError, match=f"^{re.escape(message)}$"):
        placer(method, **{name: None})(keyed(client))

    assert http.calls == []


@pytest.mark.parametrize("value", ["ioc", "day", "", " "])
@pytest.mark.parametrize(("method", "name"), cases(("time_in_force",)))
def test_a_time_in_force_outside_the_four_raises_and_sends_nothing(
    client: Client, http: HttpMock, method: str, name: str, value: str
):
    message = f"time_in_force must be one of 'gtc', 'gfd', 'gfw' or 'gfm', not {value!r}"

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        placer(method, **{name: value})(keyed(client))

    assert http.calls == []


@pytest.mark.parametrize(
    "refusal",
    [
        pytest.param((5, TypeError, "symbol must be a str, not int"), id="int"),
        pytest.param(("  ", ValueError, "symbol must not be empty or blank"), id="blank"),
    ],
)
@pytest.mark.parametrize("method", DEFAULTS)
def test_a_bad_symbol_raises_and_sends_nothing(
    client: Client, http: HttpMock, method: str, refusal: tuple[object, type[Exception], str]
):
    symbol, error, message = refusal

    with pytest.raises(error, match=f"^{re.escape(message)}$"):
        placer(method, symbol=symbol)(keyed(client))

    assert http.calls == []


@pytest.mark.parametrize(
    "refusal",
    [
        pytest.param((5, TypeError, "client_order_id must be a str or None, not int"), id="int"),
        pytest.param(
            (b"synthetic", TypeError, "client_order_id must be a str or None, not bytes"),
            id="bytes",
        ),
    ],
)
@pytest.mark.parametrize("method", DEFAULTS)
def test_a_bad_client_order_id_raises_and_sends_nothing(
    client: Client, http: HttpMock, method: str, refusal: tuple[object, type[Exception], str]
):
    value, error, message = refusal

    with pytest.raises(error, match=f"^{re.escape(message)}$"):
        placer(method, client_order_id=value)(keyed(client))

    assert http.calls == []


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("value", ["", "   ", "\t\n"], ids=["empty", "spaces", "tab-newline"])
@pytest.mark.parametrize("method", DEFAULTS)
def test_an_empty_or_blank_client_order_id_raises_and_sends_nothing(
    cls: type[Client] | type[AsyncClient], value: str, method: str
):
    sent: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(500)

    client = build_keyed_client(cls, handler=handler, clock=FakeClock())
    try:
        with pytest.raises(ValueError, match=r"^client_order_id is empty after trimming$"):
            finish(placer(method, client_order_id=value)(client))
    finally:
        finish(client.close())

    assert sent == []


# The client order id forms _checked_client_order_id refuses.
UUID_TEXT = "cccccccc-0000-4000-8000-000000000001"


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize(
    "value",
    [
        pytest.param("my-order-1", id="not-a-uuid"),
        pytest.param(UUID_TEXT[:-1], id="one-digit-short"),
        pytest.param(f"{{{UUID_TEXT}}}", id="braced"),
        pytest.param(f"urn:uuid:{UUID_TEXT}", id="urn"),
        pytest.param(UUID_TEXT.replace("-", ""), id="no-hyphens"),
        pytest.param("cccccccc0-000-4000-8000-000000000001", id="hyphen-moved"),
        pytest.param(UUID_TEXT.upper(), id="upper-case"),
        pytest.param(f" {UUID_TEXT} ", id="padded"),
    ],
)
@pytest.mark.parametrize("method", DEFAULTS)
def test_a_client_order_id_not_in_the_uuid_form_raises_and_sends_nothing(
    cls: type[Client] | type[AsyncClient], value: str, method: str
):
    sent: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(500)

    message = (
        "client_order_id must be a UUID in lower case with hyphens, as str(uuid.uuid4()) "
        f"writes it, not {value!r}"
    )

    client = build_keyed_client(cls, handler=handler, clock=FakeClock())
    try:
        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            finish(placer(method, client_order_id=value)(client))
    finally:
        finish(client.close())

    assert sent == []


@pytest.mark.parametrize("cls", [Client, AsyncClient], ids=["Client", "AsyncClient"])
@pytest.mark.parametrize("method", DEFAULTS)
def test_a_client_order_id_of_any_uuid_version_is_sent_as_given(
    cls: type[Client] | type[AsyncClient], method: str
):
    # A version 1 UUID: the schema asks for a UUID, not a UUID4.
    given = "6ba7b810-9dad-11d1-80b4-00c04fd430c8"
    posted: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET":
            return httpx2.Response(200, json=page([doge_pair()]))
        posted.append(json.loads(request.content)["client_order_id"])
        return httpx2.Response(201, json=order(client_order_id=given, type=None))

    client = build_keyed_client(cls, handler=handler, clock=FakeClock())
    try:
        placed = finish(placer(method, client_order_id=given)(client))
    finally:
        finish(client.close())

    assert posted == [given]
    assert placed.client_order_id == given


@pytest.mark.parametrize("method", DEFAULTS)
def test_the_checks_run_in_parameter_order(client: Client, http: HttpMock, method: str):
    amount = "quantity" if method == "order_crypto_api_market" else "quantity_or_price"

    with pytest.raises(TypeError, match=r"^symbol "):
        placer(method, symbol=5, side=5)(keyed(client))
    with pytest.raises(ValueError, match=rf"^{amount} "):
        placer(method, **{amount: "0"}, side=5)(keyed(client))
    with pytest.raises(TypeError, match=r"^side "):
        placer(
            method,
            side=5,
            **{n: "0" for n in ("limit_price", "stop_price") if n in DEFAULTS[method]},
        )(keyed(client))
    with pytest.raises(TypeError, match=r"^side "):
        placer(method, side=5, client_order_id="not-a-uuid")(keyed(client))

    assert http.calls == []


@pytest.mark.parametrize("method", DEFAULTS)
def test_a_keyless_client_refuses_bad_input_first_then_sends_nothing(
    client: Client, http: HttpMock, method: str
):
    with pytest.raises(ValueError, match=r"^side "):
        placer(method, side="hold")(client)
    with pytest.raises(ValueError, match=r"^client_order_id must be a UUID "):
        placer(method, client_order_id="not-a-uuid")(client)
    with pytest.raises(CryptoApiKeysMissingError):
        placer(method)(client)

    assert http.calls == []


# A value off the pair's increment, after the pair read and before any POST

OFF_INCREMENT = [
    pytest.param(
        "order_crypto_api_market",
        {"quantity": "100.5"},
        "quantity 100.5 is not a whole multiple of DOGE-USD's asset_increment 1",
        id="market-quantity",
    ),
    *[
        pytest.param(
            method,
            {"quantity_or_price": "100.5"},
            "quantity_or_price 100.5 is not a whole multiple of DOGE-USD's asset_increment 1",
            id=f"{method.removeprefix('order_crypto_api_')}-quantity",
        )
        for method in (
            "order_crypto_api_limit",
            "order_crypto_api_stop_loss",
            "order_crypto_api_stop_limit",
        )
    ],
    *[
        pytest.param(
            method,
            {name: "0.1234567"},
            f"{name} 0.1234567 is not a whole multiple of DOGE-USD's quote_increment 0.000001",
            id=f"{method.removeprefix('order_crypto_api_')}-{name}",
        )
        for method, name in (
            ("order_crypto_api_limit", "limit_price"),
            ("order_crypto_api_stop_loss", "stop_price"),
            ("order_crypto_api_stop_limit", "limit_price"),
            ("order_crypto_api_stop_limit", "stop_price"),
        )
    ],
]


@pytest.mark.parametrize(("method", "overrides", "message"), OFF_INCREMENT)
def test_a_value_off_the_increment_raises_after_the_pair_read_and_before_any_post(
    client: Client, http: HttpMock, method: str, overrides: dict[str, Any], message: str
):
    serve_pair(http)

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        placer(method, **overrides)(keyed(client))

    assert methods_sent(http) == [("GET", PAIR_READ_PATH)]


def test_a_value_is_never_rounded_onto_the_increment(client: Client, http: HttpMock):
    serve_pair(http, quote_increment="0.000001")

    with pytest.raises(ValueError, match=r"^limit_price 0\.1234560001 "):
        placer("order_crypto_api_limit", limit_price="0.1234560001")(keyed(client))

    assert methods_sent(http) == [("GET", PAIR_READ_PATH)]


# A dollar amount, which the pair gives no increment for, is sent as given


@pytest.mark.parametrize(
    "method",
    ["order_crypto_api_limit", "order_crypto_api_stop_loss", "order_crypto_api_stop_limit"],
)
def test_a_dollar_amount_off_the_quote_increment_is_sent_as_given(
    client: Client, http: HttpMock, method: str
):
    serve_pair(http, quote_increment="0.000001")
    http.post(PLACEMENT_URL, status=201, json=order(client_order_id=None, type=None))

    placer(method, quantity_or_price="12.3400001", amount_in="price")(keyed(client))

    assert [verb for verb, _ in methods_sent(http)] == ["GET", "POST"]
    body = json.loads(http.calls[-1].request.content)
    (config,) = [value for key, value in body.items() if key.endswith("_order_config")]
    assert config["quote_amount"] == "12.3400001"


# An unknown symbol, left out of the pair read's answer or refused by it, and an increment that
# can't be used


@pytest.mark.parametrize("method", DEFAULTS)
def test_an_unknown_pair_raises_naming_the_symbol_as_given_and_sends_no_post(
    client: Client, http: HttpMock, method: str
):
    http.get(PAIRS_URL, query={"symbol": SYMBOL}, json=page([]))

    with pytest.raises(UnknownCryptoPairError) as raised:
        placer(method, symbol=" doge-usd ")(keyed(client))

    assert (raised.value.symbol, raised.value.crypto_id) == (" doge-usd ", None)
    assert str(raised.value) == "no crypto pair has symbol ' doge-usd '"
    assert methods_sent(http) == [("GET", PAIR_READ_PATH)]


# The pair read's refusal of a symbol Robinhood doesn't list, shaped as it answers one: a 400
# validation error on ``symbol``, whose detail (synthetic here) doesn't name the symbol.
SYMBOL_REFUSED = {
    "type": "validation_error",
    "errors": [{"attr": "symbol", "detail": "synthetic detail"}],
}


@pytest.mark.parametrize("method", DEFAULTS)
def test_a_pair_read_refused_for_the_symbol_raises_unknown_pair_chained_and_sends_no_post(
    client: Client, http: HttpMock, method: str
):
    http.get(PAIRS_URL, query={"symbol": SYMBOL}, status=400, json=SYMBOL_REFUSED)

    with pytest.raises(UnknownCryptoPairError) as raised:
        placer(method, symbol=" doge-usd ")(keyed(client))

    assert (raised.value.symbol, raised.value.crypto_id) == (" doge-usd ", None)
    assert str(raised.value) == "no crypto pair has symbol ' doge-usd '"
    cause = raised.value.__cause__
    assert isinstance(cause, RequestRefusedError)
    assert (cause.status, cause.body) == (400, SYMBOL_REFUSED)
    assert methods_sent(http) == [("GET", PAIR_READ_PATH)]


def test_the_unknown_pair_error_an_order_raises_comes_back_whole_through_pickle(
    client: Client, http: HttpMock
):
    http.get(PAIRS_URL, query={"symbol": SYMBOL}, json=page([]))
    with pytest.raises(UnknownCryptoPairError) as raised:
        placer("order_crypto_api_market", symbol=" doge-usd ")(keyed(client))

    again = pickled(raised.value)

    assert type(again) is UnknownCryptoPairError
    assert again.args == ("no crypto pair has symbol ' doge-usd '",)
    assert (again.symbol, again.crypto_id) == (" doge-usd ", None)


def test_an_unknown_pair_error_for_an_id_comes_back_whole_through_pickle():
    error = UnknownCryptoPairError(crypto_id="synthetic-pair-id")

    again = pickled(error)

    assert type(again) is UnknownCryptoPairError
    assert again.args == ("no crypto pair has id 'synthetic-pair-id'",)
    assert (again.symbol, again.crypto_id) == (None, "synthetic-pair-id")


@pytest.mark.parametrize(
    ("status", "body"),
    [
        pytest.param(
            400,
            {"type": "validation_error", "errors": [{"attr": "side", "detail": "x"}]},
            id="another-attr",
        ),
        pytest.param(
            400,
            {"type": "client_error", "errors": [{"attr": "symbol", "detail": "x"}]},
            id="another-type",
        ),
        pytest.param(400, {"type": "validation_error", "errors": 5}, id="errors-not-a-list"),
        pytest.param(
            400, {"type": "validation_error", "errors": ["symbol"]}, id="error-not-an-object"
        ),
        pytest.param(400, ["symbol"], id="body-not-an-object"),
        pytest.param(404, SYMBOL_REFUSED, id="404"),
        pytest.param(500, SYMBOL_REFUSED, id="500"),
    ],
)
def test_any_other_refusal_of_the_pair_read_stays_refused_and_sends_no_post(
    client: Client, http: HttpMock, status: int, body: object
):
    http.get(PAIRS_URL, query={"symbol": SYMBOL}, status=status, json=body)

    with pytest.raises(RequestRefusedError) as raised:
        placer("order_crypto_api_limit")(keyed(client))

    assert type(raised.value) is RequestRefusedError
    assert (raised.value.status, raised.value.body) == (status, body)
    assert methods_sent(http) == [("GET", PAIR_READ_PATH)]


UNUSABLE_VALUES = (("null", None), ("empty", ""), ("zero", "0"), ("negative", "-0.000001"))
# A market order needs only the asset increment.
UNUSABLE = [
    pytest.param(
        method, field, value, id=f"{method.removeprefix('order_crypto_api_')}-{field}-{label}"
    )
    for method in DEFAULTS
    for field in ("asset_increment", "quote_increment")
    if field == "asset_increment" or method != "order_crypto_api_market"
    for label, value in UNUSABLE_VALUES
]


@pytest.mark.parametrize(("method", "field", "value"), UNUSABLE)
def test_an_unusable_increment_raises_naming_pair_and_field_and_sends_no_post(
    client: Client, http: HttpMock, method: str, field: str, value: object
):
    serve_pair(http, **{field: value})

    with pytest.raises(UnusableCryptoDataError) as raised:
        placer(method)(keyed(client))

    assert (raised.value.symbol, raised.value.crypto_id, raised.value.field) == (
        SYMBOL,
        None,
        f"CryptoApiTradingPair.{field}",
    )
    assert str(raised.value) == (
        f"cannot place a crypto order for 'DOGE-USD': CryptoApiTradingPair.{field} is absent, "
        "zero or negative"
    )
    assert methods_sent(http) == [("GET", PAIR_READ_PATH)]


def test_an_absent_increment_is_unusable(client: Client, http: HttpMock):
    pair = page([{"symbol": SYMBOL, "asset_increment": "1"}])
    http.get(PAIRS_URL, query={"symbol": SYMBOL}, json=pair)

    with pytest.raises(UnusableCryptoDataError) as raised:
        placer("order_crypto_api_limit")(keyed(client))

    assert raised.value.field == "CryptoApiTradingPair.quote_increment"


def test_a_dollar_amount_needs_the_quote_increment_not_the_asset_increment(
    client: Client, http: HttpMock
):
    serve_pair(http, asset_increment=None)
    http.post(PLACEMENT_URL, status=201, json=order(client_order_id=None, type=None))

    placer("order_crypto_api_limit", quantity_or_price="12.340000", amount_in="price")(
        keyed(client)
    )

    assert [method for method, _ in methods_sent(http)] == ["GET", "POST"]


def test_a_market_order_needs_only_the_asset_increment(client: Client, http: HttpMock):
    serve_pair(http, quote_increment=None)
    http.post(PLACEMENT_URL, status=201, json=order(client_order_id=None, type="market"))

    placed = placer("order_crypto_api_market")(keyed(client))

    assert isinstance(placed, CryptoApiOrder)
    assert [method for method, _ in methods_sent(http)] == ["GET", "POST"]
