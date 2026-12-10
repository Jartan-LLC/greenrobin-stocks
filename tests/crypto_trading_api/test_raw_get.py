"""The raw GET on both clients, and the path rules every raw method shares.

Each case runs on ``Client`` and ``AsyncClient`` through the harness, on its ``FakeClock``,
and checks each send's headers with the support module's ``assert_signed``.
"""

from collections.abc import Callable

import pytest

from greenrobin_stocks import (
    Client,
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
    RequestRefusedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._request import install_session_hook
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_VERIFY_KEY,
    PLANTED_NUMBER,
    REFUSED_PATHS,
    assert_signed,
    keyed,
)
from tests.harness import HarnessRun
from tests.request.support import RecordingHook

pytestmark = pytest.mark.unit

BID_ASK_PATH = "/api/v2/crypto/marketdata/best_bid_ask/?symbol=BTC-USD"
BID_ASK = OFFICIAL_HOST + "/api/v2/crypto/marketdata/best_bid_ask/"
DATA = {"results": [{"symbol": "BTC-USD", "bid_inclusive_of_sell_spread": "1"}]}
REFUSED_TEXT = "An API credential matching the passed in api key was not found."


def check_exact_headers(client: Client, run: HarnessRun, http: HttpMock) -> None:
    http.get(BID_ASK, query={"symbol": "BTC-USD"}, json=DATA)

    assert keyed(client).get_crypto_api_raw(BID_ASK_PATH) == DATA

    (call,) = http.calls
    assert str(call.request.url) == OFFICIAL_HOST + BID_ASK_PATH
    assert call.request.content == b""
    assert call.request.headers["x-timestamp"] == "1700000000"
    assert_signed(
        call.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=run.clock.now()
    )


