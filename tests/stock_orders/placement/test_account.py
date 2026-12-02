"""The account each order goes to, on the selection's operations.

The listing is the copied one with its marked default listed last, so a placement that took
the first account listed would send the wrong account's URL. A given number is matched
against the listing in its copied order, where it is neither the first account nor the
default.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._accounts._selection.operations import ACCOUNTS_URL, LISTING_PARAMS
from tests.accounts.selection.support import renumbered
from tests.conftest import HttpMock, posts
from tests.stock_orders.placement.support import (
    CALLS,
    DEFAULT_URL,
    LISTING_REQUEST,
    PLACEMENT_REQUESTS,
    SECOND,
    SECOND_URL,
    Call,
    answer_listing,
    answer_placement,
    call_ids,
    default_last,
    entries,
    marked,
    posted,
    requests,
)

pytestmark = pytest.mark.unit

ALL_CALLS = pytest.mark.parametrize("call", CALLS, ids=call_ids)

UNLISTED = "900000009"
# A listed number holding letters, for the letter-case cases.
LETTERED = "5QR00002"
LETTERED_LOWER = "5qr00002"


def lettered() -> list[dict[str, Any]]:
    """The copied listing with its second account renumbered ``LETTERED``."""
    first, second, third = entries()
    return [first, renumbered(second, LETTERED), third]


def place(client: Client, call: Call, **keywords: Any) -> object:
    name, arguments, defaults = call
    return getattr(client, name)(*arguments, **defaults, **keywords)


@ALL_CALLS
def test_with_no_number_the_order_goes_to_the_marked_default_listed_last(
    client: Client, http: HttpMock, call: Call
):
    answer_placement(http)

    place(client, call)

    assert posted(http)["account"] == DEFAULT_URL
    assert requests(http) == PLACEMENT_REQUESTS


@ALL_CALLS
def test_with_a_number_the_order_goes_to_that_account_read_from_the_listing(
    client: Client, http: HttpMock, call: Call
):
    answer_placement(http, entries())

    place(client, call, account_number=SECOND)

    assert posted(http)["account"] == SECOND_URL
    assert requests(http) == PLACEMENT_REQUESTS


@ALL_CALLS
def test_a_number_in_another_letter_case_goes_to_the_listed_account(
    client: Client, http: HttpMock, call: Call
):
    answer_placement(http, lettered())

    place(client, call, account_number=LETTERED_LOWER)

    assert posted(http)["account"] == f"{ACCOUNTS_URL}{LETTERED}/"
    assert requests(http) == PLACEMENT_REQUESTS


@ALL_CALLS
@pytest.mark.parametrize(
    "markers", [(False, False, False), (True, True, False)], ids=["none", "two"]
)
def test_no_single_marked_default_raises_after_the_listing_alone(
    client: Client, http: HttpMock, call: Call, markers: tuple[bool, ...]
):
    answer_listing(http, marked(*markers))

    with pytest.raises(DefaultAccountError):
        place(client, call)

    assert requests(http) == [LISTING_REQUEST]
    assert posts(http) == []


def two_spellings() -> list[dict[str, Any]]:
    """The copied listing renumbered so its first two numbers differ only in letter case."""
    numbers = ["5QR00001", "5qr00001", "5QR00003"]
    return [renumbered(entry, number) for entry, number in zip(entries(), numbers, strict=True)]


def with_field(listed: list[dict[str, Any]], index: int, **fields: object) -> list[dict[str, Any]]:
    """``listed`` with its entry at ``index`` holding ``fields``."""
    return [{**entry, **fields} if at == index else entry for at, entry in enumerate(listed)]


# Each case: the listing, the number given, and what the case pins.
Case = tuple[list[dict[str, Any]], str | None, str]

UNSETTLED_NUMBERS = [
    pytest.param(
        (
            entries(),
            UNLISTED,
            "account_number isn't one of the accounts Robinhood lists for this login",
        ),
        id="unlisted",
    ),
    pytest.param(
        (
            two_spellings(),
            "5Qr00001",
            "account_number matches more than one listed account when letter case is ignored",
        ),
        id="two-spellings",
    ),
]


@ALL_CALLS
@pytest.mark.parametrize("case", UNSETTLED_NUMBERS)
def test_a_number_the_listing_does_not_settle_raises_value_error_after_the_listing_alone(
    client: Client, http: HttpMock, call: Call, case: Case
):
    listed, given, message = case
    answer_placement(http, listed)

    with pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        place(client, call, account_number=given)

    assert str(raised.value) == message
    assert requests(http) == [LISTING_REQUEST]
    assert posts(http) == []


# Per path, only the listing values that path reads can fail it: is_default without a number,
# every entry's account_number with one.

READ_BY_THE_PATH = [
    pytest.param(
        (
            with_field(entries(), 0, is_default="yes"),
            None,
            "Account.is_default: expected true or false",
        ),
        id="no-number-unreadable-marker",
    ),
    pytest.param(
        (
            with_field(entries(), 2, account_number=900000003),
            SECOND,
            "Account.account_number: expected a string",
        ),
        id="number-unreadable-number",
    ),
]
NOT_READ_BY_THE_PATH = [
    pytest.param(
        (with_field(entries(), 2, is_default="yes"), SECOND, SECOND_URL),
        id="number-unreadable-marker",
    ),
    pytest.param(
        (with_field(default_last(), 0, account_number=900000002), None, DEFAULT_URL),
        id="no-number-unreadable-number",
    ),
]


@ALL_CALLS
@pytest.mark.parametrize("case", READ_BY_THE_PATH)
def test_a_listing_value_its_path_reads_raises_after_the_listing_alone(
    client: Client, http: HttpMock, call: Call, case: Case
):
    listed, given, message = case
    answer_placement(http, listed)

    with pytest.raises(UnreadableFieldError) as raised:
        place(client, call, account_number=given)

    assert str(raised.value) == message
    assert requests(http) == [LISTING_REQUEST]
    assert posts(http) == []


@ALL_CALLS
@pytest.mark.parametrize("case", NOT_READ_BY_THE_PATH)
def test_a_listing_value_its_path_does_not_read_places_the_order(
    client: Client, http: HttpMock, call: Call, case: Case
):
    listed, given, account = case
    answer_placement(http, listed)

    place(client, call, account_number=given)

    assert posted(http)["account"] == account
    assert requests(http) == PLACEMENT_REQUESTS


@ALL_CALLS
@pytest.mark.parametrize("given", [None, SECOND], ids=["no-number", "number"])
def test_a_malformed_listing_page_raises_after_the_listing_alone(
    client: Client, http: HttpMock, call: Call, given: str | None
):
    http.get(ACCOUNTS_URL, query=LISTING_PARAMS, json={"results": "not a list"})

    with pytest.raises(UnexpectedResponseError):
        place(client, call, account_number=given)

    assert requests(http) == [LISTING_REQUEST]
    assert posts(http) == []


@ALL_CALLS
@pytest.mark.parametrize(
    ("number", "error"),
    [("", ValueError), ("../orders", ValueError), (12345, TypeError)],
    ids=["empty", "path", "int"],
)
def test_a_malformed_number_is_refused_naming_it_without_the_value_and_sends_nothing(
    client: Client, http: HttpMock, call: Call, number: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number") as raised:
        place(client, call, account_number=number)

    assert "../orders" not in str(raised.value)
    assert "12345" not in str(raised.value)
    assert http.calls == []
