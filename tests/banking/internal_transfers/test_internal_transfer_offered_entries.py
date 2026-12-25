"""Only the transfer-accounts entries holding an asked number can stop a transfer between accounts.

An entry that isn't an object, or whose ``account_number`` isn't a string, can't hold an asked
number, so it is skipped, as the account listing skips such an entry: an unrelated external bank or
card listed that way never stops a transfer. An entry holding an asked number is still read
strictly, and its refusal's ``body`` is the page as received, a skipped entry included. A side
whose only entry has no string number isn't offered.
"""

import json
from typing import Any

import pytest

from greenrobin_stocks import Client, InternalTransfer, UnexpectedResponseError
from tests.banking.internal_transfers.support import (
    ALL_FIVE,
    FROM,
    FROM_ACCOUNT_ID,
    FROM_NUMBER,
    LISTING_GET,
    OFFERED_DETAIL,
    OFFERED_GET,
    PRE_CREATE_URL,
    SIDES,
    TO_ACCOUNT_ID,
    TO_NUMBER,
    TRANSFER_ACCOUNTS_URL,
    not_offered_message,
    offered,
    offered_page,
    register,
    requests_sent,
    transfer,
)
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

UNREADABLE = [
    pytest.param(None, id="null"),
    pytest.param("entry", id="string"),
    pytest.param({"account_number": None, "account_id": "tra-9", "type": "rhs"}, id="null-number"),
    pytest.param({"account_id": "tra-9", "type": "rhs"}, id="absent-number"),
    pytest.param(
        {"account_number": 930000005, "account_id": "tra-9", "type": "rhs"}, id="numeric-number"
    ),
]


def number_on(side: str) -> str:
    return FROM_NUMBER if side == FROM else TO_NUMBER


def other_side(side: str) -> dict[str, Any]:
    """The usual entry of the side that isn't ``side``."""
    if side == FROM:
        return offered(TO_NUMBER, TO_ACCOUNT_ID)
    return offered(FROM_NUMBER, FROM_ACCOUNT_ID)


@pytest.mark.parametrize("unreadable", UNREADABLE)
def test_an_unrelated_entry_without_a_string_number_is_skipped_and_the_transfer_completes(
    client: Client, http: HttpMock, unreadable: object
):
    # GIVEN both sides' readable entries, after one entry holding no string number
    page = offered_page(offered(FROM_NUMBER, FROM_ACCOUNT_ID), offered(TO_NUMBER, TO_ACCOUNT_ID))
    page["results"].insert(0, unreadable)
    register(http, transfer_accounts=page)

    # WHEN the transfer is sent
    record = transfer(client, "1")

    # THEN it completes with each side's own account id, sending each POST once
    assert isinstance(record, InternalTransfer)
    assert requests_sent(http) == ALL_FIVE
    (pre_create,) = (call for call in http.calls if str(call.request.url) == PRE_CREATE_URL)
    body = json.loads(pre_create.request.content)
    assert (body["source"]["id"], body["sink"]["id"]) == (FROM_ACCOUNT_ID, TO_ACCOUNT_ID)


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize(
    ("account_id", "kind"),
    [("", "rhs"), (None, "rhs"), (7, "rhs"), ("tra-9", None), ("tra-9", 3)],
    ids=["empty-id", "null-id", "numeric-id", "null-type", "numeric-type"],
)
def test_a_matched_entry_still_refuses_with_the_whole_page_a_skipped_entry_included(
    client: Client, http: HttpMock, side: str, account_id: object, kind: object
):
    # GIVEN a skipped entry beside a matched entry whose type or account id can't be used
    page = offered_page(other_side(side), offered(number_on(side), account_id, kind))
    page["results"].insert(0, None)
    register(http, transfer_accounts=page)

    # WHEN the transfer is sent
    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, "1")

    # THEN it raises with the page as received, after the two reads only
    error = raised.value
    assert (error.method, error.url, error.status) == ("GET", TRANSFER_ACCOUNTS_URL, None)
    assert error.body == page["results"]
    assert str(error) == (
        f"unexpected answer: GET {TRANSFER_ACCOUNTS_URL}: {OFFERED_DETAIL}; {ANSWER_CLAUSE}"
    )
    assert requests_sent(http) == [LISTING_GET, OFFERED_GET]


@pytest.mark.parametrize("side", SIDES)
def test_a_side_whose_only_entry_has_a_null_number_isnt_offered(
    client: Client, http: HttpMock, side: str
):
    # GIVEN the side's only entry, with a null number, beside the other side's readable entry
    page = offered_page(
        other_side(side), {"account_number": None, "account_id": "tra-9", "type": "rhs"}
    )
    register(http, transfer_accounts=page)

    # WHEN the transfer is sent
    with pytest.raises(ValueError, match=f"^{not_offered_message(side)}$"):
        transfer(client, "1")

    # THEN only the two reads were sent
    assert requests_sent(http) == [LISTING_GET, OFFERED_GET]
