"""Failures once the order's POST has gone out on both clients.

Each failure raises its exported subclass: catchable as the request path's kind, and as
``CryptoApiOrderSentError``, carrying the client order id the POST sent, with the kind's status
and body kept and nothing chained but the read error of a 2xx answer that can't be read as an
order. The POST is sent exactly once. A failure after which the order may have been placed says
so, naming the id: in a note, or at the end of the message for a 2xx JSON answer that isn't the
order.
"""

import base64
import copy
import pickle
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from nacl.signing import SigningKey

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    CryptoApiKeysMissingError,
    CryptoApiKeysRefusedError,
    CryptoApiOrderConnectionFailedError,
    CryptoApiOrderKeysRefusedError,
    CryptoApiOrderRefusedError,
    CryptoApiOrderRetryLaterError,
    CryptoApiOrderSentError,
    CryptoApiOrderTimeoutError,
    CryptoApiOrderUnexpectedResponseError,
    GreenrobinStocksError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._crypto_trading_api import order_placement
from greenrobin_stocks._crypto_trading_api.order_errors import SENT_KINDS, sent_error
from greenrobin_stocks._request import install_session_hook
from tests.conftest import HttpMock
from tests.crypto_trading_api.orders_support import (
    CLIENT_ORDER_ID,
    PAIR_READ_PATH,
    PAIRS_URL,
    PLACEMENT_PATH,
    PLACEMENT_URL,
    SYMBOL,
    TOO_DEEP,
    compact,
    fix_client_order_id,
    keyed,
    methods_sent,
    order,
    placed_note,
    placed_outcome,
    serve_pair,
)
from tests.crypto_trading_api.support import (
    FAKE_API_KEY,
    FAKE_SEED,
    PLANTED_PRIVATE_KEY,
    signature_segments,
)
from tests.harness import SYNTHETIC_AUTHORIZATION, HarnessRun
from tests.request.leak_check import leak_check
from tests.request.support import RecordingHook
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

REFUSAL = {"type": "validation_error", "errors": [{"attr": "symbol", "detail": "synthetic"}]}
REFUSED_TEXT = "An API credential matching the passed in api key was not found."
BODY = {
    "symbol": SYMBOL,
    "client_order_id": CLIENT_ORDER_ID,
    "side": "buy",
    "type": "limit",
    "limit_order_config": {"asset_quantity": "100", "limit_price": "0.123400"},
}


def place(client: Client) -> object:
    return client.order_crypto_api_limit(SYMBOL, "100", "buy", "0.123400")


def posts_sent(http: HttpMock) -> int:
    return sum(1 for call in http.calls if call.request.method == "POST")