def test_a_raw_get_goes_to_the_official_host_with_exact_headers(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    check_exact_headers(client, harness_run, http)


def test_a_raw_get_on_a_client_never_logged_in_goes_out_signed(
    logged_out_client: Client, harness_run: HarnessRun, http: HttpMock
):
    check_exact_headers(logged_out_client, harness_run, http)


def test_a_raw_get_sends_its_query_as_httpx2_encodes_it_and_signs_what_it_sends(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.get(BID_ASK, json=DATA)

    keyed(client).get_crypto_api_raw("/api/v2/crypto/marketdata/best_bid_ask/?a=b%20c&t=1:2")

    (call,) = http.calls
    assert call.request.url.raw_path == b"/api/v2/crypto/marketdata/best_bid_ask/?a=b+c&t=1%3A2"
    assert_signed(
        call.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=harness_run.clock.now()
    )


@pytest.mark.parametrize(
    "answer",
    [{"a": [1, "x"]}, [1, {"b": None}], "text", 1, 1.5, True],
    ids=["dict", "list", "str", "int", "float", "bool"],
)
def test_a_raw_get_returns_the_decoded_json(client: Client, http: HttpMock, answer: object):
    http.get(BID_ASK, json=answer)

    value = keyed(client).get_crypto_api_raw(BID_ASK_PATH)

    assert value == answer
    assert type(value) is type(answer)


@pytest.mark.parametrize("body", ["", "not json"], ids=["empty", "text"])
def test_an_empty_or_non_json_2xx_answer_raises_unexpected(
    client: Client, http: HttpMock, body: str
):
    http.get(BID_ASK, body=body)

    with pytest.raises(UnexpectedResponseError):
        keyed(client).get_crypto_api_raw(BID_ASK_PATH)

    assert len(http.calls) == 1


@pytest.mark.parametrize("status", [429, 503])
def test_a_raw_get_answered_429_or_503_is_retried_each_send_signed_again(
    client: Client, harness_run: HarnessRun, http: HttpMock, status: int
):
    http.get(BID_ASK, status=status, headers={"Retry-After": "2"})
    http.get(BID_ASK, json=DATA)
    start = harness_run.clock.now()

    assert keyed(client).get_crypto_api_raw(BID_ASK_PATH) == DATA

    first, second = http.calls
    assert_signed(first.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=start)
    assert_signed(second.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=start + 2)


def test_a_raw_get_answered_401_raises_keys_refused_sent_once(client: Client, http: HttpMock):
    http.get(BID_ASK, status=401, body=REFUSED_TEXT)

    with pytest.raises(CryptoApiKeysRefusedError) as raised:
        keyed(client).get_crypto_api_raw(BID_ASK_PATH)

    assert (raised.value.status, raised.value.body) == (401, REFUSED_TEXT)
    assert len(http.calls) == 1


@pytest.mark.parametrize(
    "reply",
    [
        {"status": 403, "json": {"errors": []}},
        {"status": 302, "headers": {"Location": "https://elsewhere.example.com/api/"}},
    ],
    ids=["403", "redirect"],
)
def test_a_raw_get_answered_403_or_a_redirect_is_refused_and_the_target_gets_nothing(
    client: Client, http: HttpMock, reply: dict[str, object]
):
    http.get(BID_ASK, **reply)  # pyright: ignore[reportArgumentType]
    http.get("https://elsewhere.example.com/api/", json=DATA)

    with pytest.raises(RequestRefusedError) as raised:
        keyed(client).get_crypto_api_raw(BID_ASK_PATH)

    assert type(raised.value) is RequestRefusedError
    assert raised.value.status == reply["status"]
    assert [str(c.request.url) for c in http.calls] == [OFFICIAL_HOST + BID_ASK_PATH]


@pytest.mark.parametrize("status", [200, 401])
def test_a_raw_get_carries_no_authorization_or_cookie_and_calls_no_hook(
    client: Client, harness_run: HarnessRun, http: HttpMock, status: int
):
    http.get(BID_ASK, status=status, json=DATA)
    hook = RecordingHook(http)
    install_session_hook(harness_run.client._state, hook)

    if status == 401:
        with pytest.raises(CryptoApiKeysRefusedError):
            keyed(client).get_crypto_api_raw(BID_ASK_PATH)
    else:
        keyed(client).get_crypto_api_raw(BID_ASK_PATH)

    (call,) = http.calls
    assert "Authorization" not in call.request.headers
    assert "Cookie" not in call.request.headers
    assert hook.records == []


def test_a_raw_get_without_keys_sends_nothing(client: Client, http: HttpMock):
    with pytest.raises(CryptoApiKeysMissingError):
        client.get_crypto_api_raw(BID_ASK_PATH)

    assert http.calls == []


# The path rules, the same for each raw method

RAW_CALLS: dict[str, Callable[[Client, object], object]] = {
    "get": lambda client, path: client.get_crypto_api_raw(path),  # pyright: ignore[reportArgumentType]
    "post": lambda client, path: client.post_crypto_api_raw(path),  # pyright: ignore[reportArgumentType]
    "sign": lambda client, path: client.sign_crypto_api_request("GET", path),  # pyright: ignore[reportArgumentType]
}


@pytest.mark.parametrize(("path", "kind"), REFUSED_PATHS)
@pytest.mark.parametrize("method", RAW_CALLS)
def test_each_method_refuses_a_path_breaking_a_rule_before_anything_is_sent(
    client: Client, http: HttpMock, path: object, kind: type[Exception], method: str
):
    with pytest.raises(kind) as raised:
        RAW_CALLS[method](keyed(client), path)

    assert type(raised.value) is kind
    assert PLANTED_NUMBER not in str(raised.value)
    assert PLANTED_NUMBER not in repr(raised.value)
    assert http.calls == []


@pytest.mark.parametrize(
    ("method", "path", "message"),
    [
        pytest.param(
            f"/api/v2/crypto/trading/orders/?account_number={PLANTED_NUMBER}",
            "POST",
            "path must be the official API's path, starting /api/",
            id="swapped",
        ),
        pytest.param(
            "PATCH",
            f"/api/v2/crypto/trading/orders/?account_number={PLANTED_NUMBER}",
            "method must be 'GET' or 'POST', in capitals",
            id="patch",
        ),
    ],
)
def test_a_refused_sign_call_never_echoes_its_arguments(
    client: Client, http: HttpMock, method: str, path: str, message: str
):
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        keyed(client).sign_crypto_api_request(method, path)

    assert str(raised.value) == message
    assert PLANTED_NUMBER not in repr(raised.value)
    assert http.calls == []


def test_the_path_is_checked_before_the_keys(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^path must have no '\.' or '\.\.' segment"):
        client.get_crypto_api_raw("/api/../x/")

    assert http.calls == []
