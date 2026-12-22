"""App crypto orders take a caller's ``ref_id`` and carry the one sent on the may-have-placed error.

Every app crypto order method takes ``ref_id`` keyword-only, last. A ``ref_id`` that isn't a UUID
in lower case with hyphens is refused before any request, the crypto account read included. A
valid one is sent unchanged in the order's one POST, which is otherwise the body sent without it,
and the resend after a 401 carries it too; ``None`` sends a fresh UUID4. An error after which the
order may have been placed holds the id as ``ref_id`` and in its note or message; a refusal, a
POST never sent and a failed read before the POST hold neither.
"""

import inspect
import json
import re
import typing
import uuid
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    ConnectionFailedError,
    CryptoOrder,
    RequestFailedError,
    RequestRefusedError,
    UnexpectedResponseError,
)
from greenrobin_stocks._request import install_session_hook
from tests.conftest import HttpMock
from tests.crypto.support import (
    ACCOUNTS_URL,
    ORDERS_URL,
    order_quote,
    order_reply,
    register_order_reads,
    sent_requests,
)
from tests.request.support import RecordingHook, renew

pytestmark = pytest.mark.unit

REF_ID = "1b4e28ba-2fa1-41d2-883f-0016d3cca427"
LOWER_UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
# The outcome and note with the id, written out apart from the library.
ID_OUTCOME = (
    "the order may have been placed, so read the open orders and the recent order history "
    f"before placing it again; its ref_id is {REF_ID}"
)
ID_NOTE = (
    "The order may have been placed, so read the open orders and the recent order history "
    f"before placing it again; its ref_id is {REF_ID}."
)

# Each method, with valid arguments and whether it reads a quote (a market order).
CALLS: dict[str, tuple[tuple[str, ...], dict[str, str], bool]] = {
    "order_buy_crypto_by_quantity": (("DOGE", "10"), {}, True),
    "order_buy_crypto_by_price": (("DOGE", "1"), {}, True),
    "order_buy_crypto_limit": (("DOGE", "10", "0.010000"), {}, False),
    "order_buy_crypto_limit_by_price": (("DOGE", "1", "0.05"), {}, False),
    "order_sell_crypto_by_quantity": (("DOGE", "10"), {}, True),
    "order_sell_crypto_by_price": (("DOGE", "1"), {}, True),
    "order_sell_crypto_limit": (("DOGE", "10", "0.010000"), {}, False),
    "order_sell_crypto_limit_by_price": (("DOGE", "1", "0.05"), {}, False),
    "order_crypto": (("DOGE", "10", "buy"), {"limit_price": "0.010000"}, False),
}
METHODS = tuple(CALLS)
# One method per send path: a market order, which reads a quote, and a limit order.
SEND_PATHS = ("order_buy_crypto_by_quantity", "order_sell_crypto_limit")
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]

REFUSED: list[Any] = [
    pytest.param(1, TypeError, id="int"),
    pytest.param(REF_ID.encode(), TypeError, id="bytes"),
    pytest.param(uuid.UUID(REF_ID), TypeError, id="uuid-object"),
    pytest.param(True, TypeError, id="bool"),
    pytest.param("", ValueError, id="empty"),
    pytest.param(REF_ID.upper(), ValueError, id="upper-case"),
    pytest.param(REF_ID.replace("-", ""), ValueError, id="no-hyphens"),
    pytest.param(f"{{{REF_ID}}}", ValueError, id="braces"),
    pytest.param(f"urn:uuid:{REF_ID}", ValueError, id="urn-prefix"),
    pytest.param(f" {REF_ID} ", ValueError, id="surrounding-whitespace"),
]
# A failure of the POST Robinhood may have acted on: an id and the mock's reply.
NOTED: list[Any] = [
    pytest.param({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError, id="500"),
    pytest.param({"status": 503, "json": {"detail": "synthetic"}}, RequestRefusedError, id="503"),
    pytest.param({"status": 408, "json": {"detail": "synthetic"}}, RequestRefusedError, id="408"),
    pytest.param({"status": 409, "json": {"detail": "synthetic"}}, RequestRefusedError, id="409"),
    pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestFailedError, id="read-timeout"),
    pytest.param(
        {"body": httpx2.RemoteProtocolError("synthetic")},
        ConnectionFailedError,
        id="dropped-after-sending",
    ),
]
# A failure of the POST Robinhood refused, or of a POST never sent.
UNNOTED: list[Any] = [
    pytest.param({"status": 400, "json": {"detail": "synthetic"}}, id="400"),
    pytest.param({"status": 429, "json": {"detail": "synthetic"}}, id="429"),
    pytest.param({"body": httpx2.ConnectError("synthetic")}, id="refused-before-sending"),
]
# A success reply that can't be read as an order.
UNREADABLE: list[Any] = [
    pytest.param({"status": 204}, "(it has no body)", id="no-body"),
    pytest.param({"status": 201, "json": {}}, "(it has no id)", id="no-id"),
    pytest.param({"status": 201, "json": []}, "(CryptoOrder: expected a JSON object)", id="list"),
]