# (POST reply, the subclass raised, the kind it also is, the status kept)
FAILURES = [
    pytest.param(
        ({"status": 400, "json": REFUSAL}, CryptoApiOrderRefusedError, RequestRefusedError, 400),
        id="400",
    ),
    pytest.param(
        ({"status": 422, "json": REFUSAL}, CryptoApiOrderRefusedError, RequestRefusedError, 422),
        id="422",
    ),
    pytest.param(
        ({"status": 408, "json": REFUSAL}, CryptoApiOrderRefusedError, RequestRefusedError, 408),
        id="408",
    ),
    pytest.param(
        ({"status": 409, "json": REFUSAL}, CryptoApiOrderRefusedError, RequestRefusedError, 409),
        id="409",
    ),
    pytest.param(
        ({"status": 500, "json": REFUSAL}, CryptoApiOrderRefusedError, RequestRefusedError, 500),
        id="500",
    ),
    pytest.param(
        (
            {"status": 302, "headers": {"Location": "https://elsewhere.example.com/"}},
            CryptoApiOrderRefusedError,
            RequestRefusedError,
            302,
        ),
        id="redirect",
    ),
    pytest.param(
        (
            {"status": 429, "json": REFUSAL, "headers": {"Retry-After": "2"}},
            CryptoApiOrderRetryLaterError,
            RetryLaterError,
            429,
        ),
        id="429",
    ),
    pytest.param(
        ({"status": 503, "json": REFUSAL}, CryptoApiOrderRetryLaterError, RetryLaterError, 503),
        id="503",
    ),
    pytest.param(
        (
            {"body": httpx2.ReadTimeout("synthetic")},
            CryptoApiOrderTimeoutError,
            RequestTimeoutError,
            None,
        ),
        id="timeout",
    ),
    pytest.param(
        (
            {"body": httpx2.ConnectError("synthetic")},
            CryptoApiOrderConnectionFailedError,
            ConnectionFailedError,
            None,
        ),
        id="transport",
    ),
    pytest.param(
        (
            {"body": httpx2.RemoteProtocolError("synthetic")},
            CryptoApiOrderConnectionFailedError,
            ConnectionFailedError,
            None,
        ),
        id="dropped",
    ),
    pytest.param(
        (
            {"status": 201, "body": "synthetic order placed"},
            CryptoApiOrderUnexpectedResponseError,
            UnexpectedResponseError,
            201,
        ),
        id="text-answer",
    ),
    pytest.param(
        (
            {"status": 201, "body": TOO_DEEP, "headers": {"Content-Type": "application/json"}},
            CryptoApiOrderUnexpectedResponseError,
            UnexpectedResponseError,
            201,
        ),
        id="nested-too-deep",
    ),
    pytest.param(
        (
            {"status": 201, "json": dict[str, str]()},
            CryptoApiOrderUnexpectedResponseError,
            UnexpectedResponseError,
            201,
        ),
        id="empty-object",
    ),
    pytest.param(
        (
            {"status": 201, "json": {"detail": "gateway"}},
            CryptoApiOrderUnexpectedResponseError,
            UnexpectedResponseError,
            201,
        ),
        id="no-order-id",
    ),
]

# A 2xx answer that can't be read as an order, in the same shape: its error chains from the
# read error, so these have their own test.
UNREADABLE = [
    pytest.param(
        (
            {"status": 201},
            CryptoApiOrderUnexpectedResponseError,
            UnexpectedResponseError,
            201,
        ),
        id="no-body",
    ),
    pytest.param(
        (
            {"status": 201, "json": ["synthetic"]},
            CryptoApiOrderUnexpectedResponseError,
            UnexpectedResponseError,
            201,
        ),
        id="json-list",
    ),
    pytest.param(
        (
            {"status": 201, "json": order(average_price="synthetic")},
            CryptoApiOrderUnexpectedResponseError,
            UnexpectedResponseError,
            201,
        ),
        id="unreadable-field",
    ),
]


@pytest.mark.parametrize("failure", FAILURES)
def test_a_failure_after_the_post_carries_the_client_order_id_and_keeps_its_kind(
    client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    failure: tuple[dict[str, Any], type[CryptoApiOrderSentError], type[Exception], int | None],
):
    reply, subclass, kind, status = failure
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, **reply)

    with pytest.raises(kind) as raised:
        place(keyed(client))

    error = raised.value
    assert type(error) is subclass
    assert isinstance(error, CryptoApiOrderSentError)
    assert error.client_order_id == CLIENT_ORDER_ID
    assert error.args == (str(error),)
    assert getattr(error, "status", None) == status
    if "json" in reply and status is not None:
        assert getattr(error, "body", None) == reply["json"]
    assert error.__cause__ is None
    assert error.__context__ is None
    assert posts_sent(http) == 1


@pytest.mark.parametrize("status", [408, 409])
def test_a_408_or_409_to_the_post_is_raised_as_a_5xx_is(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch, status: int
):
    fix_client_order_id(monkeypatch)
    keyed(client)
    raised: dict[int, CryptoApiOrderSentError] = {}
    for answered in (500, status):
        serve_pair(http)
        http.post(PLACEMENT_URL, status=answered, json=REFUSAL)
        with pytest.raises(CryptoApiOrderSentError) as caught:
            place(client)
        raised[answered] = caught.value

    server, timed_out = raised[500], raised[status]
    assert type(timed_out) is type(server)
    assert str(timed_out) == str(server).replace("status 500", f"status {status}")
    assert timed_out.client_order_id == server.client_order_id == CLIENT_ORDER_ID
    assert getattr(timed_out, "__notes__", []) == getattr(server, "__notes__", [])
    assert posts_sent(http) == 2


