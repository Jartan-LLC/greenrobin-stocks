"""A transfer without ``account_number`` moves money for the default account, named.

The call reads the listing, takes the default's entry (the only listed account, or the one
marked), checks its type as it checks a given account's, and sends its number as
``account_id``. A default that is an IRA or untyped is refused naming the default, not an
argument the caller didn't pass. No default, a malformed listing page or an entry the
default's choice can't read raises after the listing, and nothing is POSTed.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.banking.support import watch_logs
from tests.banking.transfers.listing import (
    DEFAULT_IRA_MESSAGE,
    DEFAULT_NOTE,
    DEFAULT_UNTYPED_MESSAGE,
    INDIVIDUAL_NUMBER,
    IRA_MESSAGE,
    LISTING_GET,
    NOT_DEFAULT_MESSAGE,
    OTHER_INDIVIDUAL_NUMBER,
    ROTH_NUMBER,
    default_listing,
    entry_of,
    listing_page,
    marking,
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
    assert_no_banking_record,
    form,
    notes,
    transfer,
    transfer_reply,
)
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE

pytestmark = pytest.mark.unit

POST = ("POST", TRANSFERS_URL)


def without_account(client: Client, name: str, given: bool) -> object:
    """Call the transfer ``name`` with ``account_number=None``, or with it omitted."""
    if given:
        return transfer_with_account(client, name, RELATIONSHIP_URL, "100", None)
    return transfer(client, name, RELATIONSHIP_URL, "100")


def assert_raised_after_the_listing(
    error: BaseException, http: HttpMock, caplog: pytest.LogCaptureFixture
) -> None:
    """Only the listing was read, nothing was POSTed, nothing chained or logged."""
    assert requests_sent(http) == [LISTING_GET]
    assert error.__cause__ is None
    assert error.__context__ is None
    assert_no_banking_record(caplog)


# The default is sent


@pytest.mark.parametrize("given", [False, True], ids=["omitted", "none"])
@pytest.mark.parametrize(("name", "direction"), TRANSFERS)
def test_a_transfer_without_an_account_sends_the_default_as_account_id_after_the_listing(
    client: Client, http: HttpMock, name: str, direction: str, given: bool
):
    register_listing(http)
    http.post(TRANSFERS_URL, json=transfer_reply())

    without_account(client, name, given)

    assert requests_sent(http) == [LISTING_GET, POST]
    body = form(http.calls[1])
    assert sorted(body) == ["account_id", "ach_relationship", "amount", "direction", "ref_id"]
    assert body["account_id"] == INDIVIDUAL_NUMBER
    assert (body["amount"], body["direction"]) == ("100", direction)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_the_marked_account_is_sent_not_the_first_listed(client: Client, http: HttpMock, name: str):
    unmarked = {
        **entry_of("individual"),
        "account_number": OTHER_INDIVIDUAL_NUMBER,
        "is_default": False,
    }
    register_listing(http, page(unmarked, entry_of("ira_roth"), entry_of("individual")))
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer(client, name, RELATIONSHIP_URL, "100")

    assert requests_sent(http) == [LISTING_GET, POST]
    assert form(http.calls[1])["account_id"] == INDIVIDUAL_NUMBER


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_the_marked_default_is_sent_when_given_though_not_listed_first(
    client: Client, http: HttpMock, name: str
):
    marked = {**entry_of("individual"), "account_number": OTHER_INDIVIDUAL_NUMBER}
    unmarked = {**entry_of("individual"), "is_default": False}
    register_listing(http, page(unmarked, entry_of("ira_roth"), marked))
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer_with_account(client, name, RELATIONSHIP_URL, "100", OTHER_INDIVIDUAL_NUMBER)

    assert requests_sent(http) == [LISTING_GET, POST]
    assert form(http.calls[1])["account_id"] == OTHER_INDIVIDUAL_NUMBER


@pytest.mark.parametrize("number", [None, INDIVIDUAL_NUMBER], ids=["default", "given"])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_the_only_listed_account_is_sent_though_it_is_not_marked(
    client: Client, http: HttpMock, name: str, number: str | None
):
    register_listing(http, page({**entry_of("individual"), "is_default": False}))
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer_with_account(client, name, RELATIONSHIP_URL, "100", number)

    assert requests_sent(http) == [LISTING_GET, POST]
    assert form(http.calls[1])["account_id"] == INDIVIDUAL_NUMBER


# An IRA or untyped default is refused, naming the default


@pytest.mark.parametrize("account_type", ["ira_roth", "ira_traditional"])
@pytest.mark.parametrize("given", [False, True], ids=["omitted", "none"])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_ira_default_is_refused_naming_the_default_and_nothing_is_posted(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    given: bool,
    account_type: str,
):
    watch_logs(caplog)
    register_listing(http, default_listing(account_type))
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        without_account(client, name, given)

    assert raised.value.args == (DEFAULT_IRA_MESSAGE,)
    assert "account_number names" not in str(raised.value)
    assert INDIVIDUAL_NUMBER not in str(raised.value)
    assert_raised_after_the_listing(raised.value, http, caplog)


@pytest.mark.parametrize("how", ["absent", "null", "empty"])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_default_with_no_type_is_refused_naming_the_default_and_nothing_is_posted(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str, how: str
):
    watch_logs(caplog)
    register_listing(http, default_listing(None, how))
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert raised.value.args == (DEFAULT_UNTYPED_MESSAGE,)
    assert "account_number names" not in str(raised.value)
    assert_raised_after_the_listing(raised.value, http, caplog)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_transfer_naming_another_account_than_an_ira_default_is_refused(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    watch_logs(caplog)
    register_listing(http, with_other_individual(default_listing("ira_roth")))
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        transfer_with_account(client, name, RELATIONSHIP_URL, "100", OTHER_INDIVIDUAL_NUMBER)

    assert raised.value.args == (NOT_DEFAULT_MESSAGE,)
    assert_raised_after_the_listing(raised.value, http, caplog)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_an_ira_default_given_by_number_is_refused_as_an_ira(
    client: Client, http: HttpMock, caplog: pytest.LogCaptureFixture, name: str
):
    watch_logs(caplog)
    register_listing(http, default_listing("ira_roth"))
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is checked whole
        transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)

    assert raised.value.args == (IRA_MESSAGE,)
    assert_raised_after_the_listing(raised.value, http, caplog)


# No single default


@pytest.mark.parametrize(
    ("listing", "listed", "marked"),
    [(page(), 0, 0), (marking(), 3, 0), (marking(True, True), 3, 2)],
    ids=["empty", "none-marked", "two-marked"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_listing_with_no_single_default_raises_and_nothing_is_posted(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    listing: dict[str, Any],
    listed: int,
    marked: int,
):
    watch_logs(caplog)
    register_listing(http, listing)
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(DefaultAccountError) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert (raised.value.listed, raised.value.marked) == (listed, marked)
    assert notes(raised.value) == [DEFAULT_NOTE]
    assert_raised_after_the_listing(raised.value, http, caplog)


# A malformed listing page, with or without a number


@pytest.mark.parametrize(
    "reply",
    [[entry_of("individual")], {"next": None}, {"next": None, "results": "synthetic"}],
    ids=["list", "no-results", "results-not-a-list"],
)
@pytest.mark.parametrize("number", [None, INDIVIDUAL_NUMBER], ids=["default", "given"])
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_listing_page_that_is_not_a_page_of_results_raises_and_nothing_is_posted(
    client: Client, http: HttpMock, name: str, number: str | None, reply: object
):
    register_listing(http, json=reply)
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(UnexpectedResponseError) as raised:
        transfer_with_account(client, name, RELATIONSHIP_URL, "100", number)

    assert (raised.value.method, raised.value.body) == ("GET", reply)
    assert requests_sent(http) == [LISTING_GET]


# What the default's choice reads, and what it doesn't


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("buying_power", "abc", "Account.buying_power: expected a decimal number"),
        ("account_number", None, "Account.account_number: expected a string"),
        (
            "account_number",
            "92-0000001",
            "Account.account_number: expected a string of ASCII letters and digits",
        ),
    ],
    ids=["unreadable-value", "no-number", "malformed-number"],
)
@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_a_default_whose_entry_cannot_be_used_raises_and_nothing_is_posted(  # noqa: PLR0913, PLR0917 -- pytest fixtures
    client: Client,
    http: HttpMock,
    caplog: pytest.LogCaptureFixture,
    name: str,
    field: str,
    value: object,
    message: str,
):
    watch_logs(caplog)
    listing = listing_page()
    (entry,) = (e for e in listing["results"] if e["is_default"] is True)
    entry[field] = value
    register_listing(http, listing)
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(UnreadableFieldError) as raised:
        transfer(client, name, RELATIONSHIP_URL, "100")

    assert raised.value.args == (f"{message}; {ANSWER_CLAUSE}",)
    assert_raised_after_the_listing(raised.value, http, caplog)


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_another_entrys_unreadable_marker_raises_with_or_without_a_number(
    client: Client, http: HttpMock, name: str
):
    listing = listing_page()
    (entry,) = (e for e in listing["results"] if e["account_number"] == ROTH_NUMBER)
    entry["is_default"] = "yes"
    register_listing(http, listing)
    http.post(TRANSFERS_URL, json=transfer_reply())

    with pytest.raises(UnreadableFieldError) as without:
        transfer(client, name, RELATIONSHIP_URL, "100")
    with pytest.raises(UnreadableFieldError) as given:
        transfer_with_account(client, name, RELATIONSHIP_URL, "100", INDIVIDUAL_NUMBER)

    message = (f"Account.is_default: expected true or false; {ANSWER_CLAUSE}",)
    assert (without.value.args, given.value.args) == (message, message)
    assert requests_sent(http) == [LISTING_GET, LISTING_GET]


@pytest.mark.parametrize("name", TRANSFER_NAMES)
def test_another_entrys_number_that_is_not_a_string_does_not_stop_the_default(
    client: Client, http: HttpMock, name: str
):
    listing = listing_page()
    listing["results"].append({**entry_of("ira_roth"), "account_number": 920000005})
    register_listing(http, listing)
    http.post(TRANSFERS_URL, json=transfer_reply())

    transfer(client, name, RELATIONSHIP_URL, "100")

    assert requests_sent(http) == [LISTING_GET, POST]
    assert form(http.calls[1])["account_id"] == INDIVIDUAL_NUMBER
