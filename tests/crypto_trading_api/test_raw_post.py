"""The raw POST on both clients: sent once, signed over its body, its failures noted.

Each case runs on ``Client`` and ``AsyncClient`` through the harness. A failure once the
POST may have reached Robinhood carries ``RAW_POST_NOTE``, a 408 or 409 answer included; any
other 4xx answer, a send that never connected and a call interrupted after sending carry none.
"""

import json
from collections import UserList, UserString, deque
from collections.abc import Callable, Iterator, Mapping
from decimal import Decimal
from types import MappingProxyType

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    ConnectionFailedError,
    CryptoApiKeysRefusedError,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._crypto_trading_api.routes import OFFICIAL_HOST
from greenrobin_stocks._request import install_session_hook
from tests.banking.transfers.support import cancel_once_sent
from tests.conftest import HttpMock
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_PRIVATE_KEY,
    FAKE_VERIFY_KEY,
    assert_signed,
    keyed,
)
from tests.harness import HarnessRun
from tests.request.support import RecordingHook

pytestmark = pytest.mark.unit

ORDERS_PATH = "/api/v2/crypto/trading/orders/?account_number=X1"
ORDERS = OFFICIAL_HOST + "/api/v2/crypto/trading/orders/"
CANCEL_PATH = "/api/v2/crypto/trading/orders/c0ffee00-0000-4000-8000-000000000001/cancel/"
CANCEL = OFFICIAL_HOST + CANCEL_PATH
BODY = {
    "symbol": "BTC-USD",
    "client_order_id": "c0ffee00-0000-4000-8000-000000000002",
    "side": "buy",
    "type": "limit",
    "limit_order_config": {"asset_quantity": "0.0001", "limit_price": "1.00"},
}
PLACED = {"id": "c0ffee00-0000-4000-8000-000000000001", "state": "open"}
RAW_POST_NOTE = (
    "Robinhood may have acted on this request: before sending it again, look for what it did, such "
    "as an order's client_order_id in get_all_crypto_api_orders(), or a cancelled order's state "
    "through get_crypto_api_order_info(); whether those reads see an order placed through v2 is "
    "unchecked live, as the Limitations page says, so look in the Robinhood app too."
)