@pytest.mark.parametrize("failure", UNREADABLE)
def test_a_success_answer_that_cant_be_read_as_an_order_keeps_its_status_and_body(
    client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    failure: tuple[dict[str, Any], type[CryptoApiOrderSentError], type[Exception], int | None],
):
    reply, _, _, _ = failure
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, **reply)

    with pytest.raises(CryptoApiOrderUnexpectedResponseError) as raised:
        place(keyed(client))

    error = raised.value
    assert type(error) is CryptoApiOrderUnexpectedResponseError
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        "https://trading.robinhood.com/api/v1/crypto/trading/orders/",
        201,
        reply.get("json"),
    )
    assert error.client_order_id == CLIENT_ORDER_ID
    assert str(error).endswith(f"; {placed_outcome()}")
    assert not hasattr(error, "__notes__")
    assert "synthetic" not in str(error)
    # A reply with no body is refused before any build, so nothing chains to it.
    expected_cause = UnreadableFieldError if "json" in reply else None
    assert (None if error.__cause__ is None else type(error.__cause__)) is expected_cause
    assert error.__context__ is None
    assert posts_sent(http) == 1


def public_attributes(error: BaseException) -> dict[str, object]:
    # dir() and getattr() see slots and properties too, which vars() would miss.
    names = (name for name in dir(error) if not name.startswith("_"))
    return {name: value for name in names if not callable(value := getattr(error, name, None))}


# FAILURES, UNREADABLE, and a 401, whose subclass is the keys-refused kind's
EVERY_FAILURE = [
    *FAILURES,
    *UNREADABLE,
    pytest.param(
        (
            {"status": 401, "body": REFUSED_TEXT},
            CryptoApiOrderKeysRefusedError,
            CryptoApiKeysRefusedError,
            401,
        ),
        id="401",
    ),
]


@pytest.mark.parametrize("failure", EVERY_FAILURE)
def test_a_failure_after_the_post_keeps_every_attribute_of_the_kind_raised(
    client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    failure: tuple[dict[str, Any], type[CryptoApiOrderSentError], type[Exception], int | None],
):
    reply, subclass, _, _ = failure
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, **reply)
    mapped: list[Exception] = []

    def recording(error: Exception, client_order_id: str) -> CryptoApiOrderSentError:
        mapped.append(error)
        return sent_error(error, client_order_id)

    monkeypatch.setattr(order_placement, "sent_error", recording)

    with pytest.raises(subclass) as raised:
        place(keyed(client))

    (kind_raised,) = mapped
    kept = public_attributes(raised.value)
    assert kept.pop("client_order_id") == CLIENT_ORDER_ID
    assert kept == public_attributes(kind_raised)
    assert getattr(raised.value, "__notes__", None) == getattr(kind_raised, "__notes__", None)


# Where each failure says the order may have been placed: a note, the message's end, or nowhere
# (a refusal the library takes as the order not placed, or a connection refused before the POST)
SAYS_PLACED = {
    **dict.fromkeys(
        [
            "408",
            "409",
            "500",
            "redirect",
            "503",
            "timeout",
            "dropped",
            "text-answer",
            "nested-too-deep",
        ],
        "note",
    ),
    **dict.fromkeys(
        ["empty-object", "no-order-id", "no-body", "json-list", "unreadable-field"], "message"
    ),
    **dict.fromkeys(["400", "422", "429", "transport", "401"], None),
}


@pytest.mark.parametrize(
    ("failure", "says"),
    [pytest.param(case.values[0], SAYS_PLACED[str(case.id)], id=case.id) for case in EVERY_FAILURE],
)
def test_a_failure_the_order_may_have_followed_says_so_with_the_client_order_id(
    client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    failure: tuple[dict[str, Any], type[CryptoApiOrderSentError], type[Exception], int | None],
    says: str | None,
):
    reply, subclass, _, _ = failure
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, **reply)

    with pytest.raises(subclass) as raised:
        place(keyed(client))

    error = raised.value
    notes = getattr(error, "__notes__", [])
    assert notes == ([placed_note()] if says == "note" else [])
    if says == "message":
        assert str(error).endswith(f"; {placed_outcome()}")
    else:
        assert CLIENT_ORDER_ID not in str(error)
        assert "may have been placed" not in str(error)


