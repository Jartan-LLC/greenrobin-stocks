"""Option orders take a caller's ``ref_id`` and carry the one sent on the may-have-placed error.

Every single-leg option order method and every spread method take ``ref_id`` keyword-only, last.
A ``ref_id`` that isn't a UUID in lower case with hyphens is refused before any request, the
option lookup and the account listing included. A valid one is sent unchanged in the order's one
POST, which is otherwise the body sent without it, and the resend after a 401 carries it too;
``None`` sends a fresh UUID4. An error after which the order may have been placed holds the id as
``ref_id`` and in its note or message; a refusal, a POST never sent and a failed read before the
POST hold neither.

Single legs and spreads reach the POST through their own pipelines, so the cases that fail the
POST run on one method of each.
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
    OptionOrder,
    RequestFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    RetryLaterError,
    UnexpectedResponseError,
)
from greenrobin_stocks._accounts._selection.operations import ACCOUNTS_URL, LISTING_PARAMS
from greenrobin_stocks._request import install_session_hook
from tests.conftest import HttpMock
from tests.option_orders.placement import support as placement
from tests.option_orders.spreads import support as spreads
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

# Each method with a valid call: every single-leg method's, and each spread method with a two-leg
# spread by contract.
_SPREAD_LEADING: dict[str, tuple[object, ...]] = {
    "order_option_spread": ("aapl", 2, "debit", "0.35"),
    "order_option_credit_spread": ("aapl", 2, "0.35"),
    "order_option_debit_spread": ("aapl", 2, "0.35"),
}
CALLS: dict[str, tuple[tuple[object, ...], dict[str, object]]] = {
    **{name: (positional, keywords) for name, positional, keywords in placement.CALLS},
    **{
        name: (positional, {"spread": spreads.contract_legs()})
        for name, positional in _SPREAD_LEADING.items()
    },
}
METHODS = tuple(CALLS)
SPREAD_METHODS = frozenset(_SPREAD_LEADING)
# One method per send path: a single leg and a spread.
SEND_PATHS = ("order_buy_option_limit", "order_option_spread")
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
# A failure of the POST Robinhood may have acted on: the mock's reply and the kind it raises.
NOTED: list[Any] = [
    pytest.param({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError, id="500"),
    pytest.param(
        {"status": 503, "json": {"detail": "synthetic"}, "headers": {"Retry-After": "1"}},
        RetryLaterError,
        id="503",
    ),
    pytest.param({"status": 408, "json": {"detail": "synthetic"}}, RequestRefusedError, id="408"),
    pytest.param({"status": 409, "json": {"detail": "synthetic"}}, RequestRefusedError, id="409"),
    pytest.param({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError, id="read-timeout"),
    pytest.param(
        {"body": httpx2.RemoteProtocolError("synthetic")},
        ConnectionFailedError,
        id="dropped-after-sending",
    ),
]
# A failure of the POST Robinhood refused, or of a POST never sent.
UNNOTED: list[Any] = [
    pytest.param({"status": 400, "json": {"detail": "synthetic"}}, RequestRefusedError, id="400"),
    pytest.param(
        {"status": 429, "json": {"detail": "synthetic"}, "headers": {"Retry-After": "1"}},
        RetryLaterError,
        id="429",
    ),
    pytest.param(
        {"body": httpx2.ConnectError("synthetic")},
        ConnectionFailedError,
        id="refused-before-sending",
    ),
]
# A success reply that holds no order with an id, and the reason its message gives.
UNREADABLE: list[Any] = [
    pytest.param({"status": 201, "body": b""}, "(it has no body)", id="no-body"),
    pytest.param({"status": 201, "json": {"detail": "synthetic"}}, "(it has no id)", id="no-id"),
]
ACCEPTED: dict[str, Any] = {"status": 201, "json": placement.order_answer()}


def answer_reads(http: HttpMock, name: str) -> None:
    """Answer the option lookups and the account listing ``name``'s order sends first."""
    if name in SPREAD_METHODS:
        spreads.answer_contract_lookups(http)
        spreads.answer_listing(http)
    else:
        placement.answer_lookup(http, name)
        placement.answer_listing(http)


def call(client: Client, name: str, **ref_id: object) -> Any:
    """Call ``name`` with its valid arguments and ``ref_id``, when given."""
    positional, keywords = CALLS[name]
    return getattr(client, name)(*positional, **keywords, **ref_id)


def place(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], **ref_id: object
) -> Any:
    """Answer ``name``'s reads and its POST with ``reply``, then call it."""
    answer_reads(http, name)
    placement.answer_post(http, **reply)
    return call(client, name, **ref_id)


def posted_bodies(http: HttpMock) -> list[dict[str, Any]]:
    """The decoded JSON body of every POST sent, in order."""
    return [json.loads(c.request.content) for c in http.calls if c.request.method == "POST"]


def requests(http: HttpMock) -> list[tuple[str, str]]:
    """Each request sent, in order: its method and URL."""
    return [(c.request.method, str(c.request.url)) for c in http.calls]


def notes(error: BaseException) -> list[str]:
    """The notes added to ``error``, ``[]`` when none."""
    return getattr(error, "__notes__", [])


# The parameter: keyword-only, last, an optional str defaulting to None


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_option_order_method_takes_ref_id_last_and_keyword_only(cls: type, name: str):
    method = getattr(cls, name)
    last = list(inspect.signature(method).parameters.values())[-1]

    assert (last.name, last.kind, last.default) == ("ref_id", last.KEYWORD_ONLY, None)
    assert typing.get_type_hints(method)["ref_id"] == str | None