def place(client: Client, http: HttpMock, name: str, **ref_id: object) -> object:
    """Answer the method's reads and call it with its valid arguments and ``ref_id``."""
    args, keywords, market = CALLS[name]
    register_order_reads(http, quote=order_quote() if market else None)
    return getattr(client, name)(*args, **keywords, **ref_id)


def posted_bodies(http: HttpMock) -> list[dict[str, Any]]:
    """The decoded JSON body of every POST sent, in order."""
    return [json.loads(c.request.content) for c in http.calls if c.request.method == "POST"]


def notes(error: BaseException) -> list[str]:
    """The notes added to ``error``, ``[]`` when none."""
    return getattr(error, "__notes__", [])


# The parameter: keyword-only, last, an optional str defaulting to None


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_order_method_takes_ref_id_last_and_keyword_only(cls: type, name: str):
    method = getattr(cls, name)
    last = list(inspect.signature(method).parameters.values())[-1]

    assert (last.name, last.kind, last.default) == ("ref_id", last.KEYWORD_ONLY, None)
    assert typing.get_type_hints(method)["ref_id"] == str | None


# A refused ref_id raises before any request, naming ref_id and not holding the value


@pytest.mark.parametrize(("value", "error"), REFUSED)
@pytest.mark.parametrize("name", METHODS)
def test_a_refused_ref_id_raises_naming_it_with_no_request(
    client: Client, http: HttpMock, name: str, value: object, error: type[Exception]
):
    with pytest.raises(error) as raised:
        place(client, http, name, ref_id=value)

    assert type(raised.value) is error
    message = str(raised.value)
    assert message.startswith("ref_id must be ")
    assert REF_ID not in message.lower()
    assert http.calls == []


# A valid ref_id is sent unchanged in the one POST, whose body is otherwise the same


@pytest.mark.parametrize("name", METHODS)
def test_a_caller_ref_id_is_sent_unchanged_in_the_one_post(
    client: Client, http: HttpMock, name: str
):
    http.post(ORDERS_URL, status=201, json=order_reply())
    place(client, http, name)
    (without,) = posted_bodies(http)
    requests_without = sent_requests(http)
    http.reset()
    http.post(ORDERS_URL, status=201, json=order_reply())

    order = place(client, http, name, ref_id=REF_ID)

    (sent,) = posted_bodies(http)
    assert sent == {**without, "ref_id": REF_ID}
    assert sent_requests(http) == requests_without
    assert isinstance(order, CryptoOrder)


# None sends a fresh lower-case UUID4


@pytest.mark.parametrize("name", SEND_PATHS)
def test_none_sends_a_fresh_lower_case_uuid4(client: Client, http: HttpMock, name: str):
    http.post(ORDERS_URL, status=201, json=order_reply())

    place(client, http, name, ref_id=None)
    place(client, http, name, ref_id=None)

    first, second = (body["ref_id"] for body in posted_bodies(http))
    assert LOWER_UUID4.fullmatch(first)
    assert LOWER_UUID4.fullmatch(second)
    assert first != second


