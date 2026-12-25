"""App crypto orders under the money-POST reply rule: a success reply with no order raises.

Robinhood may have placed the order, so a 2xx reply with no body, or one holding no order id,
raises ``UnexpectedResponseError`` with the placed outcome and the ``ref_id`` sent after the
one POST; no method
returns ``None``, on either client.
"""

import inspect
import typing
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, Client, CryptoOrder, UnexpectedResponseError
from greenrobin_stocks._request.entries import PLACED_OUTCOME
from tests.conftest import HttpMock
from tests.crypto.support import (
    BRANCHES,
    ORDERS_URL,
    Branch,
    order_quote,
    posted_body,
    register_order_reads,
    sent_requests,
)
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

METHODS = (
    "order_buy_crypto_by_quantity",
    "order_buy_crypto_by_price",
    "order_buy_crypto_limit",
    "order_buy_crypto_limit_by_price",
    "order_sell_crypto_by_quantity",
    "order_sell_crypto_by_price",
    "order_sell_crypto_limit",
    "order_sell_crypto_limit_by_price",
    "order_crypto",
)
CLIENTS = [pytest.param(Client, id="Client"), pytest.param(AsyncClient, id="AsyncClient")]
NO_BODY: list[Any] = [
    pytest.param({"status": 204}, id="204"),
    pytest.param({"status": 200, "body": ""}, id="empty-200"),
    pytest.param({"status": 200, "json": None}, id="json-null"),
]


def place(client: Client, http: HttpMock, branch: Branch) -> UnexpectedResponseError:
    """Place the branch's order and return the error it raises; fails if it returns."""
    register_order_reads(http, quote=order_quote() if branch.market else None)
    with pytest.raises(UnexpectedResponseError) as caught:
        branch.call(client)
    return caught.value


def posts(http: HttpMock) -> list[tuple[str, str]]:
    return [request for request in sent_requests(http) if request[0] == "POST"]


@pytest.mark.parametrize("reply", NO_BODY)
@pytest.mark.parametrize("branch", BRANCHES)
def test_a_success_reply_with_no_body_raises_after_one_post(
    client: Client, http: HttpMock, branch: Branch, reply: dict[str, Any]
):
    http.post(ORDERS_URL, **reply)

    error = place(client, http, branch)

    ref_id = posted_body(http)["ref_id"]
    assert str(error).endswith(
        f"(it has no body); {PLACED_OUTCOME}; its ref_id is {ref_id}; {ANSWER_CLAUSE}"
    )
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        ORDERS_URL,
        reply["status"],
        None,
    )
    assert posts(http) == [("POST", ORDERS_URL)]


@pytest.mark.parametrize("branch", BRANCHES)
def test_an_empty_object_reply_raises_as_one_with_no_id(
    client: Client, http: HttpMock, branch: Branch
):
    http.post(ORDERS_URL, status=201, json={})

    error = place(client, http, branch)

    ref_id = posted_body(http)["ref_id"]
    assert str(error).endswith(
        f"(it has no id); {PLACED_OUTCOME}; its ref_id is {ref_id}; {ANSWER_CLAUSE}"
    )
    assert (error.status, error.body) == (201, {})
    assert posts(http) == [("POST", ORDERS_URL)]


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_order_method_returns_a_crypto_order_never_none(cls: type, name: str):
    assert typing.get_type_hints(getattr(cls, name))["return"] is CryptoOrder


@pytest.mark.parametrize("cls", CLIENTS)
@pytest.mark.parametrize("name", METHODS)
def test_each_docstring_says_a_reply_with_no_body_raises_after_the_post(cls: type, name: str):
    doc = " ".join((inspect.getdoc(getattr(cls, name)) or "").split())
    from_entry = doc.split(" UnexpectedResponseError: ", maxsplit=1)[1]
    entry = from_entry.split(" UnreadableFieldError: ", maxsplit=1)[0]

    assert "a success reply with no body" in entry.partition("After the POST")[2]
