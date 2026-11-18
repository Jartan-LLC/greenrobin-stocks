"""A transfer sends to the account it names, after reading the listing (ST-005 AC-005-1b, 3).

Without ``account_number`` a transfer sends exactly Scope 1's one POST. With a listed
individual account's number it reads the listing first, then sends one POST holding Scope
1's four fields and ``account_id``, the number unchanged. Nothing is remembered between
calls. Every request is answered by the suite mock, which fails any unmocked one.
"""

from decimal import Decimal

import pytest

from greenrobin_stocks import BankTransfer, Client
from tests.banking.transfers.listing import (
    INDIVIDUAL_NUMBER,
    LISTING_GET,
    LISTING_PAGE_2,
    LISTING_PAGE_2_GET,
    entry_of,
    listing_page,
    page,
    register_listing,
    requests_sent,
    transfer_with_account,
)
from tests.banking.transfers.support import (
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS,
    TRANSFERS_URL,
    form,
    transfer,
    transfer_reply,
)
from tests.conftest import UUID, HttpMock

pytestmark = pytest.mark.unit

POST = ("POST", TRANSFERS_URL)
FOUR_KEYS = ["ach_relationship", "amount", "direction", "ref_id"]


# AC-005-1b: without account_number, Scope 1's request exactly


@pytest.mark.parametrize("given", [False, True], ids=["omitted", "none"])
@pytest.mark.parametrize(("name", "direction"), TRANSFERS)
def test_a_transfer_without_an_account_sends_only_the_four_field_post(
    client: Client, http: HttpMock, name: str, direction: str, given: bool
):
    http.post(TRANSFERS_URL, json=transfer_reply())

    if given:
        transfer_with_account(client, name, RELATIONSHIP_URL, "100", None)
    else:
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert requests_sent(http) == [POST]
    body = form(http.calls[0])
    assert sorted(body) == FOUR_KEYS
    assert "account_id" not in body
    assert (body["amount"], body["direction"]) == ("100", direction)


# AC-005-3, D-4: the listed individual account, sent as account_id


@pytest.mark.parametrize(("name", "direction"), TRANSFERS)
def test_a_listed_individual_account_is_sent_as_account_id_after_the_listing(
    client: Client, http: HttpMock, name: str, direction: str
):
    register_listing(http)
    reply = transfer_reply()
    http.post(TRANSFERS_URL, json=reply)

    result = transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)

    assert requests_sent(http) == [LISTING_GET, POST]
    post = http.calls[1]
    assert post.request.url.query == b""
    assert INDIVIDUAL_NUMBER not in str(post.request.url)
    assert post.request.headers["Content-Type"] == "application/x-www-form-urlencoded"
    body = form(post)
    assert sorted(body) == sorted([*FOUR_KEYS, "account_id"])
    assert body["account_id"] == INDIVIDUAL_NUMBER
    assert "account_number" not in body
    assert body["amount"] == "100"
    assert body["direction"] == direction
    assert body["ach_relationship"] == RELATIONSHIP_URL
    assert UUID.match(body["ref_id"])
    assert isinstance(result, BankTransfer)
    assert (result.id, result.state, result.amount) == ("TRANSFER1", "pending", Decimal("100.00"))
    assert result.raw == reply


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_individual_account_on_the_listings_second_page_is_found(
    client: Client, http: HttpMock, name: str
):
    first = page(entry_of("ira_roth"), entry_of("ira_traditional"), next_url=LISTING_PAGE_2)
    register_listing(http, first)
    http.get(LISTING_PAGE_2, json=page(entry_of("individual")))
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)

    assert requests_sent(http) == [LISTING_GET, LISTING_PAGE_2_GET, POST]
    assert form(http.calls[2])["account_id"] == INDIVIDUAL_NUMBER


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_individual_account_listed_twice_is_sent_once(client: Client, http: HttpMock, name: str):
    listing = listing_page()
    listing["results"].append(entry_of("individual"))
    register_listing(http, listing)
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)

    assert requests_sent(http) == [LISTING_GET, POST]
    assert form(http.calls[1])["account_id"] == INDIVIDUAL_NUMBER


# AD-3: nothing remembered between calls


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_each_transfer_with_an_account_reads_the_listing_again(
    client: Client, http: HttpMock, name: str
):
    register_listing(http)
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)
    transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)

    assert requests_sent(http) == [LISTING_GET, POST, LISTING_GET, POST]
    assert [form(http.calls[i])["account_id"] for i in (1, 3)] == [INDIVIDUAL_NUMBER] * 2


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_transfer_without_an_account_after_one_with_sends_only_its_post(
    client: Client, http: HttpMock, name: str
):
    register_listing(http)
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)
    transfer(client, name, RELATIONSHIP_URL, "100")

    assert requests_sent(http) == [LISTING_GET, POST, POST]
    assert sorted(form(http.calls[2])) == FOUR_KEYS
