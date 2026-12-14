"""The order POST's failures, the answer's reading, and what a
spread logs and says (no account number leaks, no record of the sub-package's own).

Each failure case runs on ``order_option_spread`` and on a wrapper, on both clients, and counts the
POSTs: the order is never sent twice. A failure of the POST after it was sent, except a 4xx refusal
other than a 408 or 409, carries the note that the order may have been placed.
"""

import json
import logging
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    ConnectionFailedError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._request import install_session_hook
from tests.conftest import HttpMock, posts
from tests.harness import SYNTHETIC_AUTHORIZATION
from tests.option_orders.spreads.support import (
    ACCOUNT_URLS,
    FOREIGN_ID,
    NUMBERS,
    ORDERS_URL,
    SECOND,
    answer_by_id,
    answer_contract_lookups,
    answer_listing,
    answer_post,
    answer_spread,
    contract_leg,
    contract_legs,
    entries,
    id_leg,
    order_answer,
)
from tests.request.leak_check import leak_check
from tests.request.support import RENEWED_AUTHORIZATION, RecordingHook, renew

pytestmark = pytest.mark.unit

NAMES = ["order_option_spread", "order_option_credit_spread"]
PLACED_NOTE = (
    "The order may have been placed, so read the open orders and the recent order history "
    "before placing it again."
)
# Failures of the POST after it was sent, each with the kind it raises.
SENT_FAILURES = [
    pytest.param({"status": 502, "body": "synthetic gateway page"}, RequestRefusedError, id="502"),
    pytest.param(
        {"body": httpx2.ReadTimeout("synthetic timeout")}, RequestTimeoutError, id="read-timeout"
    ),
    pytest.param(
        {"body": httpx2.RemoteProtocolError("synthetic")},
        ConnectionFailedError,
        id="dropped-connection",
    ),
]
# Spread placement's NOT_PLACED, whose home is tests/stock_orders/placement/test_failures.py.
NOT_PLACED = [
    pytest.param(
        {"status": 400, "json": {"detail": "synthetic: order not accepted"}},
        RequestRefusedError,
        id="400",
    ),
    pytest.param({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError, id="unsent"),
]


def place(client: Client, name: str, **keywords: Any) -> object:
    leading: tuple[object, ...] = ("aapl", 2, "debit", "0.35")
    if name != "order_option_spread":
        leading = ("aapl", 2, "0.35")
    return getattr(client, name)(*leading, **{"spread": contract_legs(), **keywords})


def answer_all_but_the_post(http: HttpMock) -> None:
    answer_contract_lookups(http)
    answer_listing(http)


@pytest.mark.parametrize("name", NAMES)
def test_a_refused_post_raises_with_robinhoods_status_and_body_after_one_post(
    client: Client, http: HttpMock, name: str
):
    answer_all_but_the_post(http)
    answer_post(http, status=400, json={"detail": "synthetic refusal"})

    with pytest.raises(RequestRefusedError) as raised:
        place(client, name)

    assert (raised.value.status, raised.value.body) == (400, {"detail": "synthetic refusal"})
    assert len(posts(http)) == 1


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        ({"status": 500, "json": {"detail": "synthetic"}}, RequestRefusedError),
        ({"body": httpx2.ReadTimeout("synthetic")}, RequestTimeoutError),
        ({"body": httpx2.ConnectError("synthetic")}, ConnectionFailedError),
    ],
    ids=["500", "read-timeout", "connect-error"],
)
@pytest.mark.parametrize("name", NAMES)
def test_a_server_error_timeout_or_transport_error_raises_after_one_post(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], error: type[Exception]
):
    answer_all_but_the_post(http)
    answer_post(http, **reply)

    with pytest.raises(error):
        place(client, name)

    assert len(posts(http)) == 1


@pytest.mark.parametrize(("reply", "kind"), SENT_FAILURES)
@pytest.mark.parametrize("name", NAMES)
def test_a_post_that_fails_after_it_was_sent_notes_the_order_may_have_been_placed(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], kind: type[Exception]
):
    answer_all_but_the_post(http)
    answer_post(http, **reply)

    with pytest.raises(kind) as raised:
        place(client, name)

    assert type(raised.value) is kind
    assert raised.value.__notes__ == [PLACED_NOTE]
    assert len(posts(http)) == 1


@pytest.mark.parametrize(("reply", "kind"), NOT_PLACED)
@pytest.mark.parametrize("name", NAMES)
def test_a_refused_or_unsent_post_carries_no_note(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], kind: type[Exception]
):
    answer_all_but_the_post(http)
    answer_post(http, **reply)

    with pytest.raises(kind) as raised:
        place(client, name)

    assert type(raised.value) is kind
    assert not hasattr(raised.value, "__notes__")
    assert len(posts(http)) == 1