class Pairs(Mapping[str, object]):
    """A read-only mapping that is neither a ``dict`` nor one of the standard library's kinds."""

    def __init__(self, items: dict[str, object]) -> None:
        self._items = items

    def __getitem__(self, key: str) -> object:
        return self._items[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


def assert_signed_now(request: httpx2.Request, harness_run: HarnessRun) -> None:
    """Check ``request`` carries the fake keys' signature at the harness clock's time."""
    assert_signed(
        request, api_key=FAKE_API_KEY, verify_key=FAKE_VERIFY_KEY, now=harness_run.clock.now()
    )


def test_a_raw_post_signs_its_json_body_as_the_bytes_sent(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.post(ORDERS, status=201, json=PLACED)

    assert keyed(client).post_crypto_api_raw(ORDERS_PATH, json=BODY) == PLACED

    (call,) = http.calls
    assert call.request.method == "POST"
    assert call.request.url.raw_path.decode("ascii") == ORDERS_PATH
    assert json.loads(call.request.content) == BODY
    assert_signed_now(call.request, harness_run)


@pytest.mark.parametrize(
    "value", [{}, [], 0, "", False], ids=["dict", "list", "zero", "str", "false"]
)
def test_a_falsy_json_body_is_sent_and_signed(
    client: Client, harness_run: HarnessRun, http: HttpMock, value: object
):
    http.post(ORDERS, status=201, json=PLACED)

    keyed(client).post_crypto_api_raw(ORDERS_PATH, json=value)  # pyright: ignore[reportArgumentType]

    (call,) = http.calls
    assert call.request.content != b""
    assert json.loads(call.request.content) == value
    assert type(json.loads(call.request.content)) is type(value)
    assert_signed_now(call.request, harness_run)


def test_a_raw_post_without_json_sends_no_body(
    client: Client, harness_run: HarnessRun, http: HttpMock
):
    http.post(CANCEL, json="ok")

    keyed(client).post_crypto_api_raw(CANCEL_PATH)

    (call,) = http.calls
    assert call.request.content == b""
    assert "Content-Type" not in call.request.headers
    assert_signed_now(call.request, harness_run)


@pytest.mark.parametrize(
    "reply",
    [{"body": ""}, {"body": "Cancel request has been submitted for order x"}],
    ids=["empty", "plain-text"],
)
def test_a_raw_post_returns_none_for_an_empty_or_a_plain_text_2xx_answer(
    client: Client, http: HttpMock, reply: dict[str, object]
):
    http.post(CANCEL, **reply)  # pyright: ignore[reportArgumentType]

    assert keyed(client).post_crypto_api_raw(CANCEL_PATH) is None


def test_a_raw_post_returns_a_json_string_answer_as_the_str(client: Client, http: HttpMock):
    http.post(CANCEL, json="ok")

    assert keyed(client).post_crypto_api_raw(CANCEL_PATH) == "ok"


@pytest.mark.parametrize(
    ("reply", "kind"),
    [
        ({"status": 408, "json": {"type": "client_error"}}, RequestRefusedError),
        ({"status": 409, "json": {"type": "client_error"}}, RequestRefusedError),
        ({"status": 302, "headers": {"Location": OFFICIAL_HOST + "/api/x/"}}, RequestRefusedError),
        ({"status": 500, "json": {"type": "server_error"}}, RequestRefusedError),
        ({"status": 503, "headers": {"Retry-After": "2"}}, RetryLaterError),
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
        ({"body": httpx2.RemoteProtocolError("synthetic")}, ConnectionFailedError),
        (
            {"status": 201, "body": "<html></html>", "headers": {"Content-Type": "text/html"}},
            UnexpectedResponseError,
        ),
    ],
    ids=["408", "409", "302", "500", "503", "timeout", "dropped", "html"],
)
def test_a_raw_post_failing_after_it_may_have_reached_robinhood_is_sent_once_with_the_note(
    client: Client,
    harness_run: HarnessRun,
    http: HttpMock,
    reply: dict[str, object],
    kind: type[RequestFailedError],
):
    http.post(ORDERS, **reply)  # pyright: ignore[reportArgumentType]
    http.post(ORDERS, status=201, json=PLACED)

    with pytest.raises(kind) as raised:
        keyed(client).post_crypto_api_raw(ORDERS_PATH, json=BODY)

    assert type(raised.value) is kind
    assert raised.value.__notes__ == [RAW_POST_NOTE]
    assert len(http.calls) == 1
    assert harness_run.clock.waits == []


@pytest.mark.parametrize(
    ("status", "kind"),
    [(400, RequestRefusedError), (401, CryptoApiKeysRefusedError), (429, RetryLaterError)],
)
def test_a_raw_post_refused_with_another_4xx_is_sent_once_without_the_note(
    client: Client,
    harness_run: HarnessRun,
    http: HttpMock,
    status: int,
    kind: type[RequestFailedError],
):
    http.post(ORDERS, status=status, json={"errors": []}, headers={"Retry-After": "2"})
    http.post(ORDERS, status=201, json=PLACED)

    with pytest.raises(kind) as raised:
        keyed(client).post_crypto_api_raw(ORDERS_PATH, json=BODY)

    assert type(raised.value) is kind
    assert not hasattr(raised.value, "__notes__")
    assert len(http.calls) == 1
    assert harness_run.clock.waits == []


def test_a_raw_post_that_never_connected_carries_no_note(client: Client, http: HttpMock):
    http.post(ORDERS, body=httpx2.ConnectError("synthetic"))

    with pytest.raises(ConnectionFailedError) as raised:
        keyed(client).post_crypto_api_raw(ORDERS_PATH, json=BODY)

    assert not hasattr(raised.value, "__notes__")
    assert len(http.calls) == 1


@pytest.mark.parametrize(
    ("value", "kind"),
    [(Decimal(1), TypeError), (float("nan"), ValueError), (float("inf"), ValueError)],
    ids=["Decimal", "nan", "inf"],
)
def test_a_json_body_json_cant_encode_raises_before_sending(
    client: Client, http: HttpMock, value: object, kind: type[Exception]
):
    with pytest.raises(kind):
        keyed(client).post_crypto_api_raw(ORDERS_PATH, json={"limit_price": value})

    assert http.calls == []


@pytest.mark.parametrize(
    ("value", "sent"),
    [((1, "a"), [1, "a"]), ({"legs": (1, "a")}, {"legs": [1, "a"]}), ([(1, "a")], [[1, "a"]])],
    ids=["tuple", "tuple-in-dict", "tuple-in-list"],
)
def test_a_tuple_in_a_json_body_is_sent_as_an_array(
    client: Client, http: HttpMock, value: object, sent: object
):
    http.post(ORDERS, status=201, json=PLACED)

    keyed(client).post_crypto_api_raw(ORDERS_PATH, json=value)  # pyright: ignore[reportArgumentType]

    (call,) = http.calls
    assert json.loads(call.request.content) == sent


@pytest.mark.parametrize(
    ("value", "sent"),
    [
        (deque([1, "a"]), [1, "a"]),
        (MappingProxyType({"a": 1}), {"a": 1}),
        (Pairs({"a": 1}), {"a": 1}),
        (UserList([1, "a"]), [1, "a"]),
        (range(3), [0, 1, 2]),
        ({"legs": deque([1])}, {"legs": [1]}),
        ([deque([1])], [[1]]),
        ([MappingProxyType({"a": deque([1])})], [{"a": [1]}]),
        (MappingProxyType({"legs": (deque([1]),)}), {"legs": [[1]]}),
        (Pairs({"legs": UserList([Pairs({"a": range(2)})])}), {"legs": [{"a": [0, 1]}]}),
    ],
    ids=[
        "deque",
        "mappingproxy",
        "mapping-subclass",
        "userlist",
        "range",
        "deque-in-dict",
        "deque-in-list",
        "mappingproxy-in-list",
        "deque-in-tuple-in-mappingproxy",
        "nested-subclasses",
    ],
)
def test_any_mapping_and_non_text_sequence_in_a_json_body_is_sent_as_json_in_one_post(
    client: Client, harness_run: HarnessRun, http: HttpMock, value: object, sent: object
):
    http.post(ORDERS, status=201, json=PLACED)

    assert keyed(client).post_crypto_api_raw(ORDERS_PATH, json=value) == PLACED  # pyright: ignore[reportArgumentType]

    (call,) = http.calls
    assert json.loads(call.request.content) == sent
    assert_signed_now(call.request, harness_run)


def test_a_container_a_json_body_holds_twice_is_sent_twice(client: Client, http: HttpMock):
    http.post(ORDERS, status=201, json=PLACED)
    shared = deque([1])

    keyed(client).post_crypto_api_raw(ORDERS_PATH, json={"a": shared, "b": [shared, shared]})  # pyright: ignore[reportArgumentType]

    (call,) = http.calls
    assert json.loads(call.request.content) == {"a": [1], "b": [[1], [1]]}


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        (b"1", "bytes"),
        ({1}, "set"),
        ({"legs": b"1"}, "bytes"),
        ([b"1"], "bytes"),
        (bytearray(b"1"), "bytearray"),
        (memoryview(b"1"), "memoryview"),
        (UserString("BTC"), "UserString"),
        ({"symbol": UserString("BTC")}, "UserString"),
    ],
    ids=[
        "bytes",
        "set",
        "bytes-in-dict",
        "bytes-in-list",
        "bytearray",
        "memoryview",
        "UserString",
        "UserString-in-dict",
    ],
)
def test_a_json_body_holding_another_kind_of_container_raises_type_error_before_sending(
    client: Client, http: HttpMock, value: object, kind: str
):
    with pytest.raises(TypeError, match=f"Object of type {kind} is not JSON serializable"):
        keyed(client).post_crypto_api_raw(ORDERS_PATH, json=value)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        (MappingProxyType({"limit_price": Decimal(1)}), "Decimal"),
        (deque([{1}]), "set"),
        (Pairs({"legs": UserList([b"1"])}), "bytes"),
    ],
    ids=["Decimal-in-mappingproxy", "set-in-deque", "bytes-in-userlist-in-mapping-subclass"],
)
def test_a_value_json_cant_encode_inside_a_converted_container_raises_type_error_before_sending(
    client: Client, http: HttpMock, value: object, kind: str
):
    with pytest.raises(TypeError, match=f"Object of type {kind} is not JSON serializable"):
        keyed(client).post_crypto_api_raw(ORDERS_PATH, json=value)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


