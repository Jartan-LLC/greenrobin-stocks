"""Every request failure raises for the whole call, and the input guards' refusals.

A failure at any step reaches the caller as the request path's exception, with nothing
returned and no request after the failing one. Every case runs on both clients.
"""

from decimal import Decimal
from typing import Any

import httpx2
import pytest

from greenrobin_stocks import (
    Client,
    DefaultAccountError,
    RequestRefusedError,
    RequestTimeoutError,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._accounts._records import figures
from tests.accounts.holdings.support import (
    ACCOUNTS,
    DIVIDENDS,
    FUNDAMENTALS,
    INSTRUMENTS,
    LISTING,
    LISTING_QUERY,
    POSITIONS,
    QUOTES,
    A,
    B,
    C,
    account,
    account_url,
    accounts,
    answer_dividends,
    answer_fundamentals,
    answer_instruments,
    answer_listing,
    answer_market,
    answer_portfolio,
    answer_positions,
    answer_quotes,
    by_state,
    dividend,
    fundamentals_for,
    ids_query,
    link,
    marked,
    market_reads,
    page,
    portfolio,
    portfolio_read,
    portfolio_url,
    position,
    positions,
    positions_query,
    positions_reads,
    quote_for,
    sent,
    symbols_query,
)
from tests.conftest import HttpMock
from tests.request.leak_check import leak_check
from tests.support import ANSWER_CLAUSE, REMOVED, edited

pytestmark = pytest.mark.unit

RECORDS = [by_state("active")[0], by_state("unlisted")[0], by_state("inactive")[0]]
FAILURES = [
    pytest.param(
        {"status": 500, "json": {"detail": "server error"}}, RequestRefusedError, id="500"
    ),
    pytest.param({"status": 400, "json": {"detail": "bad request"}}, RequestRefusedError, id="400"),
    pytest.param({"body": httpx2.ReadTimeout("timed out")}, RequestTimeoutError, id="timeout"),
    pytest.param({"status": 200, "body": "not json"}, UnexpectedResponseError, id="malformed"),
]
# Each step of ``build_holdings(with_dividends=True)`` over ``RECORDS``, and its URL.
STEPS = {
    "listing": ACCOUNTS,
    "positions": POSITIONS,
    "positions page 2": POSITIONS,
    "portfolio": portfolio_url(A),
    "instruments": INSTRUMENTS,
    "quotes": QUOTES,
    "fundamentals": FUNDAMENTALS,
    "dividends": DIVIDENDS,
}


def answer_failing(http: HttpMock, failing: str, reply: dict[str, Any]) -> None:
    """Register every step's answer, the ``failing`` step's being ``reply``."""
    held = positions(RECORDS)
    query = positions_query(A)
    symbols = symbols_query(record["symbol"] for record in RECORDS[:2])
    answers: dict[str, tuple[str, dict[str, str], dict[str, Any]]] = {
        "listing": (ACCOUNTS, LISTING_QUERY, {"json": page(accounts())}),
        "positions": (POSITIONS, query, {"json": page(held[:2], link(POSITIONS, **query))}),
        "positions page 2": (POSITIONS, {**query, "cursor": "page2"}, {"json": page(held[2:])}),
        "portfolio": (portfolio_url(A), {}, {"json": portfolio(A)}),
        "instruments": (
            INSTRUMENTS,
            ids_query(record["id"] for record in RECORDS),
            {"json": page([*RECORDS[:2], None])},
        ),
        "quotes": (QUOTES, symbols, {"json": page([quote_for(record) for record in RECORDS[:2]])}),
        "fundamentals": (
            FUNDAMENTALS,
            symbols,
            {"json": page([fundamentals_for(record) for record in RECORDS[:2]])},
        ),
        "dividends": (DIVIDENDS, {"account_numbers": A}, {"json": page([])}),
    }
    for step, (url, step_query, answer) in answers.items():
        http.get(url, query=step_query, **(reply if step == failing else answer))


# A failure at each step raises, returns nothing, and is the last request


@pytest.mark.parametrize(("reply", "error"), FAILURES)
@pytest.mark.parametrize("step", list(STEPS))
def test_a_failure_at_each_step_raises_with_nothing_after(
    client: Client, http: HttpMock, step: str, reply: dict[str, Any], error: type[Exception]
):
    answer_failing(http, step, reply)

    with pytest.raises(error):
        client.build_holdings(with_dividends=True)

    assert sent(http)[-1][1] == STEPS[step]
    assert len(sent(http)) == list(STEPS).index(step) + 1


@pytest.mark.parametrize(("reply", "error"), FAILURES)
def test_a_failed_listing_read_with_a_number_raises_with_nothing_after(
    client: Client, http: HttpMock, reply: dict[str, Any], error: type[Exception]
):
    http.get(ACCOUNTS, query=LISTING_QUERY, **reply)

    with pytest.raises(error):
        client.build_holdings(account_number=A)

    assert sent(http) == [LISTING]


def test_an_unlisted_number_raises_value_error_after_the_listing_only(
    client: Client, http: HttpMock
):
    answer_listing(http, accounts())

    with pytest.raises(ValueError, match=r"^account_number isn't one of the accounts") as raised:
        client.build_holdings(account_number="900000009")

    assert "900000009" not in str(raised.value)
    assert sent(http) == [LISTING]


def test_a_quotes_answer_of_another_length_raises_and_is_not_absorbed(
    client: Client, http: HttpMock
):
    answer_listing(http, accounts())
    answer_positions(http, A, positions(RECORDS))
    answer_portfolio(http, A)
    answer_instruments(http, RECORDS)
    answer_quotes(http, RECORDS, [quote_for(RECORDS[0])])

    with pytest.raises(UnexpectedResponseError):
        client.build_holdings()

    assert sent(http)[-1][1] == QUOTES


# An undeterminable default, or a refused number


@pytest.mark.parametrize(
    "markers", [(False, False, False), (True, True, False)], ids=["none", "two"]
)
def test_an_undeterminable_default_raises_after_the_listing_only(
    client: Client, http: HttpMock, markers: tuple[bool, ...]
):
    answer_listing(http, marked(*markers))

    with pytest.raises(DefaultAccountError):
        client.build_holdings()

    assert sent(http) == [LISTING]


@pytest.mark.parametrize(
    ("value", "error"),
    [
        pytest.param("", ValueError, id="empty"),
        pytest.param("../orders", ValueError, id="path"),
        pytest.param("AB 12", ValueError, id="space"),
        pytest.param(12345, TypeError, id="int"),
    ],
)
def test_a_refused_number_raises_and_sends_nothing(
    client: Client, http: HttpMock, value: object, error: type[Exception]
):
    with pytest.raises(error, match="account_number"):
        client.build_holdings(account_number=value)  # pyright: ignore[reportArgumentType]

    assert http.calls == []


@pytest.mark.parametrize("method", ["build_holdings", "build_all_holdings"])
@pytest.mark.parametrize(
    ("value", "type_name"),
    [
        pytest.param("false", "str", id="str"),
        pytest.param(0, "int", id="zero"),
        pytest.param(1, "int", id="one"),
        pytest.param(None, "NoneType", id="none"),
    ],
)
def test_a_with_dividends_that_isnt_a_bool_is_refused_before_any_request(
    client: Client, http: HttpMock, method: str, value: object, type_name: str
):
    with pytest.raises(TypeError, match=rf"^with_dividends must be a bool, not {type_name}$"):
        getattr(client, method)(with_dividends=value)

    assert http.calls == []


# The default is resolved once; every figure is that account's


def test_a_marker_moved_mid_call_changes_nothing_the_call_uses(client: Client, http: HttpMock):
    record = by_state("active")[0]
    answer_listing(http, accounts())
    answer_listing(http, marked(False, True, False))
    answer_positions(http, A, positions([record], A))
    answer_portfolio(http, A, portfolio(A, equity="1000.00", extended_hours_equity=None))
    answer_instruments(http, [record])
    answer_quotes(http, [record])
    answer_fundamentals(http, [record])
    answer_dividends(http, A, [dividend(record, A, amount="0.10")])

    [holding] = client.build_holdings(with_dividends=True).values()

    assert [request for request in sent(http) if request[1] == ACCOUNTS] == [LISTING]
    assert positions_reads(A)[0] in sent(http)
    assert ("GET", portfolio_url(A), {}) in sent(http)
    assert holding.account_number == A
    first = account(A)
    expected = figures.percentage(
        holding.quantity,
        holding.price,
        Decimal("1000.00"),
        Decimal(first["cash"]) + Decimal(first["uncleared_deposits"]),
    )
    assert expected is not None
    assert holding.percentage == expected
    assert holding.amount_paid_to_date == Decimal("0.10")


# A failed positions or portfolio read of one account raises for every account


@pytest.mark.parametrize("failing", ["positions", "portfolio"])
def test_a_failed_read_of_one_account_raises_for_the_whole_call(
    client: Client, http: HttpMock, failing: str
):
    record = by_state("active")[0]
    answer_listing(http, accounts())
    answer_positions(http, A, positions([record], A))
    if failing == "positions":
        http.get(POSITIONS, query=positions_query(B), status=500, json={})
    else:
        answer_positions(http, B, [])
        answer_positions(http, C, [])
        http.get(portfolio_url(A), query={}, status=500, json={})

    with pytest.raises(RequestRefusedError):
        client.build_all_holdings()

    assert sent(http)[-1][1] == (POSITIONS if failing == "positions" else portfolio_url(A))


# The two input guards


def test_a_listed_account_without_a_number_raises_before_its_positions_read(
    client: Client, http: HttpMock
):
    first, second, third = accounts()
    answer_listing(http, [first, edited(second, account_number=None), third])
    answer_positions(http, A, positions([by_state("active")[0]], A))

    with pytest.raises(UnreadableFieldError) as raised:
        client.build_all_holdings()

    assert str(raised.value) == f"Account.account_number: expected a string; {ANSWER_CLAUSE}"
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert sent(http) == [LISTING, *positions_reads(A)]


# Strings a listing could hold for an account's number, each failing the account-number rule.
UNUSABLE_LISTED_NUMBERS = [
    pytest.param("800000001?x=1", id="query"),
    pytest.param("../orders", id="path"),
    pytest.param("AB 12", id="space"),
]
UNUSABLE_LISTED_NUMBER = (
    f"Account.account_number: expected a string of ASCII letters and digits; {ANSWER_CLAUSE}"
)


@pytest.mark.parametrize("number", UNUSABLE_LISTED_NUMBERS)
def test_a_default_number_failing_the_rule_raises_before_any_further_request(
    client: Client, http: HttpMock, number: str
):
    first, second, third = accounts()
    answer_listing(http, [edited(first, account_number=number), second, third])

    with pytest.raises(UnreadableFieldError) as raised:
        client.build_holdings()

    assert str(raised.value) == UNUSABLE_LISTED_NUMBER
    assert raised.value.__context__ is None
    assert sent(http) == [LISTING]


@pytest.mark.parametrize("number", UNUSABLE_LISTED_NUMBERS)
def test_a_listed_number_failing_the_rule_raises_before_its_positions_read(
    client: Client, http: HttpMock, number: str
):
    first, second, third = accounts()
    answer_listing(http, [first, edited(second, account_number=number), third])
    answer_positions(http, A, positions([by_state("active")[0]], A))

    with pytest.raises(UnreadableFieldError) as raised:
        client.build_all_holdings()

    assert str(raised.value) == UNUSABLE_LISTED_NUMBER
    assert raised.value.__context__ is None
    assert sent(http) == [LISTING, *positions_reads(A)]


@pytest.mark.parametrize("method", ["build_holdings", "build_all_holdings"])
def test_a_position_without_an_instrument_id_raises_before_any_further_request(
    client: Client, http: HttpMock, method: str
):
    record = by_state("active")[0]
    answer_listing(http, accounts())
    answer_positions(http, A, [position(record, A, instrument_id=None)])

    with pytest.raises(UnreadableFieldError) as raised:
        getattr(client, method)()

    assert str(raised.value) == (
        f"StockPosition.instrument_id: expected a hyphenated UUID; {ANSWER_CLAUSE}"
    )
    assert raised.value.__context__ is None
    assert sent(http) == [LISTING, *positions_reads(A)]


# A position of an account not asked for, or naming none, raises


NOT_ASKED = (
    "unexpected answer: GET https://api.robinhood.com/positions/: a position names no account, or "
    f"an account not asked for; {ANSWER_CLAUSE}"
)


@pytest.mark.parametrize("method", ["build_holdings", "build_all_holdings"])
@pytest.mark.parametrize(
    "owner",
    [
        pytest.param(B, id="listed"),
        pytest.param("900000009", id="unlisted"),
        pytest.param(REMOVED, id="absent"),
        pytest.param(None, id="null"),
    ],
)
def test_a_position_of_another_account_or_naming_none_raises_before_any_further_request(
    client: Client, http: HttpMock, method: str, owner: object
):
    record = by_state("active")[0]
    stray = position(record, A, account_number=owner)
    answer_listing(http, accounts())
    answer_positions(http, A, [position(by_state("active")[1], A), stray])

    with pytest.raises(UnexpectedResponseError) as raised:
        getattr(client, method)()

    assert str(raised.value) == NOT_ASKED
    assert raised.value.status is None
    assert raised.value.body == stray
    assert sent(http) == [LISTING, *positions_reads(A)]


def test_a_position_spelling_the_number_in_another_letter_case_is_the_accounts(
    client: Client, http: HttpMock
):
    lettered = "5QR00001"
    record = by_state("active")[0]
    own = position(record, lettered, account_number=lettered.lower())
    answer_listing(http, [edited(accounts()[0], account_number=lettered), *accounts()[1:]])
    answer_positions(http, lettered, [own])
    answer_portfolio(http, lettered)
    answer_market(http, [record])

    result = client.build_holdings()

    assert list(result) == [record["symbol"]]
    assert sent(http) == [
        LISTING,
        *positions_reads(lettered),
        portfolio_read(lettered),
        *market_reads([record]),
    ]


def test_a_position_of_the_account_listed_in_the_other_letter_case_raises(
    client: Client, http: HttpMock
):
    lettered = "5QR00001"
    first, second, third = accounts()
    stray = position(by_state("active")[0], lettered, account_number=lettered.lower())
    listing = [
        edited(first, account_number=lettered),
        second,
        edited(third, account_number=lettered.lower()),
    ]
    answer_listing(http, listing)
    answer_positions(http, lettered, [stray])

    with pytest.raises(UnexpectedResponseError) as raised:
        client.build_holdings()

    assert str(raised.value) == NOT_ASKED
    assert raised.value.body == stray
    assert sent(http) == [LISTING, *positions_reads(lettered)]


# The URL's account number is masked, as every error masks it.
PORTFOLIO_NOT_ASKED = (
    "unexpected answer: GET https://api.robinhood.com/portfolios/{id}/: the portfolio names no "
    f"account, or an account not asked for; {ANSWER_CLAUSE}"
)


@pytest.mark.parametrize(
    "owner",
    [
        pytest.param(account_url(B), id="listed"),
        pytest.param(account_url("900000009"), id="unlisted"),
        pytest.param(REMOVED, id="absent"),
        pytest.param(None, id="null"),
    ],
)
def test_a_portfolio_of_another_account_or_naming_none_raises_before_any_further_request(
    client: Client, http: HttpMock, owner: object
):
    record = by_state("active")[0]
    stray = portfolio(A, account=owner)
    answer_listing(http, accounts())
    answer_positions(http, A, [position(record, A)])
    answer_portfolio(http, A, stray)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.build_holdings()

    assert str(raised.value) == PORTFOLIO_NOT_ASKED
    assert raised.value.status is None
    assert raised.value.body == stray
    assert sent(http) == [LISTING, *positions_reads(A), portfolio_read(A)]


def test_a_later_accounts_portfolio_naming_an_earlier_account_raises_for_every_account(
    client: Client, http: HttpMock
):
    first, second = by_state("active")[:2]
    stray = portfolio(A)
    answer_listing(http, accounts())
    answer_positions(http, A, [position(first, A)])
    answer_positions(http, B, [position(second, B)])
    answer_positions(http, C, [])
    answer_portfolio(http, A)
    answer_portfolio(http, B, stray)

    with pytest.raises(UnexpectedResponseError) as raised:
        client.build_all_holdings()

    assert str(raised.value) == PORTFOLIO_NOT_ASKED
    assert raised.value.body == stray
    assert sent(http) == [
        LISTING,
        *positions_reads(A),
        *positions_reads(B),
        *positions_reads(C),
        portfolio_read(A),
        portfolio_read(B),
    ]


# The guards' messages carry no account number


def test_the_number_guard_leaks_no_account_number(client: Client, http: HttpMock):
    first, second, third = accounts()
    answer_listing(http, [first, edited(second, account_number=None), third])
    answer_positions(http, A, positions([by_state("active")[0]], A))

    with pytest.raises(UnreadableFieldError), leak_check(A, C):
        client.build_all_holdings()

    assert sent(http) == [LISTING, *positions_reads(A)]
