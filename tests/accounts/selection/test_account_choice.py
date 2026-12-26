"""The account-choice operation the holdings and the account summary share, run on both drivers.

It reads the listing once and gives the chosen account, its checked number and the listing's
numbers. Each failure keeps its place: the number's form before any request, then the listing,
the entry chosen, the account built, and last its number checked.
"""

from typing import Any

import pytest

from greenrobin_stocks import Client, DefaultAccountError, UnreadableFieldError
from greenrobin_stocks._accounts._selection import ChosenAccount, read_chosen_account
from tests.accounts.selection.support import (
    DEFAULT,
    LISTING_REQUEST,
    NUMBERS,
    SECOND,
    answer_listing,
    entries,
    marked,
    sent,
)
from tests.conftest import HttpMock
from tests.harness import run_routine
from tests.support import ANSWER_CLAUSE, edited

pytestmark = pytest.mark.unit

UNUSABLE_NUMBER = "Account.account_number: expected a string of ASCII letters and digits"


def chosen(client: Client, account_number: object = None) -> ChosenAccount:
    return run_routine(client, read_chosen_account(client._state, account_number))


def with_default(**fields: object) -> list[dict[str, Any]]:
    """The listing with the marked default's ``fields`` edited."""
    first, second, third = entries()
    return [edited(first, **fields), second, third]


def test_without_a_number_it_is_the_default_with_its_number_and_the_listing_from_one_read(
    client: Client, http: HttpMock
):
    answer_listing(http, entries())

    result = chosen(client)

    assert result.account.account_number == DEFAULT
    assert result.account.raw == entries()[0]
    assert result.number == DEFAULT
    assert result.listed == NUMBERS
    assert sent(http) == [LISTING_REQUEST]


def test_with_a_number_it_is_that_accounts_entry_and_the_whole_listing(
    client: Client, http: HttpMock
):
    answer_listing(http, entries())

    result = chosen(client, SECOND)

    assert result.account.raw == entries()[1]
    assert result.number == SECOND
    assert result.listed == NUMBERS
    assert sent(http) == [LISTING_REQUEST]


def test_another_accounts_unreadable_value_does_not_fail_the_choice(client: Client, http: HttpMock):
    first, second, third = entries()
    answer_listing(http, [first, edited(second, cash="not a number"), third])

    assert chosen(client).number == DEFAULT


@pytest.mark.parametrize(
    ("value", "error"),
    [
        pytest.param(12345, TypeError, id="int"),
        pytest.param("../orders", ValueError, id="path"),
        pytest.param("", ValueError, id="empty"),
    ],
)
def test_a_refused_number_raises_before_any_request(
    client: Client, http: HttpMock, value: object, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must "):
        chosen(client, value)

    assert sent(http) == []


def test_an_unlisted_number_raises_after_the_listing_only(client: Client, http: HttpMock):
    answer_listing(http, entries())

    with pytest.raises(ValueError, match=r"^account_number "):
        chosen(client, "900000099")

    assert sent(http) == [LISTING_REQUEST]


def test_no_single_default_raises_after_the_listing_only(client: Client, http: HttpMock):
    answer_listing(http, marked(False, False, False))

    with pytest.raises(DefaultAccountError):
        chosen(client)

    assert sent(http) == [LISTING_REQUEST]


def test_an_unreadable_value_in_the_chosen_entry_raises_before_its_number_is_checked(
    client: Client, http: HttpMock
):
    # The entry's number is unusable too: the build's refusal comes first.
    answer_listing(http, with_default(cash="not a number", account_number="../orders"))

    with pytest.raises(UnreadableFieldError, match=r"^Account\.cash: "):
        chosen(client)

    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(
    ("number", "message"),
    [
        pytest.param("../orders", UNUSABLE_NUMBER, id="path"),
        pytest.param(None, "Account.account_number: expected a string", id="null"),
    ],
)
def test_a_default_whose_number_is_unusable_raises_after_the_build(
    client: Client, http: HttpMock, number: object, message: str
):
    answer_listing(http, with_default(account_number=number))

    with pytest.raises(UnreadableFieldError) as raised:
        chosen(client)

    assert str(raised.value) == f"{message}; {ANSWER_CLAUSE}"
    assert sent(http) == [LISTING_REQUEST]
