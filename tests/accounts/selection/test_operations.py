"""The account-selection operations other areas call, run on both drivers.

Each operation runs through the harness client's ``_run``, so on the ``AsyncClient`` run
the awaiting driver runs it.
"""

from decimal import Decimal
from typing import Any

import pytest

from greenrobin_stocks import (
    Account,
    Client,
    DefaultAccountError,
    Portfolio,
    RequestRefusedError,
    UnreadableFieldError,
)
from greenrobin_stocks._accounts._selection import (
    choose_account,
    list_account_entries,
    list_accounts,
    listed_account_entry,
    listed_account_number,
    read_account,
    read_accounts_asked,
    read_portfolio,
    resolve_account,
    resolve_account_number,
)
from tests.accounts.selection.support import (
    ABSENT,
    ACCOUNTS,
    DEFAULT,
    LISTING_REQUEST,
    NUMBERS,
    PAGE_2,
    PAGE_2_REQUEST,
    PORTFOLIOS,
    SECOND,
    THIRD,
    URLS,
    account_request,
    answer_listing,
    default_last,
    edited,
    entries,
    marked,
    page,
    portfolio,
    portfolio_request,
    renumbered,
    sent,
)
from tests.conftest import HttpMock
from tests.request.leak_check import leak_check

pytestmark = pytest.mark.unit

REFUSED = [
    pytest.param("../orders", ValueError, id="path"),
    pytest.param("", ValueError, id="empty"),
    pytest.param(12345, TypeError, id="int"),
]


def default_without(**fields: object) -> list[dict[str, Any]]:
    """The listing with the marked default's ``fields`` edited."""
    first, second, third = entries()
    return [edited(first, **fields), second, third]


# list_accounts


def test_list_accounts_gives_every_account_with_one_request(client: Client, http: HttpMock):
    answer_listing(http, entries())

    accounts = client._run(list_accounts(client._state))

    assert [a.account_number for a in accounts] == list(NUMBERS)
    assert sent(http) == [LISTING_REQUEST]


def test_list_accounts_raises_on_a_failing_page_with_no_list(client: Client, http: HttpMock):
    first, second, _ = entries()
    answer_listing(http, json=page(first, second, link=PAGE_2))
    http.get(PAGE_2, status=500, json={})

    with pytest.raises(RequestRefusedError):
        client._run(list_accounts(client._state))

    assert sent(http) == [LISTING_REQUEST, PAGE_2_REQUEST]


# list_account_entries


def test_list_account_entries_gives_every_page_as_received_building_nothing(
    client: Client, http: HttpMock
):
    first, second, third = entries()
    unreadable = edited(second, cash="abc", is_default="yes")
    answer_listing(http, [first, unreadable], [third])

    listed = client._run(list_account_entries(client._state))

    assert listed == [first, unreadable, third]
    assert sent(http) == [LISTING_REQUEST, PAGE_2_REQUEST]


# read_account


def test_read_account_reads_one_record(client: Client, http: HttpMock):
    http.get(f"{ACCOUNTS}{SECOND}/", json=entries()[1])

    found = client._run(read_account(client._state, SECOND))

    assert isinstance(found, Account)
    assert found.account_number == SECOND
    assert sent(http) == [account_request(SECOND)]


def test_read_account_raises_on_a_404(client: Client, http: HttpMock):
    http.get(f"{ACCOUNTS}{SECOND}/", status=404, json={"detail": "Not found."})

    with pytest.raises(RequestRefusedError) as raised:
        client._run(read_account(client._state, SECOND))

    assert raised.value.status == 404


@pytest.mark.parametrize(("value", "error"), REFUSED)
def test_read_account_refuses_a_bad_number_before_sending(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number"):
        client._run(read_account(client._state, value))

    assert http.calls == []


# resolve_account


def test_resolve_account_without_a_number_is_the_marked_default(client: Client, http: HttpMock):
    answer_listing(http, default_last())

    found = client._run(resolve_account(client._state))

    assert (found.number, found.url) == (DEFAULT, URLS[0])
    assert (found.account.account_number, found.account.url) == (DEFAULT, URLS[0])
    assert sent(http) == [LISTING_REQUEST]


def test_resolve_account_with_a_number_is_that_record(client: Client, http: HttpMock):
    http.get(f"{ACCOUNTS}{SECOND}/", json=entries()[1])

    found = client._run(resolve_account(client._state, SECOND))

    assert (found.number, found.url) == (SECOND, URLS[1])
    assert (found.account.account_number, found.account.url) == (SECOND, URLS[1])
    assert sent(http) == [account_request(SECOND)]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        pytest.param(
            {"account_number": None}, "Account.account_number: expected a string", id="no-number"
        ),
        pytest.param({"url": ABSENT}, "Account.url: expected a string", id="no-url"),
    ],
)
def test_resolve_account_refuses_a_default_without_its_number_or_url(
    client: Client, http: HttpMock, fields: dict[str, object], message: str
):
    answer_listing(http, default_without(**fields))

    with pytest.raises(UnreadableFieldError) as raised:
        client._run(resolve_account(client._state))

    assert str(raised.value) == message
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert sent(http) == [LISTING_REQUEST]