# A refused ref_id raises before any request, with the check's exact message


def refusal(value: object) -> str:
    """The exact message for a refused ref_id: its type for a non-str, the value for a str."""
    if isinstance(value, str):
        return (
            "ref_id must be a UUID in lower case with hyphens, as str(uuid.uuid4()) writes it, "
            f"not {value!r}"
        )
    return f"ref_id must be a str or None, not {type(value).__name__}"


@pytest.mark.parametrize(("value", "error"), REFUSED)
@pytest.mark.parametrize("name", METHODS)
def test_a_refused_ref_id_raises_naming_it_with_no_request(
    client: Client, http: HttpMock, name: str, value: object, error: type[Exception]
):
    answer_reads(http, name)
    placement.answer_post(http, **ACCEPTED)

    with pytest.raises(error) as raised:
        call(client, name, ref_id=value)

    assert type(raised.value) is error
    assert str(raised.value) == refusal(value)
    assert http.calls == []


# A valid ref_id is sent unchanged in the one POST, whose body is otherwise the same


@pytest.mark.parametrize("name", METHODS)
def test_a_caller_ref_id_is_sent_unchanged_in_the_one_post(
    client: Client, http: HttpMock, name: str
):
    place(client, http, name, ACCEPTED)
    (without,) = posted_bodies(http)
    requests_without = requests(http)
    http.reset()

    order = place(client, http, name, ACCEPTED, ref_id=REF_ID)

    (sent,) = posted_bodies(http)
    assert without["ref_id"] != REF_ID
    assert sent == {**without, "ref_id": REF_ID}
    assert requests(http) == requests_without
    assert isinstance(order, OptionOrder)


# None sends a fresh lower-case UUID4


@pytest.mark.parametrize("name", SEND_PATHS)
def test_none_sends_a_fresh_lower_case_uuid4(client: Client, http: HttpMock, name: str):
    place(client, http, name, ACCEPTED, ref_id=None)
    place(client, http, name, ACCEPTED, ref_id=None)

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
    answer_reads(http, name)
    placement.answer_post(http, status=401, json={"detail": "synthetic"})
    placement.answer_post(http, **ACCEPTED)

    call(client, name, ref_id=REF_ID)

    first, second = posted_bodies(http)
    assert first == second
    assert first["ref_id"] == REF_ID


@pytest.mark.parametrize("name", SEND_PATHS)
def test_a_500_to_the_resend_after_a_401_carries_the_id_note_and_ref_id(
    client: Client, http: HttpMock, name: str
):
    install_session_hook(client._state, RecordingHook(http, unauthorized=renew))
    answer_reads(http, name)
    placement.answer_post(http, status=401, json={"detail": "synthetic"})
    placement.answer_post(http, status=500, json={"detail": "synthetic"})

    with pytest.raises(RequestRefusedError) as raised:
        call(client, name, ref_id=REF_ID)

    assert raised.value.status == 500
    assert raised.value.ref_id == REF_ID
    assert notes(raised.value) == [ID_NOTE]
    assert [body["ref_id"] for body in posted_bodies(http)] == [REF_ID, REF_ID]


# The error after which the order may have been placed carries the id; no other error does


@pytest.mark.parametrize(("reply", "kind"), NOTED)
@pytest.mark.parametrize("name", SEND_PATHS)
def test_a_failure_the_order_may_have_been_placed_after_carries_the_id(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], kind: type[Exception]
):
    with pytest.raises(RequestFailedError) as raised:
        place(client, http, name, reply, ref_id=REF_ID)

    assert type(raised.value) is kind
    assert raised.value.ref_id == REF_ID
    assert notes(raised.value) == [ID_NOTE]
    assert len(posted_bodies(http)) == 1


@pytest.mark.parametrize(("reply", "kind"), UNNOTED)
@pytest.mark.parametrize("name", SEND_PATHS)
def test_a_refusal_or_an_unsent_post_carries_neither_ref_id_nor_note(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], kind: type[Exception]
):
    with pytest.raises(RequestFailedError) as raised:
        place(client, http, name, reply, ref_id=REF_ID)

    assert type(raised.value) is kind
    assert raised.value.ref_id is None
    assert notes(raised.value) == []
    assert len(posted_bodies(http)) == 1


@pytest.mark.parametrize(("reply", "reason"), UNREADABLE)
@pytest.mark.parametrize("name", SEND_PATHS)
def test_an_unreadable_success_reply_carries_the_id_and_ends_with_its_outcome(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], reason: str
):
    with pytest.raises(UnexpectedResponseError) as raised:
        place(client, http, name, reply, ref_id=REF_ID)

    assert type(raised.value) is UnexpectedResponseError
    assert raised.value.ref_id == REF_ID
    assert str(raised.value).endswith(f"{reason}; {ID_OUTCOME}")
    assert notes(raised.value) == []
    assert len(posted_bodies(http)) == 1


@pytest.mark.parametrize("name", SEND_PATHS)
def test_a_failed_account_read_carries_neither_and_sends_no_post(
    client: Client, http: HttpMock, name: str
):
    if name in SPREAD_METHODS:
        spreads.answer_contract_lookups(http)
    else:
        placement.answer_lookup(http, name)
    http.get(ACCOUNTS_URL, query=LISTING_PARAMS, status=500, json={"detail": "synthetic"})
    placement.answer_post(http, **ACCEPTED)

    with pytest.raises(RequestFailedError) as raised:
        call(client, name, ref_id=REF_ID)

    assert raised.value.ref_id is None
    assert notes(raised.value) == []
    assert posted_bodies(http) == []
