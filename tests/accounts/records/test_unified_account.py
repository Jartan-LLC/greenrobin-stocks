"""One account's unified record from bonfire, by the default rule or a given number.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the exact
requests sent, in order.
"""

from typing import Any

import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    UnexpectedResponseError,
    UnifiedAccount,
    UnreadableFieldError,
)
from tests.accounts.records.support import (
    FIRST,
    LISTING_REQUEST,
    NUMBERS,
    SECOND,
    UNIFIED,
    accounts,
    answer_listing,
    default_last,
    get,
    lettered,
    marked,
    sent,
    unified_items,
)
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE, LETTERED, LETTERED_LOWER, edited

pytestmark = pytest.mark.unit

UNIFIED_REQUEST = get(UNIFIED)

REFUSED = [
    pytest.param("", ValueError, id="empty"),
    pytest.param("../orders", ValueError, id="path"),
    pytest.param("AB 12", ValueError, id="space"),
    pytest.param(12345, TypeError, id="int"),
]


def answer(http: HttpMock, body: object) -> None:
    http.get(UNIFIED, json=body)


def assert_names_no_account(error: BaseException) -> None:
    for number in (*NUMBERS, LETTERED, LETTERED_LOWER):
        assert number not in str(error), number


# The item returned


@pytest.mark.parametrize(
    "listing",
    [pytest.param(accounts, id="default-first"), pytest.param(default_last, id="default-last")],
)
def test_the_default_accounts_item_is_returned_after_the_listing(
    client: Client, http: HttpMock, listing: Any
):
    answer_listing(http, listing())
    answer(http, {"results": unified_items()})

    account = client.load_unified_account()

    assert isinstance(account, UnifiedAccount)
    assert account.account_number == FIRST
    assert account.raw == unified_items()[0]
    assert sent(http) == [LISTING_REQUEST, UNIFIED_REQUEST]


def test_a_named_accounts_item_is_returned(client: Client, http: HttpMock):
    answer_listing(http, accounts())
    answer(http, {"results": unified_items()})

    account = client.load_unified_account(account_number=SECOND)

    assert account.account_number == SECOND
    assert account.raw == unified_items()[1]
    assert sent(http) == [LISTING_REQUEST, UNIFIED_REQUEST]


@pytest.mark.parametrize(
    "given", [LETTERED, LETTERED_LOWER], ids=["given-as-listed", "given-other"]
)
@pytest.mark.parametrize(
    "spelled", [LETTERED, LETTERED_LOWER], ids=["item-as-listed", "item-other"]
)
def test_a_lettered_number_matches_its_item_ignoring_letter_case(
    client: Client, http: HttpMock, given: str, spelled: str
):
    first, second = unified_items()
    answer_listing(http, lettered())
    answer(http, {"results": [first, edited(second, account_number=spelled)]})

    account = client.load_unified_account(account_number=given)

    assert account.account_number == spelled
    assert sent(http) == [LISTING_REQUEST, UNIFIED_REQUEST]


# The account is checked before the bonfire request


def test_an_unlisted_number_raises_value_error_with_no_bonfire_request(
    client: Client, http: HttpMock
):
    answer_listing(http, accounts())

    with pytest.raises(ValueError, match=r"^account_number isn't one of the accounts") as raised:
        client.load_unified_account(account_number="900000009")

    assert "900000009" not in str(raised.value)
    assert sent(http) == [LISTING_REQUEST]


@pytest.mark.parametrize(("value", "error"), REFUSED)
def test_a_refused_number_raises_and_sends_nothing(
    client: Client, http: HttpMock, value: Any, error: type[Exception]
):
    with pytest.raises(error, match=r"^account_number must be "):
        client.load_unified_account(account_number=value)

    assert http.calls == []


@pytest.mark.parametrize(
    "markers",
    [pytest.param((False, False, False), id="none"), pytest.param((True, True, False), id="two")],
)
def test_no_single_default_raises_with_no_bonfire_request(
    client: Client, http: HttpMock, markers: tuple[bool, ...]
):
    answer_listing(http, marked(*markers))

    with pytest.raises(DefaultAccountError):
        client.load_unified_account()

    assert sent(http) == [LISTING_REQUEST]


# An answer that gives no one item for the account


def other_accounts_only() -> dict[str, Any]:
    return {"results": [unified_items()[1]]}


def the_default_twice() -> dict[str, Any]:
    first, second = unified_items()
    return {"results": [first, second, unified_items()[0]]}


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        pytest.param(
            other_accounts_only, "the answer holds no item for the account asked for", id="none"
        ),
        pytest.param(
            the_default_twice, "the answer holds several items for the account asked for", id="two"
        ),
        pytest.param(
            {"results": []}, "the answer holds no item for the account asked for", id="empty"
        ),
        pytest.param({}, "the answer isn't an object holding a results list", id="no-results"),
        pytest.param(
            {"results": {}}, "the answer isn't an object holding a results list", id="results-dict"
        ),
        pytest.param([], "the answer isn't an object holding a results list", id="list"),
        pytest.param("x", "the answer isn't an object holding a results list", id="string"),
    ],
)
def test_an_answer_without_one_item_for_the_account_raises(
    client: Client, http: HttpMock, body: Any, detail: str
):
    payload = body() if callable(body) else body
    answer_listing(http, accounts())
    answer(http, payload)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.load_unified_account()

    assert str(raised.value) == f"unexpected answer: GET {UNIFIED}: {detail}; {ANSWER_CLAUSE}"
    assert raised.value.body == payload
    assert raised.value.url == UNIFIED
    assert_names_no_account(raised.value)
    assert sent(http) == [LISTING_REQUEST, UNIFIED_REQUEST]


def test_two_items_for_a_lettered_account_in_either_case_raise(client: Client, http: HttpMock):
    first, second = unified_items()
    answer_listing(http, lettered())
    answer(
        http,
        {
            "results": [
                first,
                edited(second, account_number=LETTERED),
                edited(unified_items()[1], account_number=LETTERED_LOWER),
            ]
        },
    )

    with pytest.raises(UnexpectedResponseError, match="holds several items") as raised:
        client.load_unified_account(account_number=LETTERED)

    assert_names_no_account(raised.value)


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        pytest.param("x", "UnifiedAccount: expected a JSON object", id="not-an-object"),
        pytest.param(
            edited(unified_items()[1], account_number=12345),
            "UnifiedAccount.account_number: expected a string",
            id="number-not-text",
        ),
    ],
)
def test_an_item_whose_number_cant_be_read_raises_even_beside_the_asked_one(
    client: Client, http: HttpMock, entry: object, message: str
):
    answer_listing(http, accounts())
    answer(http, {"results": [unified_items()[0], entry]})

    with pytest.raises(UnreadableFieldError) as raised:
        client.load_unified_account()

    assert str(raised.value).startswith(message)
    assert sent(http) == [LISTING_REQUEST, UNIFIED_REQUEST]


def test_an_item_with_no_number_is_another_accounts(client: Client, http: HttpMock):
    first, second = unified_items()
    answer_listing(http, accounts())
    answer(http, {"results": [edited(second, account_number=None), first]})

    account = client.load_unified_account()

    assert account.account_number == FIRST