def test_every_failure_case_says_where_the_order_may_have_been_placed():
    assert {case.id for case in EVERY_FAILURE} == set(SAYS_PLACED)


def pickled(error: Exception) -> Exception:
    return pickle.loads(pickle.dumps(error))  # noqa: S301 -- the test's own exception


@pytest.mark.parametrize("copied", [pickled, copy.copy, copy.deepcopy])
@pytest.mark.parametrize("failure", EVERY_FAILURE)
def test_a_failure_after_the_post_survives_pickle_and_copy_with_its_id(
    client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    failure: tuple[dict[str, Any], type[CryptoApiOrderSentError], type[Exception], int | None],
    copied: Callable[[Exception], Exception],
):
    reply, subclass, _, _ = failure
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, **reply)

    with pytest.raises(subclass) as raised:
        place(keyed(client))

    again = copied(raised.value)
    assert type(again) is subclass
    assert again.args == raised.value.args
    assert vars(again) == vars(raised.value)
    assert vars(again)["client_order_id"] == CLIENT_ORDER_ID


@pytest.mark.parametrize("copied", [pickled, copy.copy, copy.deepcopy])
def test_a_sent_error_built_directly_carries_its_client_order_id_through_pickle_and_copy(
    copied: Callable[[Exception], Exception],
):
    error = CryptoApiOrderSentError("synthetic failure", client_order_id=CLIENT_ORDER_ID)

    again = copied(error)

    assert error.client_order_id == CLIENT_ORDER_ID
    assert str(error) == "synthetic failure"
    assert type(again) is CryptoApiOrderSentError
    assert again.args == error.args
    assert vars(again) == vars(error)


def test_a_sent_error_cannot_be_built_without_a_client_order_id():
    with pytest.raises(TypeError, match="client_order_id"):
        CryptoApiOrderSentError("synthetic failure")  # pyright: ignore[reportCallIssue]


def test_a_failure_after_the_post_carries_a_given_client_order_id(client: Client, http: HttpMock):
    given = "cccccccc-0000-4000-8000-000000000001"
    serve_pair(http)
    http.post(PLACEMENT_URL, body=httpx2.ReadTimeout("synthetic"))

    with pytest.raises(CryptoApiOrderTimeoutError) as raised:
        keyed(client).order_crypto_api_limit(
            SYMBOL, "100", "buy", "0.123400", client_order_id=given
        )

    assert raised.value.client_order_id == given
    assert given not in str(raised.value)
    assert raised.value.__notes__ == [placed_note(given)]
    assert posts_sent(http) == 1


def test_a_refusal_keeps_the_kinds_message_and_attributes(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, status=429, json=REFUSAL, headers={"Retry-After": "2"})

    with pytest.raises(CryptoApiOrderRetryLaterError) as raised:
        place(keyed(client))

    error = raised.value
    assert str(error) == (
        "retry later: POST https://trading.robinhood.com/api/v1/crypto/trading/orders/, "
        "status 429, saying 'synthetic': retry after 2 s"
    )
    assert (error.method, error.url, error.retry_after) == (
        "POST",
        "https://trading.robinhood.com/api/v1/crypto/trading/orders/",
        2.0,
    )


def test_a_timeout_says_what_ran_out_and_not_the_id(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, body=httpx2.ReadTimeout("synthetic"))

    with pytest.raises(RequestTimeoutError) as raised:
        place(keyed(client))

    assert str(raised.value) == (
        "timed out: POST https://trading.robinhood.com/api/v1/crypto/trading/orders/: "
        "no answer came within the timeout"
    )


def test_an_unreadable_answer_names_the_model_and_field_without_the_value(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, status=201, json=order(average_price="synthetic"))

    with pytest.raises(CryptoApiOrderUnexpectedResponseError) as raised:
        place(keyed(client))

    assert str(raised.value) == (
        "unexpected answer: POST https://trading.robinhood.com/api/v1/crypto/trading/orders/, "
        "status 201: the reply can't be read as an order (CryptoApiOrder.average_price: "
        f"expected a decimal number); {ANSWER_CLAUSE}; {placed_outcome()}"
    )
    assert "synthetic" not in str(raised.value)


