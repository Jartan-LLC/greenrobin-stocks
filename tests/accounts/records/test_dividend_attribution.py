"""A dividend that can't be told to be of an account is an answer the call can't use.

Its ``account`` absent, null, empty or not an account URL raises ``UnexpectedResponseError``
with the entry as ``body``, as a position or a lot naming no account does; an ``account`` that
isn't text, and an entry that isn't a JSON object, can't be read and keep
``UnreadableFieldError``. Every case runs on ``Client`` and ``AsyncClient`` through each of the
four methods that read dividends, and asserts the requests sent: none after the dividends read.
"""

from collections.abc import Callable
from typing import Any

import pytest

from greenrobin_stocks import (
    AsyncClient,
    Client,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from tests.accounts.holdings import support as holdings
from tests.accounts.records.support import (
    DIVIDENDS,
    FIRST,
    LISTING_REQUEST,
    PORTFOLIOS,
    SECOND,
    accounts,
    answer_listing,
    answer_pages,
    default_last,
    dividends,
    dividends_request,
    get,
    portfolio,
    sent,
)
from tests.conftest import HttpMock
from tests.docstring_raises import raised
from tests.support import ANSWER_CLAUSE, REMOVED, edited

pytestmark = pytest.mark.unit

UNATTRIBUTED = (
    "unexpected answer: GET https://api.robinhood.com/dividends/: a dividend's account isn't an "
    "account URL"
)
OTHER_PATH = "https://api.robinhood.com/x/1/"
ACCOUNTS = [
    pytest.param(REMOVED, id="absent"),
    pytest.param(None, id="null"),
    pytest.param("", id="empty"),
    pytest.param(OTHER_PATH, id="other-path"),
]
KEPT = [
    pytest.param(
        lambda: edited(dividends()[1], account=5),
        "Dividend.account: expected a string",
        id="number",
    ),
    pytest.param(list, "Dividend: expected a JSON object", id="not-an-object"),
]

# Each method's call, how its answers are registered around the dividends page given, and the
# requests it sends up to and including that page.
Answer = Callable[[HttpMock, list[Any]], list[Any]]


def read_dividends(read: str) -> Callable[[Client], object]:
    return lambda client: getattr(client, read)(account_number=[FIRST, SECOND])


def summarize(client: Client) -> object:
    return client.build_account_summary()


def build_holdings_with_dividends(client: Client) -> object:
    return client.build_holdings(with_dividends=True)


def answer_two_accounts(http: HttpMock, page: list[Any]) -> list[Any]:
    """``FIRST``'s dividends on ``page``, then ``SECOND``'s, which the read never reaches."""
    answer_listing(http, accounts())
    answer_pages(http, DIVIDENDS, page, account_numbers=FIRST)
    answer_pages(http, DIVIDENDS, [], account_numbers=SECOND)
    return [LISTING_REQUEST, dividends_request(FIRST)]


def answer_summary(http: HttpMock, page: list[Any]) -> list[Any]:
    answer_listing(http, default_last())
    http.get(f"{PORTFOLIOS}{FIRST}/", json=portfolio(FIRST))
    answer_pages(http, DIVIDENDS, page, account_numbers=FIRST)
    return [LISTING_REQUEST, get(f"{PORTFOLIOS}{FIRST}/"), dividends_request(FIRST)]


def answer_holdings(http: HttpMock, page: list[Any]) -> list[Any]:
    record = holdings.by_state("active")[0]
    holdings.answer_listing(http, holdings.accounts())
    holdings.answer_account(http, holdings.A, [record])
    holdings.answer_dividends(http, holdings.A, page)
    return [
        holdings.LISTING,
        *holdings.positions_reads(holdings.A),
        holdings.portfolio_read(holdings.A),
        *holdings.market_reads([record]),
        holdings.dividends_read(holdings.A),
    ]


def of_first(entry: dict[str, Any]) -> dict[str, Any]:
    return entry


def of_holdings_account(entry: dict[str, Any]) -> dict[str, Any]:
    """``entry`` moved to the holdings account, so only its ``account`` decides it."""
    return edited(entry, account=holdings.account_url(holdings.A))


METHODS = [
    pytest.param(
        read_dividends("get_dividends"), answer_two_accounts, of_first, id="get_dividends"
    ),
    pytest.param(
        read_dividends("get_total_dividends"),
        answer_two_accounts,
        of_first,
        id="get_total_dividends",
    ),
    pytest.param(
        summarize,
        answer_summary,
        of_first,
        id="build_account_summary",
    ),
    pytest.param(
        build_holdings_with_dividends,
        answer_holdings,
        of_holdings_account,
        id="build_holdings",
    ),
]


@pytest.mark.parametrize(("call", "answer", "owned"), METHODS)
@pytest.mark.parametrize("account", ACCOUNTS)
def test_a_dividend_naming_no_account_is_an_unexpected_answer_and_nothing_follows(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    call: Callable[[Client], object],
    answer: Answer,
    owned: Callable[[dict[str, Any]], dict[str, Any]],
    account: object,
):
    # GIVEN the asked account's dividends, the second naming no account
    first, second, third = (owned(entry) for entry in dividends())
    stray = edited(second, account=account)
    expected = answer(http, [first, stray, third])

    # WHEN the method reads them THEN it refuses the answer, with the dividend as its body
    with pytest.raises(UnexpectedResponseError) as refused:
        call(client)

    error = refused.value
    assert str(error) == f"{UNATTRIBUTED}; {ANSWER_CLAUSE}"
    assert error.status is None
    assert error.body == stray
    assert OTHER_PATH not in str(error)
    assert sent(http) == expected


@pytest.mark.parametrize(("call", "answer", "owned"), METHODS)
@pytest.mark.parametrize(("entry", "message"), KEPT)
def test_a_dividend_that_cant_be_read_keeps_its_unreadable_field_error(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    call: Callable[[Client], object],
    answer: Answer,
    owned: Callable[[dict[str, Any]], dict[str, Any]],
    entry: Callable[[], Any],
    message: str,
):
    # GIVEN the asked account's dividends, one whose account isn't text or that isn't an object
    first, _, third = (owned(entry) for entry in dividends())
    expected = answer(http, [first, entry(), third])

    # WHEN the method reads them THEN the value can't be read
    with pytest.raises(UnreadableFieldError) as unreadable:
        call(client)

    assert str(unreadable.value) == f"{message}; {ANSWER_CLAUSE}"
    assert sent(http) == expected


@pytest.mark.parametrize("cls", [Client, AsyncClient])
@pytest.mark.parametrize(
    "name", ["get_dividends", "get_total_dividends", "build_account_summary", "build_holdings"]
)
def test_each_methods_raises_names_both_classes(cls: type, name: str):
    assert {UnexpectedResponseError, UnreadableFieldError} <= raised(getattr(cls, name))
