"""A deposit or withdrawal whose reply names another account raises once the POST is sent.

The transfer sends the default account's number as ``account_id``. A reply naming another
account, in its ``account_id`` or in the number of its ``account`` URL, raises
``UnexpectedResponseError``: the transfer may have been made, through an account the caller
didn't ask for. The message says so and names no account. A reply naming the account asked for,
in any letter case, or naming none, returns its record as before.
"""

from typing import Any

import pytest

from greenrobin_stocks import BankTransfer, Client, UnexpectedResponseError
from tests.banking.transfers.listing import (
    INDIVIDUAL_NUMBER,
    MIXED_NUMBER,
    OTHER_INDIVIDUAL_NUMBER,
    listing_page,
    register_listing,
    the_post,
)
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


def account_url(number: str) -> str:
    return f"{API}/accounts/{number}/"


def listing_with_default(number: str) -> dict[str, Any]:
    """The listing with its default account numbered ``number``."""
    listing = listing_page()
    (default,) = (entry for entry in listing["results"] if entry["is_default"] is True)
    default["account_number"] = number
    default["url"] = account_url(number)
    return listing


def send(client: Client, http: HttpMock, name: str, reply: dict[str, Any]) -> BankTransfer | None:
    http.post(TRANSFERS_URL, json=reply)
    return transfer(client, name, RELATIONSHIP_URL, "100")


@pytest.mark.parametrize(
    "names",
    [
        pytest.param({"account_id": OTHER_INDIVIDUAL_NUMBER}, id="account-id"),
        pytest.param({"account": account_url(OTHER_INDIVIDUAL_NUMBER)}, id="account-url"),
        pytest.param(
            {
                "account_id": INDIVIDUAL_NUMBER,
                "account": account_url(OTHER_INDIVIDUAL_NUMBER),
            },
            id="url-differs-from-a-matching-id",
        ),
        pytest.param(
            {
                "account_id": OTHER_INDIVIDUAL_NUMBER,
                "account": account_url(INDIVIDUAL_NUMBER),
            },
            id="id-differs-from-a-matching-url",
        ),
    ],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_reply_naming_another_account_raises_saying_the_transfer_may_have_been_made(
    client: Client, http: HttpMock, name: str, names: dict[str, Any]
):
    # GIVEN a reply naming an account other than the default the transfer was sent on
    register_listing(http)
    reply = transfer_reply(**names)

    # WHEN the transfer is sent
    with pytest.raises(UnexpectedResponseError) as raised:
        send(client, http, name, reply)

    # THEN it raises with the reply, says the transfer may have been made, and names no account
    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        TRANSFERS_URL,
        200,
        reply,
    )
    assert str(error) == ANOTHER_ACCOUNT
    assert OTHER_INDIVIDUAL_NUMBER not in str(error)
    assert INDIVIDUAL_NUMBER not in str(error)
    assert error.__cause__ is None
    assert notes(error) == []
    assert form(the_post(http))["account_id"] == INDIVIDUAL_NUMBER


@pytest.mark.parametrize(
    "names",
    [
        pytest.param({"account_id": int(INDIVIDUAL_NUMBER)}, id="numeric-account-id"),
        pytest.param({"account_id": [INDIVIDUAL_NUMBER]}, id="list-account-id"),
        pytest.param({"account_id": True}, id="boolean-account-id"),
        pytest.param({"account": 5}, id="numeric-account"),
        pytest.param({"account": {"url": account_url(INDIVIDUAL_NUMBER)}}, id="object-account"),
    ],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_account_value_that_isnt_a_string_raises_as_another_account(
    client: Client, http: HttpMock, name: str, names: dict[str, Any]
):
    register_listing(http)
    reply = transfer_reply(**names)

    with pytest.raises(UnexpectedResponseError) as raised:
        send(client, http, name, reply)

    assert (raised.value.status, raised.value.body) == (200, reply)
    assert str(raised.value) == ANOTHER_ACCOUNT
    the_post(http)


@pytest.mark.parametrize(
    "names",
    [
        pytest.param({}, id="no-account-keys"),
        pytest.param({"account_id": None, "account": None}, id="null-account-keys"),
        pytest.param(
            {"account_id": INDIVIDUAL_NUMBER, "account": account_url(INDIVIDUAL_NUMBER)},
            id="the-account-asked-for",
        ),
        pytest.param({"account": "synthetic"}, id="account-that-isnt-a-url"),
        pytest.param({"account": f"{API}/user/"}, id="url-that-isnt-an-account-url"),
    ],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_reply_naming_the_account_asked_for_or_none_returns_its_record(
    client: Client, http: HttpMock, name: str, names: dict[str, Any]
):
    register_listing(http)
    reply = transfer_reply(**names)

    record = send(client, http, name, reply)

    assert isinstance(record, BankTransfer)
    assert record.raw == reply
    the_post(http)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_reply_naming_the_account_asked_for_in_another_letter_case_returns_its_record(
    client: Client, http: HttpMock, name: str
):
    # GIVEN a default account whose number holds letters, named in the reply in lower case
    register_listing(http, listing_with_default(MIXED_NUMBER))
    lower = MIXED_NUMBER.lower()
    assert lower != MIXED_NUMBER
    reply = transfer_reply(account_id=lower, account=account_url(lower))

    record = send(client, http, name, reply)

    assert isinstance(record, BankTransfer)
    assert record.raw == reply
    assert form(the_post(http))["account_id"] == MIXED_NUMBER
