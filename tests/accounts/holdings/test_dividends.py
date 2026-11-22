"""Dividends read once per call, each holding's figures from its own account's dividends.

Every case runs on both clients through the harness.
"""

from decimal import Decimal

import pytest

from greenrobin_stocks import Client, Dividend, Holding, UnreadableFieldError
from greenrobin_stocks._accounts._records import summarize_dividends
from greenrobin_stocks._models.base import build
from tests.accounts.holdings.support import (
    DIVIDENDS_READ,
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
    market_reads,
    portfolio_read,
    positions,
    positions_reads,
    sent,
)
from tests.conftest import HttpMock

pytestmark = pytest.mark.unit

FIGURES = ("dividend_rate", "total_dividend", "amount_paid_to_date")


def figures_of(holding: Holding) -> tuple[Decimal | None, ...]:
    return tuple(getattr(holding, name) for name in FIGURES)


def summary_of(record: Record, entries: list[Record]) -> tuple[Decimal | None, ...]:
    summary = summarize_dividends(record["url"], [build(Dividend, entry) for entry in entries])
    assert summary is not None
    return (summary.dividend_rate, summary.total_dividend, summary.amount_paid_to_date)


# One dividends read, after the fundamentals, no request per position


def test_with_dividends_reads_the_dividends_once_after_the_fundamentals(
    client: Client, http: HttpMock
):
    records = by_state("active")[:5]
    answer_listing(http, accounts())
    answer_account(http, A, records)
    answer_dividends(http, [])

    client.build_holdings(with_dividends=True)

    assert sent(http) == [
        LISTING,
        *positions_reads(A),
        portfolio_read(A),
        *market_reads(records),
        DIVIDENDS_READ,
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
    other = [dividend(first, B, amount="9.00", rate="4.50"), dividend(second, B, amount="3.00")]
    answer_listing(http, accounts())
    answer_account(http, A, records)
    answer_dividends(http, [*other[:1], *own, *other[1:]])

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


def test_another_accounts_unreadable_dividend_is_left_out(client: Client, http: HttpMock):
    record = by_state("active")[0]
    own = [dividend(record, A, amount="0.10", rate="0.05")]
    answer_listing(http, accounts())
    answer_account(http, A, [record])
    answer_dividends(http, [dividend(record, B, amount="abc"), *own])

    result = client.build_holdings(with_dividends=True)

    assert figures_of(result[record["symbol"]]) == summary_of(record, own)


@pytest.mark.parametrize(
    ("owner", "fields", "expected"),
    [
        pytest.param(A, {"amount": "abc"}, "Dividend.amount: expected a decimal number", id="own"),
        pytest.param(
            B, {"account": None}, "Dividend.account: expected an account URL", id="unattributable"
        ),
    ],
)
def test_an_own_or_unattributable_unreadable_dividend_raises(
    client: Client, http: HttpMock, owner: str, fields: dict[str, object], expected: str
):
    record = by_state("active")[0]
    answer_listing(http, accounts())
    answer_account(http, A, [record])
    answer_dividends(http, [{**dividend(record, owner), **fields}])

    with pytest.raises(UnreadableFieldError) as raised:
        client.build_holdings(with_dividends=True)

    assert str(raised.value) == expected


def test_without_with_dividends_no_holding_carries_dividend_figures(client: Client, http: HttpMock):
    records = by_state("active")[:2]
    answer_listing(http, accounts())
    answer_account(http, A, records)

    result = client.build_holdings()

    assert DIVIDENDS_READ not in sent(http)
    for holding in result.values():
        assert figures_of(holding) == (None, None, None)


# One read for the whole call, each account's own figures


def test_every_accounts_holdings_read_the_dividends_once_each_its_own(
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
    answer_dividends(http, [*a_dividends, *b_dividends])

    held_a, held_b = client.build_all_holdings(with_dividends=True)

    assert sent(http).count(DIVIDENDS_READ) == 1
    assert sent(http)[-1] == DIVIDENDS_READ
    assert (held_a.account_number, held_b.account_number) == (A, B)
    assert figures_of(held_a) == summary_of(shared, a_dividends)
    assert figures_of(held_b) == summary_of(shared, b_dividends)
    assert figures_of(held_a) != figures_of(held_b)
