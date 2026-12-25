"""A reply's account value names the account sent only when both are ASCII, letter case ignored.

Account numbers and transfer-account ids are matched by ASCII letter case only, as the account
listing matches a number. Full Unicode case folding would let a value that isn't ASCII, such as
``ß`` (folded to ``ss``) or the Kelvin sign U+212A (folded to ``k``), pass for the account sent;
such a value counts as another account instead, and so does any value against a sent id that
isn't ASCII. A deposit, a withdrawal or a transfer between accounts whose reply names one raises
after its one POST, saying the transfer may have been made.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client, UnexpectedResponseError
from greenrobin_stocks._banking._bank_records import names_another_account
from tests.banking.internal_transfers import support as internal
from tests.banking.transfers.listing import listing_page, register_listing, the_post
from tests.banking.transfers.support import (
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS_URL,
    another_account,
    form,
    made,
    sent_ref_id,
    transfer,
    transfer_reply,
)
from tests.conftest import API, HttpMock
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

KELVIN = "\N{KELVIN SIGN}"


@pytest.mark.parametrize(
    ("value", "sent"),
    [
        pytest.param("5RXß", "5RXSS", id="sharp-s-against-ss"),
        pytest.param(f"{KELVIN}1", "K1", id="kelvin-sign-against-k"),
        pytest.param("k1", f"{KELVIN}1", id="sent-id-not-ascii"),
        pytest.param(f"{KELVIN}1", f"{KELVIN}1", id="both-equal-not-ascii"),
    ],
)
def test_a_value_or_sent_id_that_isnt_ascii_counts_as_another_account(value: str, sent: str):
    # The cases a full Unicode fold would match, so the rule, not the fold, decides them.
    assert value.casefold() == sent.casefold()

    assert names_another_account(value, sent) is True


def test_an_ascii_value_differing_only_in_letter_case_names_the_account_sent():
    assert names_another_account("5rx00001", "5RX00001") is False


# A transfer-account id holding the letters full folding reaches from a character that isn't ASCII.
FOLDABLE_ID = "tra-kss-0000000001"
FOLDS = [
    pytest.param(f"tra-{KELVIN}ss-0000000001", id="kelvin-sign"),
    pytest.param("tra-kß-0000000001", id="sharp-s"),
]
INTERNAL_ANOTHER_ACCOUNT = (
    f"unexpected answer: POST {internal.CREATE_URL}, status 200: the reply can't be read as an "
    f"InternalTransfer (it names an account other than the one asked for); {internal.MAY_HAVE}; "
    f"{ANSWER_CLAUSE}"
)


@pytest.mark.parametrize("fold", FOLDS)
@pytest.mark.parametrize("side", ["source", "sink"])
def test_a_create_reply_naming_a_non_ascii_fold_of_the_sent_id_raises_after_one_create(
    client: Client, http: HttpMock, side: str, fold: str
):
    # GIVEN the side's transfer account offered with an ASCII id, and a create reply naming a
    # string that isn't ASCII but folds to it
    source_id = FOLDABLE_ID if side == "source" else internal.FROM_ACCOUNT_ID
    sink_id = FOLDABLE_ID if side == "sink" else internal.TO_ACCOUNT_ID
    assert fold.casefold() == FOLDABLE_ID
    page = internal.offered_page(
        internal.offered(internal.FROM_NUMBER, source_id),
        internal.offered(internal.TO_NUMBER, sink_id),
    )
    names = {"source": {"id": source_id, "type": "rhs"}, "sink": {"id": sink_id, "type": "rhs"}}
    names[side]["id"] = fold
    reply = internal.create_reply(**names)
    internal.register(http, transfer_accounts=page, create=reply)

    # WHEN the transfer is sent
    with pytest.raises(UnexpectedResponseError) as raised:
        internal.transfer(client, "1")

    # THEN it raises with the reply, saying the transfer may have been made, after one create
    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        internal.CREATE_URL,
        200,
        reply,
    )
    assert str(error) == INTERNAL_ANOTHER_ACCOUNT
    assert internal.requests_sent(http) == internal.ALL_FIVE


# A default account number holding the letters full folding reaches from a character that isn't
# ASCII: synthetic, of the listed numbers' form.
FOLDABLE_NUMBER = "5KSS0001"
NUMBER_FOLDS = [
    pytest.param(f"5{KELVIN}SS0001", id="kelvin-sign"),
    pytest.param("5Kß0001", id="sharp-s"),
]


def listing_with_default(number: str) -> dict[str, Any]:
    """The listing with its default account numbered ``number``."""
    listing = listing_page()
    (default,) = (entry for entry in listing["results"] if entry["is_default"] is True)
    default["account_number"] = number
    default["url"] = f"{API}/accounts/{number}/"
    return listing


@pytest.mark.parametrize("fold", NUMBER_FOLDS)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_bank_transfer_reply_naming_a_non_ascii_fold_of_the_sent_number_raises_after_one_post(
    client: Client, http: HttpMock, name: str, fold: str
):
    # GIVEN a default account whose number holds letters, and a reply whose account_id isn't
    # ASCII but folds to it
    assert fold.casefold() == FOLDABLE_NUMBER.casefold()
    register_listing(http, listing_with_default(FOLDABLE_NUMBER))
    reply = transfer_reply(account_id=fold)
    http.post(TRANSFERS_URL, json=reply)

    # WHEN the transfer is sent
    with pytest.raises(UnexpectedResponseError) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    # THEN it raises with the reply and the transfer outcome, after the listing and one POST
    error = raised.value
    assert (error.method, error.url, error.status, error.body) == (
        "POST",
        TRANSFERS_URL,
        200,
        reply,
    )
    assert str(error) == another_account(sent_ref_id(http))
    assert str(error).endswith(f"{made(sent_ref_id(http))}; {ANSWER_CLAUSE}")
    assert form(the_post(http))["account_id"] == FOLDABLE_NUMBER
