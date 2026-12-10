"""The signing method on both clients: the headers the library's own send sets, sending nothing.

Each case uses one client on the harness's ``FakeClock``. Where it compares with the library's
send, the raw GET or POST runs through the mock at the same clock moment, so both sign at the
same time.
"""

import base64
import logging

import pytest

from greenrobin_stocks import Client, CryptoApiKeysMissingError
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_VERIFY_KEY,
    KNOWN_BODY,
    KNOWN_MESSAGE,
    KNOWN_PATH,
    KNOWN_SIGNATURE,
    keyed,
)
from tests.harness import HarnessRun

pytestmark = pytest.mark.unit

SIGNED = ("x-api-key", "x-timestamp", "x-signature")
ORDER_BODY = {"symbol": "BTC-USD", "side": "buy", "type": "market"}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/crypto/trading/accounts/"),
        ("GET", "/api/v1/crypto/trading/trading_pairs/?symbol=BTC-USD"),
        ("GET", "/api/v1/crypto/marketdata/best_bid_ask/?symbol=BTC-USD&symbol=ETH-USD"),
        ("GET", "/api/v2/crypto/trading/orders/?account_number=X1"),
        ("GET", "/api/v2/crypto/trading/orders/?cursor=abc"),
        ("POST", "/api/v2/crypto/trading/orders/c0ffee00-0000-4000-8000-000000000001/cancel/"),
        ("POST", "/api/v2/crypto/trading/orders/?account_number=X1"),
    ],
)
def test_signing_a_path_in_httpx2_form_gives_the_headers_the_librarys_send_sets(
    client: Client, http: HttpMock, method: Method, path: str
):
    http.add(method, OFFICIAL_HOST + path.partition("?")[0], json={})
    keyed(client)
    json_body = ORDER_BODY if path.endswith("account_number=X1") and method == "POST" else None

    if method == "GET":
        client.get_crypto_api_raw(path)
    else:
        client.post_crypto_api_raw(path, json=json_body)
    (call,) = http.calls
    sent = call.request

    signed = client.sign_crypto_api_request(method, path, body=sent.content)

    assert sent.url.raw_path.decode("ascii") == path
    assert (json_body is None) == (sent.content == b"")
    assert signed == {name: sent.headers[name] for name in SIGNED}


def test_signing_a_path_httpx2_re_encodes_signs_it_as_given(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    path = "/api/v2/crypto/marketdata/best_bid_ask/?a=b%20c"
    http.get(OFFICIAL_HOST + "/api/v2/crypto/marketdata/best_bid_ask/", json={})
    keyed(client).get_crypto_api_raw(path)
    (call,) = http.calls

    signed = client.sign_crypto_api_request("GET", path)

    assert signed["x-signature"] != call.request.headers["x-signature"]
    timestamp = str(int(harness_run.clock.now()))
    message = f"{FAKE_API_KEY}{timestamp}{path}GET".encode()
    FAKE_VERIFY_KEY.verify(message, base64.b64decode(signed["x-signature"]))


def test_signing_reproduces_the_recorded_signature(client: Client, harness_run: HarnessRun):
    signed = keyed(client).sign_crypto_api_request("POST", KNOWN_PATH, body=KNOWN_BODY)

    assert harness_run.clock.now() == 1_700_000_000
    FAKE_VERIFY_KEY.verify(KNOWN_MESSAGE, base64.b64decode(KNOWN_SIGNATURE))
    assert signed == {
        "x-api-key": FAKE_API_KEY,
        "x-timestamp": "1700000000",
        "x-signature": KNOWN_SIGNATURE,
    }


def test_a_str_body_signs_as_its_utf8_bytes(client: Client):
    keyed(client)

    as_str = client.sign_crypto_api_request("POST", KNOWN_PATH, body='{"a": "é"}')
    as_bytes = client.sign_crypto_api_request("POST", KNOWN_PATH, body='{"a": "é"}'.encode())

    assert as_str == as_bytes
    assert as_str != client.sign_crypto_api_request("POST", KNOWN_PATH)


@pytest.mark.parametrize(
    ("method", "kind", "message"),
    [
        ("get", ValueError, "method must be 'GET' or 'POST', in capitals"),
        ("PATCH", ValueError, "method must be 'GET' or 'POST', in capitals"),
        (None, TypeError, "method must be a str, not NoneType"),
    ],
)
def test_signing_refuses_a_method_other_than_get_or_post(
    client: Client, method: object, kind: type[Exception], message: str
):
    with pytest.raises(kind) as raised:
        keyed(client).sign_crypto_api_request(method, KNOWN_PATH)  # pyright: ignore[reportArgumentType]

    assert str(raised.value) == message


class _EqualToAll(str):
    """A ``str`` whose own equality says it equals anything."""

    __slots__ = ()

    def __eq__(self, other: object) -> bool:
        return True

    def __hash__(self) -> int:
        return hash("GET")


def test_signing_checks_a_str_subclass_method_on_its_text_not_its_own_equality(client: Client):
    with pytest.raises(ValueError, match=r"^method must be 'GET' or 'POST', in capitals$"):
        keyed(client).sign_crypto_api_request(_EqualToAll("PATCH"), KNOWN_PATH)


class _OtherBytes(str):
    """A ``str`` whose own ``encode`` gives other bytes than its text."""

    __slots__ = ()

    def encode(self, encoding: str = "utf-8", errors: str = "strict") -> bytes:
        return b"other"


def test_signing_encodes_a_str_subclass_body_from_its_text_not_its_own_encode(client: Client):
    keyed(client)

    signed = client.sign_crypto_api_request("POST", KNOWN_PATH, body=_OtherBytes('{"a": 1}'))

    assert signed == client.sign_crypto_api_request("POST", KNOWN_PATH, body=b'{"a": 1}')


@pytest.mark.parametrize(
    ("body", "name"),
    [(bytearray(b"x"), "bytearray"), ({"a": 1}, "dict")],
    ids=["bytearray", "dict"],
)
def test_signing_refuses_a_body_neither_bytes_nor_str(client: Client, body: object, name: str):
    with pytest.raises(TypeError) as raised:
        keyed(client).sign_crypto_api_request("POST", KNOWN_PATH, body=body)  # pyright: ignore[reportArgumentType]

    assert str(raised.value) == f"body must be bytes or str, not {name}"


def test_signing_without_keys_raises_missing(client: Client):
    with pytest.raises(CryptoApiKeysMissingError):
        client.sign_crypto_api_request("GET", KNOWN_PATH)


def test_signing_sends_nothing_and_logs_nothing(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    keyed(client)

    with caplog.at_level(logging.DEBUG):
        client.sign_crypto_api_request("GET", KNOWN_PATH)
        client.sign_crypto_api_request("POST", KNOWN_PATH, body=KNOWN_BODY)

    assert http.calls == []
    assert [r for r in caplog.records if r.name.startswith("greenrobin_stocks")] == []
