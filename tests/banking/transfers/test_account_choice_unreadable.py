"""A listing entry the account model can't read, met by a transfer's account check.

Only the account ``account_number`` names is read into a model, so another listed account
holding a value its model can't read doesn't stop the transfer; only its ``is_default`` is
read, by the check that the named account is the default, as
``test_account_choice_default`` shows. The named account holding one raises before the POST,
and so does any listed entry that isn't an object or whose ``account_number`` isn't a
string, wherever it is listed: no entry is skipped unread.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client, UnreadableFieldError
from tests.banking.support import watch_logs
from tests.banking.transfers.listing import (
    INDIVIDUAL_NUMBER,
    LISTING_GET,
    ROTH_NUMBER,
    entry_of,
    listing_page,
    register_listing,
    requests_sent,
    transfer_with_account,
)
from tests.banking.transfers.support import (
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS_URL,
    assert_no_banking_record,
    form,
    transfer_reply,
)
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

POST = ("POST", TRANSFERS_URL)

# A field value the account model can't read, with the message it raises.
UNREADABLE = [
    ("buying_power", "abc", "Account.buying_power: expected a decimal number"),
    ("is_default", "yes", "Account.is_default: expected true or false"),
    ("created_at", "x", "Account.created_at: expected a timestamp with a time zone"),
    ("brokerage_account_type", 5, "Account.brokerage_account_type: expected a string"),
]
UNREADABLE_IDS = [field for field, _, _ in UNREADABLE]
# Another account's unreadable ``is_default`` stops the default check, so it is left out here.
OTHER_UNREADABLE = [(f, v) for f, v, _ in UNREADABLE if f != "is_default"]
OTHER_UNREADABLE_IDS = [field for field, _ in OTHER_UNREADABLE]
NUMBER_MESSAGE = "Account.account_number: expected a string"
OBJECT_MESSAGE = "Account: expected a JSON object"


def listing_with(entry: object, *, first: bool) -> dict[str, Any]:
    """The listing with ``entry`` added before or after its three accounts."""
    listing = listing_page()
    results: list[object] = listing["results"]
    results.insert(0 if first else len(results), entry)
    return listing


def listing_where(number: str, field: str, value: object) -> dict[str, Any]:
    """The listing with the account ``number`` names holding ``value`` in ``field``."""
    listing = listing_page()
    (entry,) = (e for e in listing["results"] if e["account_number"] == number)
    entry[field] = value
    return listing


def assert_raised_after_the_listing(
    error: BaseException, message: str, http: HttpMock, caplog: pytest.LogCaptureFixture
) -> None:
    """The model's message, only the listing read, nothing chained or logged."""
    assert error.args == (f"{message}; {ANSWER_CLAUSE}",)
    assert requests_sent(http) == [LISTING_GET]
    assert error.__cause__ is None
    assert error.__context__ is None
    assert_no_banking_record(caplog)


def unreadable(client: Client, name: str) -> UnreadableFieldError:
    """Call the transfer with the individual account's number; return the error it raises."""
    with pytest.raises(UnreadableFieldError) as raised:
        transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)
    return raised.value


@pytest.mark.parametrize(("field", "value"), OTHER_UNREADABLE, ids=OTHER_UNREADABLE_IDS)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_another_account_the_model_cannot_read_does_not_stop_the_transfer(
    client: Client, http: HttpMock, name: str, field: str, value: object
):
    register_listing(http, listing_where(ROTH_NUMBER, field, value))
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)

    assert requests_sent(http) == [LISTING_GET, POST]
    assert form(http.calls[1])["account_id"] == INDIVIDUAL_NUMBER


@pytest.mark.parametrize("number", [None, ""], ids=["null", "empty"])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_another_account_with_no_number_does_not_stop_the_transfer(
    client: Client, http: HttpMock, name: str, number: str | None
):
    register_listing(
        http, listing_with({**entry_of("ira_roth"), "account_number": number}, first=True)
    )
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)

    assert requests_sent(http) == [LISTING_GET, POST]
    assert form(http.calls[1])["account_id"] == INDIVIDUAL_NUMBER


@pytest.mark.parametrize(("field", "value", "message"), UNREADABLE, ids=UNREADABLE_IDS)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_the_named_account_the_model_cannot_read_raises_and_nothing_is_posted(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    field: str,
    value: object,
    message: str,
):
    watch_logs(caplog)
    register_listing(http, listing_where(INDIVIDUAL_NUMBER, field, value))
    http.post(TRANSFERS_URL, json=transfer_reply())

    error = unreadable(client, name)

    assert_raised_after_the_listing(error, message, http, caplog)


# A number that isn't a string, or an entry that isn't an object, raises wherever it is listed


@pytest.mark.parametrize("first", [True, False], ids=["before", "after"])
@pytest.mark.parametrize("number", [920000002, 9.2e8, True, ["920000002"], {"n": 1}], ids=repr)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_listed_number_that_is_not_a_string_raises_and_nothing_is_posted(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    number: object,
    first: bool,
):
    watch_logs(caplog)
    entry = {**entry_of("ira_roth"), "account_number": number}
    register_listing(http, listing_with(entry, first=first))
    http.post(TRANSFERS_URL, json=transfer_reply())

    error = unreadable(client, name)

    assert_raised_after_the_listing(error, NUMBER_MESSAGE, http, caplog)


@pytest.mark.parametrize("first", [True, False], ids=["before", "after"])
@pytest.mark.parametrize("entry", [INDIVIDUAL_NUMBER, 5, None, [entry_of("individual")]], ids=repr)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_listed_entry_that_is_not_an_object_raises_and_nothing_is_posted(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    entry: object,
    first: bool,
):
    watch_logs(caplog)
    register_listing(http, listing_with(entry, first=first))
    http.post(TRANSFERS_URL, json=transfer_reply())

    error = unreadable(client, name)

    assert_raised_after_the_listing(error, OBJECT_MESSAGE, http, caplog)