def test_a_text_answer_says_the_order_may_have_been_placed(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, status=201, body="synthetic order placed")

    with pytest.raises(CryptoApiOrderUnexpectedResponseError) as raised:
        place(keyed(client))

    assert "may have been placed" not in str(raised.value)
    assert raised.value.__notes__ == [placed_note()]
    assert posts_sent(http) == 1


@pytest.mark.parametrize("answer", [{}, {"detail": "gateway"}], ids=["empty", "detail"])
def test_a_success_answer_with_no_order_id_says_the_order_may_have_been_placed(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch, answer: dict[str, str]
):
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, status=201, json=answer)

    with pytest.raises(CryptoApiOrderUnexpectedResponseError) as raised:
        place(keyed(client))

    assert str(raised.value) == (
        "unexpected answer: POST https://trading.robinhood.com/api/v1/crypto/trading/orders/, "
        f"status 201: the reply can't be read as an order (it has no id); {ANSWER_CLAUSE}; "
        f"{placed_outcome()}"
    )
    assert not hasattr(raised.value, "__notes__")
    assert posts_sent(http) == 1


def test_an_interrupt_after_the_post_propagates_unchanged_with_no_id(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch
):
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, body=KeyboardInterrupt())

    with pytest.raises(KeyboardInterrupt) as raised:
        place(keyed(client))

    assert type(raised.value) is KeyboardInterrupt
    assert not hasattr(raised.value, "__notes__")
    assert posts_sent(http) == 1


# A 401, no keys, and failures before the POST


@pytest.mark.parametrize(
    "body", [{"body": REFUSED_TEXT}, {"json": {"type": "client_error", "errors": []}}]
)
def test_a_401_raises_the_keys_refused_subclass_with_the_id_and_no_resend(
    client: Client, http: HttpMock, monkeypatch: pytest.MonkeyPatch, body: dict[str, Any]
):
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, status=401, **body)

    with pytest.raises(CryptoApiKeysRefusedError) as raised:
        place(keyed(client))

    error = raised.value
    assert type(error) is CryptoApiOrderKeysRefusedError
    assert isinstance(error, RequestRefusedError)
    assert error.client_order_id == CLIENT_ORDER_ID
    assert CLIENT_ORDER_ID not in str(error)
    assert error.status == 401
    assert error.body is not None
    assert "check the keys and the machine's clock" in str(error)
    assert posts_sent(http) == 1


def test_a_keyless_client_raises_keys_missing_and_sends_nothing(client: Client, http: HttpMock):
    with pytest.raises(CryptoApiKeysMissingError) as raised:
        place(client)

    assert not isinstance(raised.value, CryptoApiOrderSentError)
    assert http.calls == []


def pair_read_refused(http: HttpMock) -> None:
    http.get(PAIRS_URL, status=500, json=REFUSAL)


def pair_read_unauthorized(http: HttpMock) -> None:
    http.get(PAIRS_URL, status=401, body=REFUSED_TEXT)


@pytest.mark.parametrize(
    "before",
    [
        pytest.param((serve_pair, "0.1234567", ValueError), id="off-increment"),
        pytest.param(
            (
                pair_read_refused,
                "0.123400",
                RequestRefusedError,
            ),
            id="pair-read-500",
        ),
        pytest.param(
            (
                pair_read_unauthorized,
                "0.123400",
                CryptoApiKeysRefusedError,
            ),
            id="pair-read-401",
        ),
    ],
)
def test_an_exception_before_the_post_names_no_client_order_id(
    client: Client,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    before: tuple[Any, str, type[Exception]],
):
    setup, limit_price, raised = before
    fix_client_order_id(monkeypatch)
    setup(http)

    with pytest.raises(raised) as excinfo:
        keyed(client).order_crypto_api_limit(SYMBOL, "100", "buy", limit_price)

    assert not isinstance(excinfo.value, CryptoApiOrderSentError)
    assert CLIENT_ORDER_ID not in str(excinfo.value)
    assert posts_sent(http) == 0


