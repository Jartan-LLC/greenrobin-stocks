"""Each account's dividends read once, filtered to it; each holding's figures from its own.

Every case runs on both clients through the harness.
"""

from decimal import Decimal

import pytest

from greenrobin_stocks import (
    Client,
    Dividend,
    StockHolding,
    UnexpectedResponseError,
    UnreadableFieldError,
)
from greenrobin_stocks._accounts._records import summarize_dividends
from greenrobin_stocks._models.base import build
from tests.accounts.holdings.support import (
    LISTING,
    A,
    B,
    C,
    Record,
    accounts,
    answer_account,
    answer_dividends,
    answer_fundamentals,
    answer_instruments,
    answer_listing,
    answer_portfolio,
    answer_positions,
    answer_quotes,
    by_state,
    dividend,
    dividends_read,
    market_reads,
    portfolio_read,
    positions,
    positions_reads,
    sent,
)
from tests.conftest import HttpMock
from tests.support import ANSWER_CLAUSE, edited

pytestmark = pytest.mark.unit

FIGURES = ("dividend_rate", "first_dividend_amount", "amount_paid_to_date")
NOT_ASKED = (
    "unexpected answer: GET https://api.robinhood.com/dividends/: a dividend is of an account "
    "not asked for, or names none"
)


def figures_of(holding: StockHolding) -> tuple[Decimal | None, ...]:
    return tuple(getattr(holding, name) for name in FIGURES)


def summary_of(record: Record, entries: list[Record]) -> tuple[Decimal | None, ...]:
    summary = summarize_dividends(record["url"], [build(Dividend, entry) for entry in entries])
    assert summary is not None
    return (summary.dividend_rate, summary.first_dividend_amount, summary.amount_paid_to_date)


# One dividends read, after the fundamentals, no request per position


def test_with_dividends_reads_the_accounts_dividends_once_after_the_fundamentals(
    client: Client, http: HttpMock
):
    records = by_state("active")[:5]
    answer_listing(http, accounts())
    answer_account(http, A, records)
    answer_dividends(http, A, [])

    client.build_holdings(with_dividends=True)

    assert sent(http) == [
        LISTING,
        *positions_reads(A),
        portfolio_read(A),
        *market_reads(records),
        dividends_read(A),
    ]


# The account's own dividends, an inactive holding's included


def test_each_holding_carries_its_accounts_dividend_figures(client: Client, http: HttpMock):
    first, second, third = by_state("active")[:3]
    inactive = by_state("inactive")[0]
    records = [first, second, third, inactive]
    own = [
        dividend(first, A, amount="0.10", rate="0.05"),
        dividend(first, A, amount="0.25", rate="0.06"),
        dividend(inactive, A, amount="1.50", rate="0.75"),
    ]
    answer_listing(http, accounts())
    answer_account(http, A, records)
    answer_dividends(http, A, own)

    result = client.build_holdings(with_dividends=True)

    assert figures_of(result[first["symbol"]]) == summary_of(first, own)
    assert figures_of(result[first["symbol"]]) == (
        Decimal("0.05"),
        Decimal("0.10"),
        Decimal("0.35"),
    )
    assert figures_of(result[inactive["symbol"]]) == (
        Decimal("0.75"),
        Decimal("1.50"),
        Decimal("1.50"),
    )
    assert figures_of(result[second["symbol"]]) == (None, None, None)
    assert figures_of(result[third["symbol"]]) == (None, None, None)


@pytest.mark.parametrize("owner", [B, "900000009"], ids=["listed", "unlisted"])
@pytest.mark.parametrize("fields", [{}, {"amount": "abc"}], ids=["readable", "unreadable"])
def test_another_accounts_dividend_raises_and_is_never_dropped(
    client: Client, http: HttpMock, owner: str, fields: dict[str, str]
):
    record = by_state("active")[0]
    stray = {**dividend(record, owner), **fields}
    answer_listing(http, accounts())
    answer_account(http, A, [record])
    answer_dividends(http, A, [dividend(record, A), stray])

    with pytest.raises(UnexpectedResponseError) as raised:
        client.build_holdings(with_dividends=True)

    assert str(raised.value) == f"{NOT_ASKED}; {ANSWER_CLAUSE}"
    assert raised.value.body == stray
    assert sent(http)[-1] == dividends_read(A)


