"""A transfer sends to the default account it names, after reading the listing.

With the default individual account's number it reads the listing first, then sends one POST
holding the four fields and ``account_id``, the number in the listing's spelling. Without one
it sends the default's number, as ``test_account_choice_default`` shows, and a number naming
another account is refused, as ``test_account_choice_refusals`` shows. Nothing is
remembered between calls. Every request is answered by the suite mock, which fails any
unmocked one.
"""

from decimal import Decimal

import pytest

from greenrobin_stocks import BankTransfer, Client
from tests.banking.transfers.listing import (
    INDIVIDUAL_NUMBER,
    LISTING_GET,
    LISTING_PAGE_2,
    LISTING_PAGE_2_GET,
    MIXED_NUMBER,
    NOT_DEFAULT_MESSAGE,
    OTHER_INDIVIDUAL_NUMBER,
    entry_of,
    listing_page,
    page,
    register_listing,
    requests_sent,
    transfer_with_account,
    with_other_individual,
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
    # Unmarked, so the listing still marks a single default.
    listing["results"].append({**entry_of("individual"), "is_default": False})
    register_listing(http, listing)
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)

    assert requests_sent(http) == [LISTING_GET, POST]
    assert form(http.calls[1])["account_id"] == INDIVIDUAL_NUMBER


# Nothing remembered between calls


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
def test_a_refused_other_account_then_a_transfer_without_one_reads_the_listing_again(
    client: Client, http: HttpMock, name: str
):
    register_listing(http, with_other_individual(listing_page()))
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        transfer_with_account(client, name, RELATIONSHIP_URL, "100", OTHER_INDIVIDUAL_NUMBER)
    transfer(client, name, RELATIONSHIP_URL, "100")

    assert raised.value.args == (NOT_DEFAULT_MESSAGE,)
    assert requests_sent(http) == [LISTING_GET, LISTING_GET, POST]
    assert form(http.calls[2])["account_id"] == INDIVIDUAL_NUMBER


# A number in another letter case


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_number_given_in_another_letter_case_is_sent_in_the_listings_spelling(
    client: Client, http: HttpMock, name: str
):
    register_listing(http, page({**entry_of("individual"), "account_number": MIXED_NUMBER}))
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer_with_account(client, name, RELATIONSHIP_URL, "100", MIXED_NUMBER.lower())

    assert requests_sent(http) == [LISTING_GET, POST]
    assert form(http.calls[1])["account_id"] == MIXED_NUMBER


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_ira_listed_in_another_letter_case_is_refused(client: Client, http: HttpMock, name: str):
    register_listing(http, page({**entry_of("ira_roth"), "account_number": MIXED_NUMBER}))
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(ValueError, match=r"^account_number names a retirement account \(IRA\): "):
        transfer_with_account(client, name, RELATIONSHIP_URL, "100", MIXED_NUMBER.lower())

    assert requests_sent(http) == [LISTING_GET]
