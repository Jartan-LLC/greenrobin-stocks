"""Signed requests to the official API on both clients.

Each case runs on ``Client`` and ``AsyncClient`` through the harness, on its ``FakeClock``,
and checks each send's headers with the support module's ``assert_signed``, which verifies
the signature with the fake key's verify key over what the mock received.
"""

import base64
import json

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
    GreenrobinStocksError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
)
from greenrobin_stocks._crypto_trading_api.signed import (
    OFFICIAL_HOST,
    signed_exchange,
    signed_pages,
)
from greenrobin_stocks._request import JSONValue, install_session_hook
from greenrobin_stocks._request.redaction import redacted_url
from greenrobin_stocks._request.values import Method
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    FAKE_VERIFY_KEY,
    assert_signed,
)
from tests.harness import HarnessRun
from tests.request.support import RecordingHook

pytestmark = pytest.mark.unit

ACCOUNTS_PATH = "/api/v1/crypto/trading/accounts/"
HOLDINGS_PATH = "/api/v1/crypto/trading/holdings/"
ORDERS_PATH = "/api/v1/crypto/trading/orders/"
ACCOUNTS = OFFICIAL_HOST + ACCOUNTS_PATH
HOLDINGS = OFFICIAL_HOST + HOLDINGS_PATH
ORDERS = OFFICIAL_HOST + ORDERS_PATH
ORDER: dict[str, JSONValue] = {"symbol": "BTC-USD", "side": "buy", "quantity": "0.0001"}
DATA: dict[str, JSONValue] = {"account_number": "synthetic-1", "status": "active"}
# A synthetic text/plain body for a refused key's 401; no live answer confirms its form.
REFUSED_TEXT = "An API credential matching the passed in api key was not found."
REFUSED_JSON: dict[str, JSONValue] = {"type": "client_error", "errors": [{"detail": "refused"}]}
PHRASE = "Robinhood refused the API key or the signature"
DETAIL = "check the keys and the machine's clock: the signature carries a timestamp"


def keyed(client: Client) -> Client:
    client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
    return client


def send(client: Client, method: Method, path: str, **parts: object) -> JSONValue | None:
    return client._run(signed_exchange(client._state, method, path, **parts)).value  # pyright: ignore[reportArgumentType]


def pages(client: Client, path: str, **parts: object) -> list[JSONValue]:
    return client._run(signed_pages(client._state, path, **parts))  # pyright: ignore[reportArgumentType]


# The host and the exact signed headers


def check_exact_headers(client: Client, run: HarnessRun, http: HttpMock) -> None:
    http.get(ACCOUNTS, query={"limit": "2"}, json=DATA)

    assert send(client, "GET", ACCOUNTS_PATH, params={"limit": "2"}) == DATA

    (call,) = http.calls
    assert str(call.request.url) == f"{ACCOUNTS}?limit=2"
    assert call.request.content == b""
    assert_signed(
        call.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=run.clock.now()
    )
    assert call.request.headers["x-timestamp"] == "1700000000"