def order_without_id() -> dict[str, Any]:
    """The captured order record with its ``id`` removed."""
    order = order_answer()
    del order["id"]
    return order


NOT_AN_OBJECT = "OptionOrder: expected a JSON object"
NO_ID = "it has no id"
NO_BODY = "it has no body"
# Each: the reply as served, the status and body the error carries (None for no body), and the
# reason its message gives.
UNREADABLE_REPLIES = [
    pytest.param({"status": 204, "body": b""}, 204, None, NO_BODY, id="no-body"),
    pytest.param({"status": 201, "json": []}, 201, [], NOT_AN_OBJECT, id="not-an-object"),
    pytest.param(
        {"status": 201, "json": {**order_answer(), "price": "synthetic"}},
        201,
        {**order_answer(), "price": "synthetic"},
        "OptionOrder.price: expected a decimal number",
        id="unreadable-field",
    ),
    pytest.param(
        {"status": 201, "json": {"detail": "synthetic"}},
        201,
        {"detail": "synthetic"},
        NO_ID,
        id="no-id",
    ),
    pytest.param(
        {"status": 201, "json": order_without_id()},
        201,
        order_without_id(),
        NO_ID,
        id="order-without-id",
    ),
]
PLACED_OUTCOME = (
    "the order may have been placed, so read the open orders and the recent order history "
    "before placing it again"
)


@pytest.mark.parametrize(("reply", "status", "body", "reason"), UNREADABLE_REPLIES)
@pytest.mark.parametrize("name", NAMES)
def test_a_reply_that_holds_no_order_with_an_id_raises_unexpected_after_one_post(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    name: str,
    reply: dict[str, Any],
    status: int,
    body: object,
    reason: str,
):
    answer_all_but_the_post(http)
    answer_post(http, **reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        place(client, name)

    error = raised.value
    assert (error.method, error.url, error.status, error.body) == ("POST", ORDERS_URL, status, body)
    assert str(error).endswith(f"the reply can't be read as an order ({reason}); {PLACED_OUTCOME}")
    if reason not in {NO_ID, NO_BODY}:
        assert type(error.__cause__) is UnreadableFieldError
    assert len(posts(http)) == 1


@pytest.mark.parametrize("name", NAMES)
def test_a_post_answered_401_is_resent_once_with_the_same_body(
    client: Client, http: HttpMock, name: str
):
    hook = RecordingHook(http, unauthorized=renew)
    install_session_hook(client._state, hook)
    answer_all_but_the_post(http)
    answer_post(http, status=401, json={"detail": "synthetic"})
    answer_post(http, status=201, json=order_answer())

    place(client, name)

    sent = [c.request for c in http.calls if c.request.method == "POST"]
    assert len(sent) == 2
    first, second = (json.loads(post.content) for post in sent)
    assert first == second
    assert first["ref_id"]
    assert [record for record in hook.records if record[0] == "401"] == [
        ("401", SYNTHETIC_AUTHORIZATION)
    ]
    assert sent[1].headers["Authorization"] == RENEWED_AUTHORIZATION


# What a spread logs and says

PLANTED = (*NUMBERS, *ACCOUNT_URLS)


def test_a_refused_post_for_a_given_account_leaks_no_account_number(client: Client, http: HttpMock):
    answer_contract_lookups(http)
    answer_listing(http, entries())
    answer_post(http, SECOND, status=400, json={"detail": "synthetic refusal"})

    with pytest.raises(RequestRefusedError), leak_check(*PLANTED):
        place(client, "order_option_spread", account_number=SECOND)


def test_a_rule_refusal_leaks_no_account_number(client: Client, http: HttpMock):
    answer_contract_lookups(http)
    answer_by_id(http, FOREIGN_ID)
    answer_listing(http, entries())
    legs = [contract_leg(), id_leg(FOREIGN_ID, action="sell")]

    with pytest.raises(ValueError, match="'MSFT'"), leak_check(*PLANTED):
        place(client, "order_option_debit_spread", spread=legs, account_number=SECOND)


def test_a_spread_logs_nothing_of_its_own(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture
):
    answer_spread(http)

    with caplog.at_level(logging.DEBUG):
        place(client, "order_option_spread")

    assert caplog.records
    assert [
        r.name for r in caplog.records if r.name.startswith("greenrobin_stocks._option_orders")
    ] == []


def test_every_request_of_a_spread_is_served_by_the_suite_mock(client: Client, http: HttpMock):
    answer_spread(http)

    place(client, "order_option_spread")

    assert http.unmatched() == []
    assert len(http.calls) == 6