def test_a_json_body_that_holds_itself_raises_value_error_before_sending(
    client: Client, http: HttpMock
):
    body: dict[str, object] = {}
    body["self"] = body

    with pytest.raises(ValueError, match="Circular reference"):
        keyed(client).post_crypto_api_raw(ORDERS_PATH, json=body)

    assert http.calls == []


def self_holding_deque() -> deque[object]:
    """Return a ``deque`` whose only item is itself."""
    body: deque[object] = deque()
    body.append(body)
    return body


def self_holding_proxy() -> MappingProxyType[str, object]:
    """Return a ``MappingProxyType`` over a dict that holds the proxy."""
    inner: dict[str, object] = {}
    proxy = MappingProxyType(inner)
    inner["self"] = proxy
    return proxy


@pytest.mark.parametrize(
    "make", [self_holding_deque, self_holding_proxy], ids=["deque", "mappingproxy"]
)
def test_a_converted_json_body_that_holds_itself_raises_value_error_before_sending(
    client: Client, http: HttpMock, make: Callable[[], object]
):
    with pytest.raises(ValueError, match=r"^Circular reference detected$"):
        keyed(client).post_crypto_api_raw(ORDERS_PATH, json=make())  # pyright: ignore[reportArgumentType]

    assert http.calls == []