def test_a_signed_request_goes_to_the_official_host_with_exact_headers(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    check_exact_headers(keyed(client), harness_run, http)


def test_a_client_never_logged_in_sends_a_signed_request(
    logged_out_client: Client, harness_run: HarnessRun, http: HttpMock
):
    check_exact_headers(keyed(logged_out_client), harness_run, http)


@pytest.mark.parametrize("method", ["POST", "PATCH"])
def test_a_json_body_is_signed_as_the_bytes_sent(
    client: Client, harness_run: HarnessRun, http: HttpMock, method: Method
):
    http.add(method, ORDERS, status=201, json=DATA)

    assert send(keyed(client), method, ORDERS_PATH, json=ORDER) == DATA

    (call,) = http.calls
    assert json.loads(call.request.content) == ORDER
    assert_signed(
        call.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=harness_run.clock.now()
    )


# One signature against a recorded answer, so a formula changed in the signer and in
# ``assert_signed`` alike still fails

# The message as the official API's docs define it: the API key, the timestamp, the path with
# its query, the method and the body, joined with no separator.
KNOWN_BODY = b'{"symbol":"BTC-USD","side":"buy","quantity":"0.0001"}'
KNOWN_MESSAGE = (
    b"rh-api-00000000-0000-0000-0000-000000000000"
    b"1700000000"
    b"/api/v1/crypto/trading/orders/?limit=2"
    b"POST" + KNOWN_BODY
)
# Signed once over KNOWN_MESSAGE with the fake seed, apart from the library; Ed25519 signing
# is deterministic, so the same key and message always give this signature.
KNOWN_SIGNATURE = (
    "/skayIK6JT0bLnTdwc/mhPYNxr+qgqbbGCs+NElBBSAf64XPxHvHtKQfYwAXeZ9WuKVK3dvKx+78W22KL7pSBA=="
)


def test_a_signature_matches_the_one_recorded_for_a_fixed_request(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.post(ORDERS, query={"limit": "2"}, status=201, json=DATA)

    send(keyed(client), "POST", ORDERS_PATH, params={"limit": "2"}, json=ORDER)

    (call,) = http.calls
    assert harness_run.clock.now() == 1_700_000_000
    assert call.request.content == KNOWN_BODY
    FAKE_VERIFY_KEY.verify(KNOWN_MESSAGE, base64.b64decode(KNOWN_SIGNATURE))
    assert call.request.headers["x-signature"] == KNOWN_SIGNATURE


# Each retry signed with its own timestamp


@pytest.mark.parametrize("status", [429, 503])
def test_each_retry_is_signed_with_its_own_timestamp(
    client: Client, harness_run: HarnessRun, http: HttpMock, status: int
):
    http.get(ACCOUNTS, status=status, headers={"Retry-After": "2"})
    http.get(ACCOUNTS, json=DATA)
    start = harness_run.clock.now()

    assert send(keyed(client), "GET", ACCOUNTS_PATH) == DATA

    first, second = http.calls
    assert_signed(first.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=start)
    assert_signed(second.request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=start + 2)
    assert first.request.headers["x-signature"] != second.request.headers["x-signature"]


# Each page signed over its own path and query; off-host links refused


def test_each_page_is_signed_over_its_own_path_and_query(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    later = f"{HOLDINGS}?cursor=c2&limit=1"
    http.get(HOLDINGS, query={"limit": "1"}, json={"results": [1], "next": later})
    http.get(later, json={"results": [2], "next": None})

    assert pages(keyed(client), HOLDINGS_PATH, params={"limit": "1"}) == [1, 2]

    assert [c.request.url.raw_path for c in http.calls] == [
        b"/api/v1/crypto/trading/holdings/?limit=1",
        b"/api/v1/crypto/trading/holdings/?cursor=c2&limit=1",
    ]
    for call in http.calls:
        assert_signed(
            call.request,
            api_key=FAKE_API_KEY,
            verify_key=FAKE_VERIFY_KEY,
            now=harness_run.clock.now(),
        )


@pytest.mark.parametrize(
    "link",
    [
        "https://api.robinhood.com/api/v1/crypto/trading/holdings/?cursor=c2",
        "https://trading.robinhood.com.example.com/api/v1/crypto/trading/holdings/?cursor=c2",
    ],
)
def test_a_next_link_off_the_official_host_raises_before_it_is_sent(
    client: Client, http: HttpMock, link: str
):
    http.get(HOLDINGS, json={"results": [1], "next": link})

    with pytest.raises(UnexpectedResponseError, match="next link"):
        pages(keyed(client), HOLDINGS_PATH)

    assert len(http.calls) == 1


def test_a_next_link_back_to_a_page_already_read_raises_before_it_is_sent(
    client: Client, http: HttpMock
):
    later = f"{HOLDINGS}?cursor=c2&limit=1"
    back = {"results": [2], "next": f"{HOLDINGS}?limit=1"}
    http.get(HOLDINGS, query={"limit": "1"}, json={"results": [1], "next": later})
    # A read that follows the link back gets a 404 there instead of looping forever.
    http.get(HOLDINGS, query={"limit": "1"}, status=404, json={})
    http.get(later, json=back)

    with pytest.raises(UnexpectedResponseError) as raised:
        pages(keyed(client), HOLDINGS_PATH, params={"limit": "1"})

    assert str(raised.value).endswith(", status 200: next link repeats a page")
    assert raised.value.body == back
    assert len(http.calls) == 2


# No session Authorization, no hook call, no refresh or login request


@pytest.mark.parametrize("status", [200, 401])
def test_a_signed_request_carries_no_authorization_and_calls_no_hook(
    client: Client, harness_run: HarnessRun, http: HttpMock, status: int
):
    http.get(ACCOUNTS, status=status, json=DATA)
    hook = RecordingHook(http)
    install_session_hook(harness_run.client._state, hook)

    if status == 401:
        with pytest.raises(CryptoApiKeysRefusedError):
            send(keyed(client), "GET", ACCOUNTS_PATH)
    else:
        assert send(keyed(client), "GET", ACCOUNTS_PATH) == DATA

    (call,) = http.calls
    assert "Authorization" not in call.request.headers
    assert hook.records == []
    assert harness_run.client._state.logged_in


# A 401 raises the keys-refused error with status and body, sent once


@pytest.mark.parametrize(
    ("reply", "body"),
    [({"body": REFUSED_TEXT}, REFUSED_TEXT), ({"json": REFUSED_JSON}, REFUSED_JSON)],
    ids=["text", "json"],
)
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_401_raises_the_keys_refused_error_with_status_and_body(
    client: Client, http: HttpMock, method: Method, reply: dict[str, object], body: object
):
    http.add(method, ORDERS, status=401, **reply)  # pyright: ignore[reportArgumentType]

    with pytest.raises(CryptoApiKeysRefusedError) as excinfo:
        send(keyed(client), method, ORDERS_PATH, json=ORDER if method == "POST" else None)

    error = excinfo.value
    assert isinstance(error, RequestRefusedError)
    assert isinstance(error, GreenrobinStocksError)
    assert (error.method, error.url, error.status, error.body) == (
        method,
        redacted_url(ORDERS),
        401,
        body,
    )
    assert str(error) == f"{PHRASE}: {method} {error.url}, status 401: {DETAIL}"
    assert error.__cause__ is None
    assert error.__context__ is None
    assert len(http.calls) == 1


def test_a_401_on_a_page_raises_the_keys_refused_error(client: Client, http: HttpMock):
    http.get(HOLDINGS, status=401, body=REFUSED_TEXT)

    with pytest.raises(CryptoApiKeysRefusedError) as excinfo:
        pages(keyed(client), HOLDINGS_PATH)

    assert (excinfo.value.status, excinfo.value.body) == (401, REFUSED_TEXT)
    assert excinfo.value.__context__ is None
    assert len(http.calls) == 1


# No keys, nothing sent


def test_without_keys_the_missing_error_is_raised_and_nothing_is_sent(
    client: Client, http: HttpMock
):
    with pytest.raises(CryptoApiKeysMissingError):
        send(client, "GET", ACCOUNTS_PATH)
    with pytest.raises(CryptoApiKeysMissingError):
        pages(client, HOLDINGS_PATH)

    assert http.calls == []


# A redirect raises and its target receives nothing; a 403 stays the general error


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_a_redirect_raises_and_its_target_receives_nothing(
    client: Client, http: HttpMock, method: Method
):
    target = "https://elsewhere.example.com/api/v1/crypto/trading/accounts/"
    http.add(method, ACCOUNTS, status=302, headers={"Location": target})
    http.add(method, target, json=DATA)

    with pytest.raises(RequestRefusedError) as excinfo:
        send(keyed(client), method, ACCOUNTS_PATH)

    assert type(excinfo.value) is RequestRefusedError
    assert excinfo.value.status == 302
    assert [str(c.request.url) for c in http.calls] == [ACCOUNTS]


def test_a_403_raises_the_general_refused_error(client: Client, http: HttpMock):
    http.get(ACCOUNTS, status=403, json=REFUSED_JSON)

    with pytest.raises(RequestRefusedError) as excinfo:
        send(keyed(client), "GET", ACCOUNTS_PATH)

    assert type(excinfo.value) is RequestRefusedError
    assert (excinfo.value.status, excinfo.value.body) == (403, REFUSED_JSON)
    assert len(http.calls) == 1


# Every other failure as the request path raises it


@pytest.mark.parametrize(
    ("reply", "raised"),
    [
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
        ({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError),
        ({"status": 500, "json": REFUSED_JSON}, RequestRefusedError),
        ({"body": "not json"}, UnexpectedResponseError),
    ],
    ids=["timeout", "transport", "500", "not-json"],
)
def test_other_failures_raise_as_the_request_path_raises_them(
    client: Client, http: HttpMock, reply: dict[str, object], raised: type[Exception]
):
    http.get(ACCOUNTS, **reply)  # pyright: ignore[reportArgumentType]

    with pytest.raises(raised) as excinfo:
        send(keyed(client), "GET", ACCOUNTS_PATH)

    assert type(excinfo.value) is raised
    for call in http.calls:
        assert call.request.headers["User-Agent"].startswith("greenrobin-stocks/")


@pytest.mark.parametrize("status", [500, 503])
def test_a_post_answered_500_is_sent_once(client: Client, http: HttpMock, status: int):
    http.post(ORDERS, status=status, json=REFUSED_JSON)

    with pytest.raises(RequestRefusedError):
        send(keyed(client), "POST", ORDERS_PATH, json=ORDER)

    (call,) = http.calls
    assert call.request.headers["User-Agent"].startswith("greenrobin-stocks/")


# The plain_text_ok flag is forwarded to the request path

# A cancel path and a text/plain answer of the form v1 gives (``_send_cancel`` in ``order_calls.py``).
CANCEL_PATH = "/api/v1/crypto/trading/orders/synthetic-order-1/cancel/"
SUBMITTED = "Cancel request has been submitted for order synthetic-order-1"


def test_with_plain_text_ok_a_200_text_answer_returns_none(client: Client, http: HttpMock):
    http.post(OFFICIAL_HOST + CANCEL_PATH, body=SUBMITTED)

    assert send(keyed(client), "POST", CANCEL_PATH, plain_text_ok=True) is None

    assert len(http.calls) == 1


def test_without_plain_text_ok_a_200_text_answer_still_raises_unexpected(
    client: Client, http: HttpMock
):
    http.post(OFFICIAL_HOST + CANCEL_PATH, body=SUBMITTED)

    with pytest.raises(UnexpectedResponseError, match="body is not JSON"):
        send(keyed(client), "POST", CANCEL_PATH)


# The path guard, before the keys are read


@pytest.mark.parametrize(
    "path", ["api/v1/crypto/trading/accounts/", "/v1/crypto/", ".evil.example.com/api/", ""]
)
@pytest.mark.parametrize("routine", ["request", "pages"])
def test_a_path_not_under_api_is_refused_before_anything_is_sent(
    client: Client, http: HttpMock, path: str, routine: str
):
    def call() -> object:
        return send(client, "GET", path) if routine == "request" else pages(client, path)

    with pytest.raises(ValueError, match=r"^path must be the official API's path, starting /api/"):
        call()

    assert http.calls == []