def test_a_dividend_spelling_the_number_in_another_letter_case_counts_as_the_accounts(
    client: Client, http: HttpMock
):
    lettered = "5QR00001"
    record = by_state("active")[0]
    own = [dividend(record, lettered.lower(), amount="0.25", rate="0.06")]
    answer_listing(http, [edited(accounts()[0], account_number=lettered), *accounts()[1:]])
    answer_account(http, lettered, [record])
    answer_dividends(http, lettered, own)

    result = client.build_holdings(with_dividends=True)

    assert figures_of(result[record["symbol"]]) == (
        Decimal("0.06"),
        Decimal("0.25"),
        Decimal("0.25"),
    )
    assert sent(http) == [
        LISTING,
        *positions_reads(lettered),
        portfolio_read(lettered),
        *market_reads([record]),
        dividends_read(lettered),
    ]


@pytest.mark.parametrize(
    ("owner", "fields", "error", "expected"),
    [
        pytest.param(
            A,
            {"amount": "abc"},
            UnreadableFieldError,
            "Dividend.amount: expected a decimal number",
            id="own",
        ),
        pytest.param(
            B,
            {"account": None},
            UnexpectedResponseError,
            "unexpected answer: GET https://api.robinhood.com/dividends/: a dividend's account "
            "isn't an account URL",
            id="unattributable",
        ),
    ],
)
def test_an_own_or_unattributable_unreadable_dividend_raises(  # noqa: PLR0913, PLR0917 -- pytest fixtures and parameters
    client: Client,
    http: HttpMock,
    owner: str,
    fields: dict[str, object],
    error: type[Exception],
    expected: str,
):
    record = by_state("active")[0]
    answer_listing(http, accounts())
    answer_account(http, A, [record])
    answer_dividends(http, A, [{**dividend(record, owner), **fields}])

    with pytest.raises(error) as raised:
        client.build_holdings(with_dividends=True)

    assert str(raised.value) == f"{expected}; {ANSWER_CLAUSE}"


def test_without_with_dividends_no_holding_carries_dividend_figures(client: Client, http: HttpMock):
    records = by_state("active")[:2]
    answer_listing(http, accounts())
    answer_account(http, A, records)

    result = client.build_holdings()

    assert dividends_read(A) not in sent(http)
    for holding in result.values():
        assert figures_of(holding) == (None, None, None)


# One filtered read per account holding a position, each account's own figures


def test_every_accounts_holdings_read_each_accounts_dividends_once_each_its_own(
    client: Client, http: HttpMock
):
    shared = by_state("active")[0]
    a_dividends = [dividend(shared, A, amount="0.10", rate="0.05")]
    b_dividends = [dividend(shared, B, amount="2.00", rate="1.00")]
    answer_listing(http, accounts())
    answer_positions(http, A, positions([shared], A))
    answer_positions(http, B, positions([shared], B))
    answer_positions(http, C, [])
    answer_portfolio(http, A)
    answer_portfolio(http, B)
    answer_instruments(http, [shared])
    answer_quotes(http, [shared])
    answer_fundamentals(http, [shared])
    answer_dividends(http, A, a_dividends)
    answer_dividends(http, B, b_dividends)

    held_a, held_b = client.build_all_holdings(with_dividends=True)

    assert sent(http)[-2:] == [dividends_read(A), dividends_read(B)]
    assert dividends_read(C) not in sent(http)
    assert (held_a.account_number, held_b.account_number) == (A, B)
    assert figures_of(held_a) == summary_of(shared, a_dividends)
    assert figures_of(held_b) == summary_of(shared, b_dividends)
    assert figures_of(held_a) != figures_of(held_b)


@pytest.mark.parametrize("owner", [B, C], ids=["placed", "not-placed"])
def test_a_dividend_read_for_one_account_of_another_raises_for_every_account(
    client: Client, http: HttpMock, owner: str
):
    shared = by_state("active")[0]
    stray = dividend(shared, owner)
    answer_listing(http, accounts())
    answer_positions(http, A, positions([shared], A))
    answer_positions(http, B, positions([shared], B))
    answer_positions(http, C, [])
    answer_portfolio(http, A)
    answer_portfolio(http, B)
    answer_instruments(http, [shared])
    answer_quotes(http, [shared])
    answer_fundamentals(http, [shared])
    answer_dividends(http, A, [stray])
    answer_dividends(http, B, [])

    with pytest.raises(UnexpectedResponseError) as raised:
        client.build_all_holdings(with_dividends=True)

    assert str(raised.value) == f"{NOT_ASKED}; {ANSWER_CLAUSE}"
    assert raised.value.body == stray
    assert sent(http)[-1] == dividends_read(A)
