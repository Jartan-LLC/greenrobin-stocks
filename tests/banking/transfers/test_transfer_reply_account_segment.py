"""A deposit or withdrawal whose reply's account URL segment fails the rule raises once sent.

The reply's ``account`` URL segment is read as sent: ``92000000%31`` isn't read as
``920000001``, and ``123;x`` isn't an account number. A URL shaped as an account URL whose
segment isn't the account asked for fails as one naming another account does: the transfer may
have been made, so the caller must look before trying again. A string that isn't an account URL
still names no account and returns, as before.
"""

from typing import Any

import pytest

from greenrobin_stocks import BankTransfer, Client, UnexpectedResponseError
from tests.banking.transfers.listing import INDIVIDUAL_NUMBER, register_listing, the_post
from tests.banking.transfers.support import (
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS_URL,
    form,
    notes,
    transfer,
    transfer_reply,
)
from tests.conftest import API, HttpMock

pytestmark = pytest.mark.unit

MAY_HAVE_BEEN_MADE = "the transfer may have been made: read the bank transfers before trying again"
ANOTHER_ACCOUNT = (
    f"Unexpected answer: POST {TRANSFERS_URL}, status 200: the reply can't be read as a "
    f"BankTransfer (it names an account other than the one asked for); {MAY_HAVE_BEEN_MADE}"
)


def encoded_last(number: str) -> str:
    """``number`` with its last character percent-encoded: the same number once decoded."""
    return f"{number[:-1]}%{ord(number[-1]):02X}"


def send(client: Client, http: HttpMock, name: str, reply: dict[str, Any]) -> BankTransfer | None:
    register_listing(http)
    http.post(TRANSFERS_URL, json=reply)
    return transfer(client, name, RELATIONSHIP_URL, "100")


@pytest.mark.parametrize(
    "segment",
    [
        pytest.param(encoded_last(INDIVIDUAL_NUMBER), id="percent-encoded-asked-number"),
        pytest.param(f"{INDIVIDUAL_NUMBER};x", id="semicolon"),
    ],
)
@pytest.mark.parametrize("with_id", [False, True], ids=["url-only", "with-matching-id"])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_reply_whose_account_segment_fails_the_rule_raises_saying_the_transfer_may_have_been_made(
    client: Client, http: HttpMock, name: str, with_id: bool, segment: str
):
    # GIVEN a reply whose account URL holds the asked account's number in a form that fails the rule
    names: dict[str, Any] = {"account": f"{API}/accounts/{segment}/"}
    if with_id:
        names["account_id"] = INDIVIDUAL_NUMBER
    reply = transfer_reply(**names)

    # WHEN the transfer is sent
    with pytest.raises(UnexpectedResponseError) as raised:
        send(client, http, name, reply)

    # THEN it raises as a reply naming another account, after the one POST
    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        TRANSFERS_URL,
        200,
        reply,
    )
    assert str(error) == ANOTHER_ACCOUNT
    assert INDIVIDUAL_NUMBER not in str(error)
    assert notes(error) == []
    assert form(the_post(http))["account_id"] == INDIVIDUAL_NUMBER


@pytest.mark.parametrize(
    "account",
    [
        pytest.param(f"{API}/accounts/{INDIVIDUAL_NUMBER}/", id="the-account-asked-for"),
        pytest.param("synthetic", id="account-that-isnt-a-url"),
        pytest.param(f"{API}/accounts/", id="the-listing-url"),
    ],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_reply_naming_the_asked_account_or_no_account_url_returns_its_record(
    client: Client, http: HttpMock, name: str, account: str
):
    reply = transfer_reply(account=account)

    record = send(client, http, name, reply)

    assert isinstance(record, BankTransfer)
    assert record.raw == reply
    the_post(http)
