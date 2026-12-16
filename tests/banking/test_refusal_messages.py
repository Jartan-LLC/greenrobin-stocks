"""The IRA and untyped refusals of every transfer come from one helper, worded once.

``_bank_records.refusal_messages`` gives both texts for an argument's name. A bank deposit or
withdrawal naming an IRA by ``account_number`` takes the internal transfer's wording
("names a retirement account (IRA)") and raises after the listing read only; the internal
transfer's texts stay as they were. The IRA wording is written once under ``_banking``, so
the two money paths can't drift apart.
"""

from pathlib import Path

import pytest

from greenrobin_stocks import Client
from greenrobin_stocks._banking import _bank_records
from greenrobin_stocks._banking._bank_records import refusal_messages
from greenrobin_stocks._banking._transfers import routines
from tests.banking.internal_transfers.support import FROM, TO, ira_message, untyped_message
from tests.banking.transfers.listing import (
    IRA_MESSAGE,
    LISTING_GET,
    ROTH_NUMBER,
    TRADITIONAL_NUMBER,
    UNTYPED_MESSAGE,
    register_listing,
    requests_sent,
    transfer_with_account,
)
from tests.banking.transfers.support import RELATIONSHIP_URL, TRANSFER_NAMES, TRANSFERS_URL
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

BANKING = Path(_bank_records.__file__).parent
# The wording both money paths refuse an IRA with, written out so a test pins its text.
IRA_WORDING = "names a retirement account (IRA)"


@pytest.mark.parametrize("ira", [ROTH_NUMBER, TRADITIONAL_NUMBER], ids=["roth", "traditional"])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_bank_transfer_naming_an_ira_raises_the_retirement_wording_after_the_listing_only(
    client: Client, http: HttpMock, name: str, ira: str
):
    # GIVEN the listing holding two IRAs, and a transfer POST that must not be reached
    register_listing(http)
    http.post(TRANSFERS_URL, json={})

    # WHEN a deposit or withdrawal names one of them
    with pytest.raises(ValueError, match=r"^account_number names a retirement account") as raised:
        transfer_with_account(client, name, RELATIONSHIP_URL, "100", ira)

    # THEN it raises the internal transfer's wording for account_number, after the listing only
    assert raised.value.args == (IRA_MESSAGE,)
    assert requests_sent(http) == [LISTING_GET]


def test_the_helper_words_the_refusals_for_the_argument_it_is_given():
    assert refusal_messages("account_number") == (IRA_MESSAGE, UNTYPED_MESSAGE)


@pytest.mark.parametrize("side", [FROM, TO])
def test_the_internal_transfers_refusal_texts_are_unchanged(side: str):
    assert refusal_messages(side) == (ira_message(side), untyped_message(side))


def test_the_bank_transfers_messages_are_the_helpers_output():
    assert refusal_messages("account_number") == (routines.IRA_MESSAGE, routines.UNTYPED_MESSAGE)


def test_the_ira_wording_is_written_once_under_banking_in_the_shared_records():
    found = {
        path.relative_to(BANKING).as_posix(): path.read_text(encoding="utf-8").count(IRA_WORDING)
        for path in BANKING.rglob("*.py")
    }

    assert {path: count for path, count in found.items() if count} == {"_bank_records.py": 1}