def test_resolve_account_refuses_a_given_record_without_its_url(client: Client, http: HttpMock):
    http.get(f"{ACCOUNTS}{SECOND}/", json=edited(entries()[1], url=None))

    with pytest.raises(UnreadableFieldError, match=r"^Account\.url: expected a string$"):
        client._run(resolve_account(client._state, SECOND))


def test_resolve_account_raises_for_an_undeterminable_default(client: Client, http: HttpMock):
    answer_listing(http, marked(True, True, False))

    with pytest.raises(DefaultAccountError):
        client._run(resolve_account(client._state))

    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(("value", "error"), REFUSED)
def test_resolve_account_refuses_a_bad_number_before_sending(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number"):
        client._run(resolve_account(client._state, value))

    assert http.calls == []


# resolve_account_number


def test_resolve_account_number_without_a_number_is_the_defaults(client: Client, http: HttpMock):
    answer_listing(http, default_last())

    assert client._run(resolve_account_number(client._state)) == DEFAULT
    assert sent(http) == [LISTING_REQUEST]


def test_resolve_account_number_with_a_number_sends_nothing(client: Client, http: HttpMock):
    number = "".join(["9000", "00002"])

    assert client._run(resolve_account_number(client._state, number)) is number
    assert http.calls == []


def test_resolve_account_number_refuses_a_default_without_its_number(
    client: Client, http: HttpMock
):
    answer_listing(http, default_without(account_number=ABSENT, url=None))

    with pytest.raises(UnreadableFieldError) as raised:
        client._run(resolve_account_number(client._state))

    assert str(raised.value) == "Account.account_number: expected a string"


def test_resolve_account_number_reads_past_another_accounts_unreadable_value(
    client: Client, http: HttpMock
):
    first, second, third = entries()
    answer_listing(http, [first, edited(second, cash="abc"), edited(third, created_at="x")])

    assert client._run(resolve_account_number(client._state)) == DEFAULT
    assert sent(http) == [LISTING_REQUEST]


def test_resolve_account_number_needs_no_url(client: Client, http: HttpMock):
    answer_listing(http, default_without(url=None))

    assert client._run(resolve_account_number(client._state)) == DEFAULT


def test_resolve_account_number_raises_for_an_undeterminable_default(
    client: Client, http: HttpMock
):
    answer_listing(http, [])

    with pytest.raises(DefaultAccountError):
        client._run(resolve_account_number(client._state))


@pytest.mark.parametrize(("value", "error"), REFUSED)
def test_resolve_account_number_refuses_a_bad_number(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number"):
        client._run(resolve_account_number(client._state, value))

    assert http.calls == []


# listed_account_number

# A listed number holding letters, for the letter-case cases.
LETTERED = "5QR00002"
UNLISTED = "900000009"


def lettered() -> list[dict[str, Any]]:
    """The listing with the second account renumbered ``LETTERED``."""
    first, second, third = entries()
    return [first, renumbered(second, LETTERED), third]


def test_listed_account_number_without_a_number_is_the_defaults(client: Client, http: HttpMock):
    answer_listing(http, default_last())

    assert client._run(listed_account_number(client._state)) == DEFAULT
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(
    "markers",
    [pytest.param((False, False, False), id="none"), pytest.param((True, True, False), id="two")],
)
def test_listed_account_number_raises_for_an_undeterminable_default(
    client: Client, http: HttpMock, markers: tuple[bool, ...]
):
    answer_listing(http, marked(*markers))

    with pytest.raises(DefaultAccountError):
        client._run(listed_account_number(client._state))

    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(
    "given", [pytest.param(LETTERED, id="as-listed"), pytest.param("5qr00002", id="other-case")]
)
def test_listed_account_number_gives_the_listings_spelling_after_one_listing_read(
    client: Client, http: HttpMock, given: str
):
    answer_listing(http, lettered())

    assert client._run(listed_account_number(client._state, given)) == LETTERED
    assert sent(http) == [LISTING_REQUEST]


def test_listed_account_number_refuses_an_unlisted_number_after_the_listing_read(
    client: Client, http: HttpMock
):
    answer_listing(http, entries())

    with leak_check(UNLISTED, *NUMBERS), pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        client._run(listed_account_number(client._state, UNLISTED))

    assert (
        str(raised.value)
        == "account_number isn't one of the accounts Robinhood lists for this login"
    )
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(
    ("value", "error"),
    [*REFUSED, pytest.param("AB 12", ValueError, id="space")],
)
def test_listed_account_number_refuses_a_malformed_number_before_sending(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be "):
        client._run(listed_account_number(client._state, value))

    assert http.calls == []


def test_listed_account_number_reads_past_another_accounts_unreadable_value(
    client: Client, http: HttpMock
):
    first, second, third = entries()
    answer_listing(http, [first, edited(second, cash="abc", is_default="yes"), third])

    assert client._run(listed_account_number(client._state, THIRD)) == THIRD


def test_listed_account_number_without_a_number_reads_no_other_accounts_number(
    client: Client, http: HttpMock
):
    first, second, third = entries()
    answer_listing(http, [first, edited(second, account_number=5), third])

    assert client._run(listed_account_number(client._state)) == DEFAULT


def test_listed_account_number_without_a_number_builds_no_account(client: Client, http: HttpMock):
    # GIVEN a default holding a value Account can't read; only its number is read
    answer_listing(http, default_without(cash="abc", created_at="yesterday"))

    assert client._run(listed_account_number(client._state)) == DEFAULT


@pytest.mark.parametrize("marker", [False, None, ABSENT], ids=["false", "null", "absent"])
def test_listed_account_number_takes_the_only_listed_account_marked_or_not(
    client: Client, http: HttpMock, marker: object
):
    answer_listing(http, [edited(entries()[1], is_default=marker)])

    assert client._run(listed_account_number(client._state)) == SECOND
    assert sent(http) == [LISTING_REQUEST]


# choose_account without a number: the default's entry, built


@pytest.mark.parametrize("marker", [False, None, ABSENT], ids=["false", "null", "absent"])
def test_choose_account_takes_the_only_listed_account_marked_or_not(
    client: Client, http: HttpMock, marker: object
):
    answer_listing(http, [edited(entries()[1], is_default=marker)])

    found = client._run(choose_account(client._state))

    assert isinstance(found, Account)
    assert found.account_number == SECOND
    assert sent(http) == [LISTING_REQUEST]


def test_choose_account_builds_the_chosen_entry_into_an_account(client: Client, http: HttpMock):
    second, first = entries()[1], edited(entries()[0], cash="12.50")
    answer_listing(http, [second, first])

    chosen = client._run(choose_account(client._state))

    assert isinstance(chosen, Account)
    assert (chosen.account_number, chosen.cash) == (DEFAULT, Decimal("12.50"))


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("cash", "abc", "Account.cash: expected a decimal number"),
        ("created_at", "yesterday", "Account.created_at: expected a timestamp with a time zone"),
    ],
    ids=["decimal", "timestamp"],
)
def test_choose_account_raises_naming_the_chosen_accounts_unreadable_field(
    client: Client, http: HttpMock, field: str, value: str, message: str
):
    answer_listing(http, default_without(**{field: value}))

    with pytest.raises(UnreadableFieldError) as raised:
        client._run(choose_account(client._state))

    assert str(raised.value) == message


# listed_account_entry


def test_listed_account_entry_without_a_number_is_the_defaults_entry_unbuilt(
    client: Client, http: HttpMock
):
    default = default_without(cash="abc")[0]
    answer_listing(http, [*entries()[1:], default])

    assert client._run(listed_account_entry(client._state)) == default
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(
    "markers",
    [pytest.param((False, False, False), id="none"), pytest.param((True, True, False), id="two")],
)
def test_listed_account_entry_raises_for_an_undeterminable_default(
    client: Client, http: HttpMock, markers: tuple[bool, ...]
):
    answer_listing(http, marked(*markers))

    with pytest.raises(DefaultAccountError):
        client._run(listed_account_entry(client._state))

    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(
    "given", [pytest.param(LETTERED, id="as-listed"), pytest.param("5qr00002", id="other-case")]
)
def test_listed_account_entry_with_a_number_is_its_first_listed_entry_unbuilt(
    client: Client, http: HttpMock, given: str
):
    listed = lettered()
    listed[1]["cash"] = "abc"
    answer_listing(http, [*listed, renumbered(entries()[2], LETTERED)])

    assert client._run(listed_account_entry(client._state, given)) == listed[1]
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(
    ("value", "error"),
    [*REFUSED, pytest.param("AB 12", ValueError, id="space")],
)
def test_listed_account_entry_refuses_a_malformed_number_before_sending(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be "):
        client._run(listed_account_entry(client._state, value))

    assert http.calls == []


def test_listed_account_entry_refuses_an_unlisted_number_after_the_listing_read(
    client: Client, http: HttpMock
):
    answer_listing(http, entries())

    with leak_check(UNLISTED, *NUMBERS), pytest.raises(ValueError, match="isn't one of"):
        client._run(listed_account_entry(client._state, UNLISTED))

    assert sent(http) == [LISTING_REQUEST]


# read_accounts_asked


def test_read_accounts_asked_without_a_number_is_the_defaults_alone(client: Client, http: HttpMock):
    answer_listing(http, default_last())

    found = client._run(read_accounts_asked(client._state, None))

    assert found.asked == (DEFAULT,)
    assert found.listed == (SECOND, THIRD, DEFAULT)
    assert sent(http) == [LISTING_REQUEST]


def test_read_accounts_asked_with_one_number_gives_its_listed_spelling(
    client: Client, http: HttpMock
):
    answer_listing(http, lettered())

    found = client._run(read_accounts_asked(client._state, "5qr00002"))

    assert found.asked == (LETTERED,)
    assert sent(http) == [LISTING_REQUEST]


def test_read_accounts_asked_with_a_sequence_keeps_the_order_given_with_one_listing_read(
    client: Client, http: HttpMock
):
    answer_listing(http, lettered())

    found = client._run(read_accounts_asked(client._state, (THIRD, "5qr00002", DEFAULT)))

    assert found.asked == (THIRD, LETTERED, DEFAULT)
    assert found.listed == (DEFAULT, LETTERED, THIRD)
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(
    ("listed", "given", "asked"),
    [
        pytest.param(("ab1", "AB1"), ("ab1", "AB1"), ("ab1", "AB1"), id="both-listed"),
        pytest.param(("ab1",), ("ab1", "AB1"), ("ab1",), id="one-listed"),
        pytest.param(("AB1", "CD2"), ("CD2", "ab1", "cd2"), ("CD2", "AB1"), id="first-kept"),
    ],
)
def test_read_accounts_asked_drops_repeats_after_matching(
    client: Client,
    http: HttpMock,
    listed: tuple[str, ...],
    given: tuple[str, ...],
    asked: tuple[str, ...],
):
    answer_listing(http, [renumbered(entries()[0], number) for number in listed])

    assert client._run(read_accounts_asked(client._state, given)).asked == asked


@pytest.mark.parametrize(
    ("given", "label"),
    [
        pytest.param(UNLISTED, "account_number", id="number"),
        pytest.param((DEFAULT, UNLISTED), "account_number[1]", id="sequence"),
    ],
)
def test_read_accounts_asked_names_an_unlisted_number_by_its_label(
    client: Client, http: HttpMock, given: str | tuple[str, ...], label: str
):
    answer_listing(http, entries())

    with leak_check(UNLISTED, *NUMBERS), pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        client._run(read_accounts_asked(client._state, given))

    assert str(raised.value) == (
        f"{label} isn't one of the accounts Robinhood lists for this login"
    )


def test_read_accounts_asked_without_a_number_builds_and_reads_no_other_entry(
    client: Client, http: HttpMock
):
    first, second, third = entries()
    answer_listing(http, [edited(first, cash="abc"), edited(second, account_number=5), third])

    found = client._run(read_accounts_asked(client._state, None))

    assert found.asked == (DEFAULT,)
    assert found.listed == (DEFAULT, THIRD)


# read_portfolio


def test_read_portfolio_reads_one_record(client: Client, http: HttpMock):
    http.get(f"{PORTFOLIOS}{DEFAULT}/", json=portfolio())

    found = client._run(read_portfolio(client._state, DEFAULT))

    assert isinstance(found, Portfolio)
    assert found.raw == portfolio()
    assert sent(http) == [portfolio_request(DEFAULT)]


@pytest.mark.parametrize(("value", "error"), REFUSED)
def test_read_portfolio_refuses_a_bad_number_before_sending(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number"):
        client._run(read_portfolio(client._state, value))

    assert http.calls == []