# The session is never used


@pytest.mark.parametrize(
    "answer",
    [{"status": 201, "json": order(client_order_id=None)}, {"status": 401, "body": REFUSED_TEXT}],
)
def test_a_logged_in_client_sends_no_session_authorization_login_or_refresh(
    client: Client, harness_run: HarnessRun, http: HttpMock, answer: dict[str, Any]
):
    hook = RecordingHook(http)
    install_session_hook(harness_run.client._state, hook)
    assert harness_run.client._state.logged_in
    serve_pair(http)
    http.post(PLACEMENT_URL, **answer)

    try:
        place(keyed(client))
    except CryptoApiKeysRefusedError:
        assert answer["status"] == 401

    assert [method for method, _ in methods_sent(http)] == ["GET", "POST"]
    for call in http.calls:
        assert call.request.url.host == "trading.robinhood.com"
        assert "Authorization" not in call.request.headers
        assert SYNTHETIC_AUTHORIZATION not in str(call.request.headers)
    assert hook.records == []


# The leak check, with the keys and every signature sent planted


def signature(path: str, method: str, now: float, body: bytes = b"") -> str:
    message = f"{FAKE_API_KEY}{int(now)}{path}{method}".encode() + body
    return base64.b64encode(SigningKey(FAKE_SEED).sign(message).signature).decode("ascii")


@pytest.mark.parametrize(
    "reply",
    [
        {"status": 500, "json": REFUSAL},
        {"status": 401, "body": REFUSED_TEXT},
        {"body": httpx2.ReadTimeout("synthetic")},
        {"status": 201, "json": order(average_price="synthetic")},
    ],
    ids=["500", "401", "timeout", "unreadable"],
)
def test_no_key_or_signature_leaks_from_a_failure_after_the_post(
    client: Client,
    harness_run: HarnessRun,
    http: HttpMock,
    monkeypatch: pytest.MonkeyPatch,
    reply: dict[str, Any],
):
    fix_client_order_id(monkeypatch)
    serve_pair(http)
    http.post(PLACEMENT_URL, **reply)
    now = harness_run.clock.now()
    signatures = {
        signature(PAIR_READ_PATH, "GET", now),
        signature(PLACEMENT_PATH, "POST", now, compact(BODY)),
    }
    planted = [segment for value in signatures for segment in signature_segments(value)]
    keyed(client)

    with leak_check(FAKE_API_KEY, PLANTED_PRIVATE_KEY, *planted) as check:
        with pytest.raises(CryptoApiOrderSentError) as raised:
            place(client)
        check.inspect(raised.value)
        check.inspect(vars(raised.value))

    assert {call.request.headers["x-signature"] for call in http.calls} == signatures


# The mapping itself


# The EVERY_FAILURE tests above check each kind's subclass through a placement; this
# checks which kinds a placement catches.
def test_a_placement_catches_every_kind_a_sent_failure_has():
    kinds = {kind.__name__ for kind in SENT_KINDS}

    assert kinds == {
        "CryptoApiKeysRefusedError",
        "RetryLaterError",
        "RequestRefusedError",
        "RequestTimeoutError",
        "ConnectionFailedError",
        "UnexpectedResponseError",
    }


@pytest.mark.parametrize("error", [ValueError("synthetic"), GreenrobinStocksError("synthetic")])
def test_an_exception_of_no_kind_is_a_bug_not_a_none(error: Exception):
    with pytest.raises(AssertionError) as raised:
        sent_error(error, CLIENT_ORDER_ID)

    assert str(raised.value) == (
        f"no sent-error subclass for {type(error).__name__}; this is a bug in greenrobin-stocks: "
        "report it at https://github.com/Jartan-LLC/greenrobin-stocks/issues"
    )


def test_the_subclass_order_puts_its_kind_before_the_sent_base():
    assert CryptoApiOrderTimeoutError.__mro__[1:4] == (
        RequestTimeoutError,
        RequestTimeoutError.__mro__[1],
        CryptoApiOrderSentError,
    )
    assert issubclass(CryptoApiOrderSentError, GreenrobinStocksError)
