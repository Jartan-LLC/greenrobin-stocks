"""A bank deposit or withdrawal answered with an empty success reply raises; an unlink doesn't.

A deposit's or withdrawal's POST moves money, so a 2xx reply with no body, or one with no id,
raises ``UnexpectedResponseError`` saying the transfer may have been made, after the one POST,
on both clients; both methods declare ``BankTransfer`` alone as their return. Unlinking a bank
account still returns ``None`` for a reply with no body.
"""

import inspect
import typing
from typing import Any

import pytest

from greenrobin_stocks import AsyncClient, BankTransfer, Client, UnexpectedResponseError
from tests.banking.transfers.listing import register_listing, the_post
from tests.banking.transfers.support import (
    RELATIONSHIP_ID,
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS_URL,
    made,
    only_call,
    sent_ref_id,
    transfer,
    unlink_url,
)
from tests.conftest import HttpMock
from tests.docstring_raises import entries
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

CLASSES = [Client, AsyncClient]
# A 2xx reply with no body, as each status and form gives one.
NO_BODY = [
    pytest.param({"status": 204}, 204, id="204"),
    pytest.param({"status": 200, "body": b""}, 200, id="empty-200"),
    pytest.param({"status": 200, "json": None}, 200, id="json-null"),
]


def unreadable(status: int, reason: str, ref_id: str) -> str:
    """The message of a transfer reply ``reason`` makes unreadable, answered ``status``."""
    return (
        f"unexpected answer: POST {TRANSFERS_URL}, status {status}: the reply can't be read "
        f"as a BankTransfer ({reason}); {ANSWER_CLAUSE}; {made(ref_id)}"
    )


def returns_section(method: object) -> str:
    """The text of ``method``'s ``Returns:`` section, on one line."""
    lines = (inspect.getdoc(method) or "").splitlines()
    start = lines.index("Returns:") + 1
    end = next(i for i in range(start, len(lines)) if lines[i] and not lines[i].startswith(" "))
    return " ".join(" ".join(lines[start:end]).split())


@pytest.fixture(autouse=True)
def listing(http: HttpMock) -> None:
    """Every transfer here names the default account, which the listing gives."""
    register_listing(http)


@pytest.mark.parametrize(("reply", "status"), NO_BODY)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_transfer_answered_with_no_body_raises_saying_it_may_have_been_made(
    client: Client, http: HttpMock, name: str, reply: dict[str, Any], status: int
):
    http.post(TRANSFERS_URL, **reply)

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    error = raised.value
    assert str(error) == unreadable(status, "it has no body", sent_ref_id(http))
    assert str(error).endswith(f"{ANSWER_CLAUSE}; {made(sent_ref_id(http))}")
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        TRANSFERS_URL,
        status,
        None,
    )
    the_post(http)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_transfer_answered_with_an_empty_object_raises_saying_it_has_no_id(
    client: Client, http: HttpMock, name: str
):
    http.post(TRANSFERS_URL, status=201, json={})

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert str(raised.value) == unreadable(201, "it has no id", sent_ref_id(http))
    assert raised.value.body == {}
    the_post(http)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
@pytest.mark.parametrize("cls", CLASSES, ids=lambda c: c.__name__)
def test_each_transfer_returns_a_bank_transfer_and_says_so(cls: type, name: str):
    method = getattr(cls, name)

    assert typing.get_type_hints(method)["return"] is BankTransfer
    assert "None" not in returns_section(method)
    assert "with no body" in entries(method)["UnexpectedResponseError"]


@pytest.mark.parametrize("reply", [{"status": 204}, {"status": 200, "body": b""}])
def test_an_unlink_answered_with_no_body_still_returns_none(
    client: Client, http: HttpMock, reply: dict[str, Any]
):
    http.post(unlink_url(RELATIONSHIP_ID), **reply)

    assert client.unlink_bank_account(RELATIONSHIP_ID) is None

    call = only_call(http)
    assert (call.request.method, str(call.request.url)) == ("POST", unlink_url(RELATIONSHIP_ID))