# The 401 resend carries the caller's ref_id, and a failure after it carries the id


@pytest.mark.parametrize("name", SEND_PATHS)
def test_the_resend_after_a_401_carries_the_caller_ref_id(
    client: Client, http: HttpMock, name: str
):
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))
    http.post(ORDERS_URL, status=401, json={"detail": "synthetic"})
    http.post(ORDERS_URL, status=201, json=order_reply())

    place(client, http, name, ref_id=REF_ID)

    first, second = posted_bodies(http)
    assert first == second
    assert first["ref_id"] == REF_ID


@pytest.mark.parametrize("name", SEND_PATHS)
def test_a_500_to_the_resend_after_a_401_carries_the_id_note_and_ref_id(
    client: Client, http: HttpMock, name: str
):
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))
    http.post(ORDERS_URL, status=401, json={"detail": "synthetic"})
    http.post(ORDERS_URL, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        place(client, http, name, ref_id=REF_ID)

    assert (raised.value.status, raised.value.ref_id, notes(raised.value)) == (
        500,
        REF_ID,
        [ID_NOTE],
    )
    assert [body["ref_id"] for body in posted_bodies(http)] == [REF_ID, REF_ID]


# A failure Robinhood may have acted on carries the id as ref_id and in its note


@pytest.mark.parametrize(("reply", "error"), NOTED)
@pytest.mark.parametrize("name", SEND_PATHS)
def test_a_failure_the_order_may_have_been_placed_after_carries_the_id(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], error: type[Exception]
):
    http.post(ORDERS_URL, **reply)

    with pytest.raises(error) as raised:
        place(client, http, name, ref_id=REF_ID)

    assert isinstance(raised.value, RequestFailedError)
    assert raised.value.ref_id == REF_ID
    assert notes(raised.value) == [ID_NOTE]
    assert len(posted_bodies(http)) == 1


@pytest.mark.parametrize("name", SEND_PATHS)
def test_a_drawn_ref_id_is_the_one_the_error_carries(client: Client, http: HttpMock, name: str):
    http.post(ORDERS_URL, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        place(client, http, name)

    (body,) = posted_bodies(http)
    assert raised.value.ref_id == body["ref_id"]
    assert notes(raised.value) == [ID_NOTE.replace(REF_ID, body["ref_id"])]


# A refusal, or a POST never sent, carries neither


@pytest.mark.parametrize("reply", UNNOTED)
@pytest.mark.parametrize("name", SEND_PATHS)
def test_a_refusal_or_an_unsent_post_carries_neither_ref_id_nor_note(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any]
):
    http.post(ORDERS_URL, **reply)

    with pytest.raises(RequestFailedError) as raised:
        place(client, http, name, ref_id=REF_ID)

    assert raised.value.ref_id is None
    assert notes(raised.value) == []
    assert len(posted_bodies(http)) == 1


# A success reply that can't be read as an order carries the id and ends with its outcome


@pytest.mark.parametrize(("reply", "reason"), UNREADABLE)
@pytest.mark.parametrize("name", SEND_PATHS)
def test_an_unreadable_success_reply_carries_the_id_and_ends_with_its_outcome(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], reason: str
):
    http.post(ORDERS_URL, **reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        place(client, http, name, ref_id=REF_ID)

    assert raised.value.ref_id == REF_ID
    assert str(raised.value).endswith(f"the reply can't be read as an order {reason}; {ID_OUTCOME}")
    assert notes(raised.value) == []
    assert len(posted_bodies(http)) == 1


# A failed read before the POST carries neither


@pytest.mark.parametrize("name", SEND_PATHS)
def test_a_failed_account_read_carries_neither_and_sends_no_post(
    client: Client, http: HttpMock, name: str
):
    http.get(ACCOUNTS_URL, query={}, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        getattr(client, name)(*CALLS[name][0], **CALLS[name][1], ref_id=REF_ID)

    assert raised.value.ref_id is None
    assert notes(raised.value) == []
    assert sent_requests(http) == [("GET", ACCOUNTS_URL)]
