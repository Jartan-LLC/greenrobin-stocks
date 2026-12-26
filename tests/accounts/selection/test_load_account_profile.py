"""The account Robinhood marks as the default, or the account asked for.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the exact
requests sent.
"""

import asyncio
from typing import Any, cast

import httpx2
import pytest

from greenrobin_stocks import (
    Account,
    AsyncClient,
    Client,
    DefaultAccountError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.accounts.selection.support import (
    DEFAULT,
    LISTING_REQUEST,
    NUMBERS,
    PAGE_2_REQUEST,
    SECOND,
    THIRD,
    URLS,
    answer_listing,
    default_last,
    entries,
    marked,
    renumbered,
    sent,
)
from tests.conftest import HttpMock
from tests.harness import build_client
from tests.request.leak_check import leak_check
from tests.support import ANSWER_CLAUSE, LETTERED, LETTERED_LOWER, REMOVED, edited

pytestmark = pytest.mark.unit

UNLISTED = "900000009"


def lettered() -> list[dict[str, Any]]:
    """The listing with the second account renumbered ``LETTERED``."""
    first, second, third = entries()
    return [first, renumbered(second, LETTERED), third]


REFUSED_VALUES = [
    pytest.param("", ValueError, id="empty"),
    pytest.param("../orders", ValueError, id="path"),
    pytest.param("AB 12", ValueError, id="space"),
    pytest.param("AB12?x=1", ValueError, id="query"),
    pytest.param(12345, TypeError, id="int"),
]
UNDETERMINABLE = [
    pytest.param(marked(False, False, False), 3, 0, id="none-false"),
    pytest.param(marked(REMOVED, REMOVED, REMOVED), 3, 0, id="none-absent"),
    pytest.param(marked(True, False, True), 3, 2, id="two"),
    pytest.param([], 0, 0, id="empty"),
]


UNREADABLE = [
    pytest.param("cash", "abc", "Account.cash: expected a decimal number", id="decimal"),
    pytest.param(
        "created_at",
        "yesterday",
        "Account.created_at: expected a timestamp with a time zone",
        id="timestamp",
    ),
]


def message(listed: int, count: int) -> str:
    if listed == 0:
        return "no default account: Robinhood lists no account for this login"
    return (
        f"no single default account: Robinhood listed {listed} account(s) and marked {count} "
        "as the default; pass account_number to choose one"
    )


# The marked default, wherever it is listed


def test_the_marked_default_listed_first_is_returned(client: Client, http: HttpMock):
    answer_listing(http, entries())

    account = client.load_account_profile()

    assert isinstance(account, Account)
    assert (account.account_number, account.url) == (DEFAULT, URLS[0])
    assert account.is_default is True
    assert sent(http) == [LISTING_REQUEST]


def test_the_marked_default_listed_last_is_returned(client: Client, http: HttpMock):
    answer_listing(http, default_last())

    account = client.load_account_profile()

    assert (account.account_number, account.url) == (DEFAULT, URLS[0])
    assert sent(http) == [LISTING_REQUEST]


def test_the_marked_default_last_on_the_second_page_is_returned(client: Client, http: HttpMock):
    first, second, third = entries()
    answer_listing(http, [second], [third, first])

    account = client.load_account_profile()

    assert account.account_number == DEFAULT
    assert sent(http) == [LISTING_REQUEST, PAGE_2_REQUEST]


# None, two or no account marked


@pytest.mark.parametrize(("listed", "count_listed", "count_marked"), UNDETERMINABLE)
def test_no_single_marked_account_raises_with_the_counts_and_sends_nothing_more(
    client: Client,
    http: HttpMock,
    listed: list[dict[str, Any]],
    count_listed: int,
    count_marked: int,
):
    answer_listing(http, listed)

    with pytest.raises(DefaultAccountError) as raised:
        client.load_account_profile()

    assert (raised.value.listed, raised.value.marked) == (count_listed, count_marked)
    assert str(raised.value) == message(count_listed, count_marked)
    assert raised.value.args == (message(count_listed, count_marked),)
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize("marker", [False, None, REMOVED], ids=["false", "null", "absent"])
def test_the_only_listed_account_is_the_default_marked_or_not(
    client: Client, http: HttpMock, marker: object
):
    answer_listing(http, [edited(entries()[2], is_default=marker)])

    account = client.load_account_profile()

    assert (account.account_number, account.url) == (THIRD, URLS[2])
    assert sent(http) == [LISTING_REQUEST]


# One account's value its model can't read


@pytest.mark.parametrize(("field", "value", "_"), UNREADABLE)
def test_another_accounts_unreadable_value_doesnt_stop_the_default(
    client: Client, http: HttpMock, field: str, value: str, _: str
):
    first, second, third = entries()
    answer_listing(http, [edited(second, **{field: value}), third, first])

    account = client.load_account_profile()

    assert (account.account_number, account.url) == (DEFAULT, URLS[0])
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(("field", "value", "expected"), UNREADABLE)
def test_the_defaults_unreadable_value_raises_naming_the_field(
    client: Client, http: HttpMock, field: str, value: str, expected: str
):
    first, second, third = entries()
    answer_listing(http, [second, edited(first, **{field: value}), third])

    with pytest.raises(UnreadableFieldError) as raised:
        client.load_account_profile()

    assert str(raised.value) == f"{expected}; {ANSWER_CLAUSE}"


def test_several_marked_with_one_unreadable_raises_the_count_not_the_value(
    client: Client, http: HttpMock
):
    first, second, third = marked(True, True, False)
    answer_listing(http, [edited(second, cash="abc"), first, third])

    with pytest.raises(DefaultAccountError) as raised:
        client.load_account_profile()

    assert (raised.value.listed, raised.value.marked) == (3, 2)
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize("index", [0, 2], ids=["default", "other"])
@pytest.mark.parametrize("marker", ["true", 1], ids=["string", "number"])
def test_an_is_default_that_isnt_a_boolean_raises_on_any_account(
    client: Client, http: HttpMock, index: int, marker: object
):
    listed = entries()
    edited(listed[index], is_default=marker)
    answer_listing(http, listed)

    with pytest.raises(UnreadableFieldError) as raised:
        client.load_account_profile()

    assert str(raised.value) == f"Account.is_default: expected true or false; {ANSWER_CLAUSE}"
    assert sent(http) == [LISTING_REQUEST]


def test_a_listing_entry_that_isnt_an_object_raises(client: Client, http: HttpMock):
    listed: list[Any] = [*entries(), "account"]
    answer_listing(http, listed)

    with pytest.raises(UnreadableFieldError) as raised:
        client.load_account_profile()

    assert str(raised.value) == f"Account: expected a JSON object; {ANSWER_CLAUSE}"


# Neither the message nor any record carries a listed number or URL


@pytest.mark.parametrize(
    "listed",
    [
        pytest.param(marked(False, False, False), id="none"),
        pytest.param(marked(True, False, True), id="two"),
    ],
)
def test_the_undeterminable_default_leaks_no_number_or_url(
    client: Client, http: HttpMock, listed: list[dict[str, Any]]
):
    answer_listing(http, listed)

    with pytest.raises(DefaultAccountError), leak_check(*NUMBERS, *URLS) as check:
        client.load_account_profile()

    assert check.records


# The account asked for


@pytest.mark.parametrize("given", [LETTERED, LETTERED_LOWER], ids=["as-listed", "other-case"])
def test_a_given_number_is_its_listed_entry_read_from_the_listing(
    client: Client, http: HttpMock, given: str
):
    listed = lettered()
    answer_listing(http, listed)

    account = client.load_account_profile(account_number=given)

    assert account.account_number == LETTERED
    assert account.raw == listed[1]
    assert sent(http) == [LISTING_REQUEST]


def test_a_given_number_reads_past_another_accounts_unreadable_marker(
    client: Client, http: HttpMock
):
    first, second, third = entries()
    answer_listing(http, [edited(first, is_default="yes"), second, third])

    assert client.load_account_profile(account_number=SECOND).account_number == SECOND


def test_an_unlisted_number_raises_value_error_naming_neither_number(
    client: Client, http: HttpMock
):
    answer_listing(http, entries())

    with leak_check(UNLISTED, *NUMBERS), pytest.raises(ValueError) as raised:  # noqa: PT011 -- the message is compared whole
        client.load_account_profile(account_number=UNLISTED)

    assert str(raised.value) == (
        "account_number isn't one of the accounts Robinhood lists for this login"
    )
    assert sent(http) == [LISTING_REQUEST]


def test_a_given_numbers_unreadable_entry_raises_naming_the_field(client: Client, http: HttpMock):
    first, second, third = entries()
    answer_listing(http, [first, edited(second, cash="abc"), third])

    with pytest.raises(UnreadableFieldError) as raised:
        client.load_account_profile(account_number=SECOND)

    assert str(raised.value) == f"Account.cash: expected a decimal number; {ANSWER_CLAUSE}"


def test_a_malformed_listing_page_raises_with_nothing_else_sent(client: Client, http: HttpMock):
    answer_listing(http, json={"results": "not a list"})

    with pytest.raises(UnexpectedResponseError):
        client.load_account_profile(account_number=SECOND)

    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(("value", "error"), REFUSED_VALUES)
def test_a_refused_number_raises_naming_the_argument_and_sends_nothing(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be ") as raised:
        client.load_account_profile(account_number=value)

    if value:
        assert str(value) not in str(raised.value)
    assert http.calls == []


# Keyword-only


def test_the_number_is_keyword_only(client: Client, http: HttpMock):
    with pytest.raises(TypeError, match="positional"):
        client.load_account_profile(DEFAULT)  # pyright: ignore[reportCallIssue]

    assert http.calls == []


# Nothing remembered


def test_each_call_reads_the_listing_again_and_follows_a_moved_marker(
    client: Client, http: HttpMock
):
    answer_listing(http, entries())
    answer_listing(http, marked(False, True, False))

    first = client.load_account_profile()
    second = client.load_account_profile()

    assert (first.account_number, second.account_number) == (DEFAULT, SECOND)
    assert sent(http) == [LISTING_REQUEST, LISTING_REQUEST]


def two_mocks() -> tuple[HttpMock, HttpMock]:
    """Two mocks, each listing the accounts with a different one marked."""
    one, two = HttpMock(), HttpMock()
    answer_listing(one, entries())
    answer_listing(two, marked(False, False, True))
    return one, two


def test_two_clients_each_get_the_default_their_own_listing_marks(
    harness_clients: tuple[type[Client], type[AsyncClient]],
):
    mocks = two_mocks()
    sync_cls, _ = harness_clients
    clients = [build_client(sync_cls, handler=mock.handle) for mock in mocks]

    try:
        numbers = [c.load_account_profile().account_number for c in clients]
    finally:
        for c in clients:
            cast("httpx2.Client", c._state.http).close()

    assert numbers == [DEFAULT, THIRD]
    assert [sent(mock) for mock in mocks] == [[LISTING_REQUEST], [LISTING_REQUEST]]


def test_two_async_clients_each_get_the_default_their_own_listing_marks(
    harness_clients: tuple[type[Client], type[AsyncClient]],
):
    mocks = two_mocks()
    _, async_cls = harness_clients

    async def both() -> list[str | None]:
        clients = [build_client(async_cls, handler=mock.handle) for mock in mocks]
        try:
            return [(await c.load_account_profile()).account_number for c in clients]
        finally:
            for c in clients:
                await cast("httpx2.AsyncClient", c._state.http).aclose()

    assert asyncio.run(both()) == [DEFAULT, THIRD]
    assert [sent(mock) for mock in mocks] == [[LISTING_REQUEST], [LISTING_REQUEST]]