def test_a_bad_path_is_refused_before_a_json_body_that_holds_itself(client: Client, http: HttpMock):
    with pytest.raises(ValueError, match=r"^path must be the official API's path, starting /api/$"):
        keyed(client).post_crypto_api_raw("/v2/orders/", json=self_holding_deque())  # pyright: ignore[reportArgumentType]

    assert http.calls == []


def test_a_raw_post_interrupted_after_sending_propagates_unchanged_with_no_note(
    client: Client, http: HttpMock
):
    http.post(ORDERS, body=KeyboardInterrupt())

    with pytest.raises(KeyboardInterrupt) as raised:
        keyed(client).post_crypto_api_raw(ORDERS_PATH, json=BODY)

    assert type(raised.value) is KeyboardInterrupt
    assert not hasattr(raised.value, "__notes__")
    assert len(http.calls) == 1


def test_an_async_raw_post_cancelled_once_sent_raises_with_no_note():
    async def place(client: AsyncClient) -> object:
        await client.set_crypto_api_keys(FAKE_API_KEY, FAKE_PRIVATE_KEY)
        return await client.post_crypto_api_raw(ORDERS_PATH, json=BODY)

    error, received = cancel_once_sent(place)

    assert not hasattr(error, "__notes__")
    assert [(r.method, str(r.url)) for r in received] == [("POST", OFFICIAL_HOST + ORDERS_PATH)]


@pytest.mark.parametrize("status", [201, 401])
def test_a_raw_post_carries_no_authorization_or_cookie_and_calls_no_hook(
    client: Client, harness_run: HarnessRun, http: HttpMock, status: int
):
    http.post(ORDERS, status=status, json=PLACED)
    hook = RecordingHook(http)
    install_session_hook(harness_run.client._state, hook)

    if status == 401:
        with pytest.raises(CryptoApiKeysRefusedError):
            keyed(client).post_crypto_api_raw(ORDERS_PATH, json=BODY)
    else:
        keyed(client).post_crypto_api_raw(ORDERS_PATH, json=BODY)

    (call,) = http.calls
    assert "Authorization" not in call.request.headers
    assert "Cookie" not in call.request.headers
    assert hook.records == []
