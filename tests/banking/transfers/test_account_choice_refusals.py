"""An account number refused before the transfer is sent.

A number that isn't ASCII letters and digits is refused before any request. A number the
listing types as an IRA, leaves untyped or doesn't hold, one that matches two listed
spellings only when letter case is ignored, or one that names a listed account other than
the default, is refused after the listing's read, before the POST. On a listing with no single
default, each of those but the last still raises ``ValueError``, before ``DefaultAccountError``.
Every refusal names ``account_number`` and its rule, never the value, logs nothing of the slot's
own and chains nothing.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import Client, DefaultAccountError, LoginRequiredError
from tests.banking.support import assert_refused_quietly, watch_logs
from tests.banking.transfers.listing import (
    CASE_MESSAGE,
    DEFAULT_NOTE,
    INDIVIDUAL_NUMBER,
    IRA_MESSAGE,
    LISTING_GET,
    MIXED_NUMBER,
    NOT_DEFAULT_MESSAGE,
    OTHER_INDIVIDUAL_NUMBER,
    ROTH_NUMBER,
    TRADITIONAL_NUMBER,
    UNLISTED_MESSAGE,
    UNLISTED_NUMBER,
    UNTYPED_MESSAGE,
    entry_of,
    listing_page,
    marking,
    page,
    register_listing,
    requests_sent,
    transfer_with_account,
    untyped_listing,
    with_other_individual,
)
from tests.banking.transfers.support import (
    RELATIONSHIP_ID,
    RELATIONSHIP_URL,
    TRANSFER_NAMES,
    TRANSFERS_URL,
    assert_no_banking_record,
    notes,
    places_message,
    relationship_message,
    transfer_reply,
    zero_message,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

REFUSED_STRINGS = ["", "12-34", "ab cd", "12/34", "1234\n", "١٢٣"]
REFUSED_TYPES = [(123, "int"), (True, "bool"), (b"123", "bytes")]
VALUE_MESSAGE = "account_number must be one or more ASCII letters and digits"
TYPE_MESSAGE = "account_number must be a string of ASCII letters and digits, not {}"
# Past account_id's 64-character schema limit, so it can't be a listed account's.
LONG_NUMBER = "A1" * 32 + "B"


def assert_refused_after_the_listing(
    error: BaseException, http: HttpMock, caplog: pytest.LogCaptureFixture
) -> None:
    """Only the listing was read, nothing was POSTed, nothing chained or logged."""
    assert requests_sent(http) == [LISTING_GET]
    assert error.__cause__ is None
    assert error.__context__ is None
    assert_no_banking_record(caplog)


def refused(client: Client, name: str, number: str) -> ValueError:
    """Call the transfer with ``number``; return the ValueError it raises."""
    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the caller checks the message whole
        transfer_with_account(client, name, RELATIONSHIP_URL, "100", number)
    return raised.value


@pytest.mark.parametrize("value", REFUSED_STRINGS, ids=repr)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_number_that_is_not_ascii_letters_and_digits_is_refused_before_any_request(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str, value: str
):
    watch_logs(caplog)

    error = refused(client, name, value)

    assert error.args == (VALUE_MESSAGE,)
    assert_refused_quietly(error, http, caplog)


@pytest.mark.parametrize(("value", "type_name"), REFUSED_TYPES, ids=repr)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_number_that_is_not_a_str_is_refused_with_type_error(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    value: object,
    type_name: str,
):
    watch_logs(caplog)

    with pytest.raises(TypeError) as raised:
        transfer_with_account(client, name, RELATIONSHIP_URL, "100", value)

    assert raised.value.args == (TYPE_MESSAGE.format(type_name),)
    assert_refused_quietly(raised.value, http, caplog)


# The relationship, then the amount, then the number


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_refused_relationship_is_reported_before_a_refused_number(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    watch_logs(caplog)

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        transfer_with_account(client, name, RELATIONSHIP_ID, "100", "12-34")

    assert raised.value.args == (relationship_message(RELATIONSHIP_ID),)
    assert_refused_quietly(raised.value, http, caplog)


@pytest.mark.parametrize(
    ("amount", "message"),
    [("-5", zero_message("-5")), ("10.005", places_message("10.005"))],
    ids=["zero", "places"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_refused_amount_is_reported_before_a_refused_number(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    amount: str,
    message: str,
):
    watch_logs(caplog)

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        transfer_with_account(client, name, RELATIONSHIP_URL, amount, 123)

    assert raised.value.args == (message,)
    assert_refused_quietly(raised.value, http, caplog)


@pytest.mark.parametrize("number", [ROTH_NUMBER, TRADITIONAL_NUMBER], ids=["roth", "traditional"])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_ira_number_is_refused_after_the_listing_and_nothing_is_posted(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str, number: str
):
    watch_logs(caplog)
    register_listing(http)
    http.post(TRANSFERS_URL, json=transfer_reply())

    error = refused(client, name, number)

    assert error.args == (IRA_MESSAGE,)
    assert number not in str(error)
    assert_refused_after_the_listing(error, http, caplog)


@pytest.mark.parametrize("how", ["absent", "null", "empty"])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_account_with_no_type_is_refused_after_the_listing(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str, how: str
):
    watch_logs(caplog)
    register_listing(http, untyped_listing(how))
    http.post(TRANSFERS_URL, json=transfer_reply())

    error = refused(client, name, INDIVIDUAL_NUMBER)

    assert error.args == (UNTYPED_MESSAGE,)
    assert_refused_after_the_listing(error, http, caplog)


@pytest.mark.parametrize(
    ("number", "listing"),
    [
        (UNLISTED_NUMBER, None),
        (LONG_NUMBER, None),
        (INDIVIDUAL_NUMBER, page()),
    ],
    ids=["unlisted", "65-characters", "empty-listing"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_number_the_listing_does_not_hold_is_refused_after_the_listing(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    number: str,
    listing: dict[str, Any] | None,
):
    watch_logs(caplog)
    register_listing(http, listing)
    http.post(TRANSFERS_URL, json=transfer_reply())

    error = refused(client, name, number)

    assert error.args == (UNLISTED_MESSAGE,)
    assert number not in str(error)
    assert_refused_after_the_listing(error, http, caplog)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_number_matching_two_listed_spellings_only_ignoring_case_is_refused_after_the_listing(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    watch_logs(caplog)
    upper = {**entry_of("individual"), "account_number": "5RX00001"}
    lower = {**entry_of("individual"), "account_number": "5rx00001", "is_default": False}
    register_listing(http, page(upper, lower))
    http.post(TRANSFERS_URL, json=transfer_reply())

    error = refused(client, name, "5Rx00001")

    assert error.args == (CASE_MESSAGE,)
    assert "rx00001" not in str(error).lower()
    assert_refused_after_the_listing(error, http, caplog)


def test_the_long_number_is_65_ascii_letters_and_digits():
    assert (len(LONG_NUMBER), LONG_NUMBER.isascii(), LONG_NUMBER.isalnum()) == (65, True, True)


@pytest.mark.parametrize(
    ("second_type", "message"),
    [("ira_roth", IRA_MESSAGE), (None, UNTYPED_MESSAGE)],
    ids=["ira", "untyped"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_number_listed_twice_is_refused_when_either_listing_is_not_individual(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    second_type: str | None,
    message: str,
):
    watch_logs(caplog)
    listing = listing_page()
    listing["results"].append({**entry_of("individual"), "brokerage_account_type": second_type})
    register_listing(http, listing)
    http.post(TRANSFERS_URL, json=transfer_reply())

    error = refused(client, name, INDIVIDUAL_NUMBER)

    assert error.args == (message,)
    assert_refused_after_the_listing(error, http, caplog)


# Only the default account can be named


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_listed_account_other_than_the_default_is_refused_after_the_listing(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    watch_logs(caplog)
    register_listing(http, with_other_individual(listing_page()))
    http.post(TRANSFERS_URL, json=transfer_reply())

    error = refused(client, name, OTHER_INDIVIDUAL_NUMBER)

    assert error.args == (NOT_DEFAULT_MESSAGE,)
    assert OTHER_INDIVIDUAL_NUMBER not in str(error)
    assert_refused_after_the_listing(error, http, caplog)


@pytest.mark.parametrize(
    ("listing", "marked"),
    [(marking(), 0), (marking(True, True), 2)],
    ids=["none-marked", "two-marked"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_given_number_raises_default_account_error_when_the_listing_marks_no_single_default(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    listing: dict[str, Any],
    marked: int,
):
    watch_logs(caplog)
    register_listing(http, listing)
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(DefaultAccountError) as raised:
        transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)

    assert (raised.value.listed, raised.value.marked) == (3, marked)
    assert notes(raised.value) == [DEFAULT_NOTE]
    assert_refused_after_the_listing(raised.value, http, caplog)


def untype_the_individual(listing: dict[str, Any]) -> None:
    """Leave the individual entry with no type."""
    (entry,) = (e for e in listing["results"] if e["account_number"] == INDIVIDUAL_NUMBER)
    entry["brokerage_account_type"] = None


def add_two_spellings(listing: dict[str, Any]) -> None:
    """Add two unmarked individual entries whose numbers differ only in letter case."""
    listing["results"] += [
        {**entry_of("individual"), "account_number": "5RX00001", "is_default": False},
        {**entry_of("individual"), "account_number": "5rx00001", "is_default": False},
    ]


@pytest.mark.parametrize(
    ("number", "change", "message"),
    [
        (UNLISTED_NUMBER, None, UNLISTED_MESSAGE),
        (ROTH_NUMBER, None, IRA_MESSAGE),
        (INDIVIDUAL_NUMBER, untype_the_individual, UNTYPED_MESSAGE),
        ("5Rx00001", add_two_spellings, CASE_MESSAGE),
    ],
    ids=["unlisted", "ira", "untyped", "letter-case"],
)
@pytest.mark.parametrize("marks", [(), (True, True)], ids=["none-marked", "two-marked"])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_number_refused_against_the_listing_raises_value_error_before_no_single_default(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    marks: tuple[bool, ...],
    number: str,
    change: Callable[[dict[str, Any]], None] | None,
    message: str,
):
    watch_logs(caplog)
    listing = marking(*marks)
    if change is not None:
        change(listing)
    register_listing(http, listing)
    http.post(TRANSFERS_URL, json=transfer_reply())

    error = refused(client, name, number)

    assert error.args == (message,)
    assert_refused_after_the_listing(error, http, caplog)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_another_account_named_in_another_letter_case_is_refused(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    watch_logs(caplog)
    other = {**entry_of("individual"), "account_number": MIXED_NUMBER, "is_default": False}
    register_listing(http, page(entry_of("individual"), other))
    http.post(TRANSFERS_URL, json=transfer_reply())

    error = refused(client, name, MIXED_NUMBER.lower())

    assert error.args == (NOT_DEFAULT_MESSAGE,)
    assert_refused_after_the_listing(error, http, caplog)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_transfer_with_an_account_on_a_client_not_logged_in_sends_nothing(
    logged_out_client: Client, http: HttpMock, name: str
):
    with pytest.raises(LoginRequiredError, match=name):
        transfer_with_account(logged_out_client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)

    assert http.calls == []
