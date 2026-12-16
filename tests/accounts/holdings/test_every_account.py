"""The holdings of every account in one call, each measured against its own account.

Every case runs on ``Client`` and ``AsyncClient`` through the harness and asserts the whole
list of requests sent.
"""

from decimal import Decimal

import pytest

from greenrobin_stocks import Client, StockHolding
from greenrobin_stocks._accounts._records import figures
from tests.accounts.holdings.support import (
    LISTING,
    A,
    B,
    C,
    Record,
    account,
    accounts,
    answer_fundamentals,
    answer_instruments,
    answer_listing,
    answer_portfolio,
    answer_positions,
    answer_quotes,
    assert_no_error_reply,
    by_state,
    marked,
    market_reads,
    portfolio,
    portfolio_read,
    positions,
    positions_reads,
    quote_for,
    records_for,
    sent,
)
from tests.conftest import HttpMock
from tests.support import edited

pytestmark = pytest.mark.unit

# The listing, three positions reads, two portfolios, instruments, quotes and fundamentals.
EVERY_ACCOUNT_REQUESTS = 9


def three_accounts(http: HttpMock, a_count: int, b_count: int) -> tuple[list[Record], list[Record]]:
    """``A`` holds ``a_count`` positions, ``B`` ``b_count``, one of them ``A``'s first stock; ``C`` none.

    Each account's positions are on one page. Returns the records of ``A``'s and ``B``'s.
    """
    records = records_for(a_count + b_count - 1)
    a_records = records[:a_count]
    b_records = [a_records[0], *records[a_count:]]
    answer_listing(http, accounts())
    answer_positions(http, A, positions(a_records, A))
    answer_positions(http, B, positions(b_records, B))
    answer_positions(http, C, [])
    answer_portfolio(http, A)
    answer_portfolio(http, B)
    every = [*a_records, *b_records]
    answer_instruments(http, every)
    answer_quotes(http, every)
    answer_fundamentals(http, every)
    return a_records, b_records


def expected_requests(a_records: list[Record], b_records: list[Record]) -> list[object]:
    return [
        LISTING,
        *positions_reads(A),
        *positions_reads(B),
        *positions_reads(C),
        portfolio_read(A),
        portfolio_read(B),
        *market_reads([*a_records, *b_records]),
    ]


# Per-account reads, then the batched reads shared by every account


def test_three_accounts_send_exactly_the_bounded_plan(client: Client, http: HttpMock):
    a_records, b_records = three_accounts(http, 20, 5)

    client.build_all_holdings()

    assert sent(http) == expected_requests(a_records, b_records)
    assert len(sent(http)) == EVERY_ACCOUNT_REQUESTS
    _, _, ids = sent(http)[6]
    assert len(ids["ids"].split(",")) == 24
    for _, _, query in sent(http)[7:]:
        symbols = query["symbols"].split(",")
        assert len(symbols) == len(set(symbols)) == 24
    assert_no_error_reply(http)


def test_twice_the_positions_send_the_same_number_of_requests(client: Client, http: HttpMock):
    a_records, b_records = three_accounts(http, 40, 10)

    client.build_all_holdings()

    assert sent(http) == expected_requests(a_records, b_records)
    assert len(sent(http)) == EVERY_ACCOUNT_REQUESTS
    assert_no_error_reply(http)


# A flat list, account by account, the shared stock once per account


def test_the_result_is_a_flat_list_account_by_account(client: Client, http: HttpMock):
    a_records, b_records = three_accounts(http, 20, 5)

    result = client.build_all_holdings()

    assert isinstance(result, list)
    assert all(isinstance(holding, StockHolding) for holding in result)
    assert [(holding.account_number, holding.id) for holding in result] == [
        *[(A, record["id"]) for record in a_records],
        *[(B, record["id"]) for record in b_records],
    ]
    shared = [holding for holding in result if holding.id == a_records[0]["id"]]
    assert [holding.account_number for holding in shared] == [A, B]
    assert all(holding.price is not None for holding in shared)


# Each percentage from its own account


def test_each_percentage_is_measured_against_its_own_account(client: Client, http: HttpMock):
    record = by_state("active")[0]
    quote = edited(
        quote_for(record),
        last_trade_price="5.00",
        last_extended_hours_trade_price=None,
        last_non_reg_trade_price=None,
    )
    first, second, third = accounts()
    answer_listing(
        http,
        [
            edited(first, cash="150.00", uncleared_deposits="50.00"),
            edited(second, cash="20.00", uncleared_deposits="0.00"),
            third,
        ],
    )
    answer_positions(http, A, positions([record], A))
    answer_positions(http, B, positions([record], B))
    answer_positions(http, C, [])
    answer_portfolio(http, A, portfolio(A, equity="1200.00", extended_hours_equity="1000.00"))
    answer_portfolio(http, B, portfolio(B, equity="420.00", extended_hours_equity=None))
    answer_instruments(http, [record])
    answer_quotes(http, [record], [quote])
    answer_fundamentals(http, [record])

    held_a, held_b = client.build_all_holdings()

    quantity, price = held_a.quantity, Decimal("5.00")
    assert held_b.quantity == quantity
    assert held_a.percentage == figures.percentage(
        quantity, price, Decimal("1200.00"), Decimal("200.00")
    )
    assert held_b.percentage == figures.percentage(
        quantity, price, Decimal("420.00"), Decimal("20.00")
    )
    assert held_a.percentage != held_b.percentage


# No default rule


@pytest.mark.parametrize(
    "markers", [(False, False, False), (True, True, False)], ids=["none", "two"]
)
def test_no_or_several_defaults_raise_nothing_and_cover_every_account(
    client: Client, http: HttpMock, markers: tuple[bool, ...]
):
    first, second, third = by_state("active")[:3]
    answer_listing(http, marked(*markers))
    answer_positions(http, A, positions([first], A))
    answer_positions(http, B, positions([second], B))
    answer_positions(http, C, positions([third], C))
    for number in (A, B, C):
        answer_portfolio(http, number)
    answer_instruments(http, [first, second, third])
    answer_quotes(http, [first, second, third])
    answer_fundamentals(http, [first, second, third])

    result = client.build_all_holdings()

    assert [holding.account_number for holding in result] == [A, B, C]


# Nothing held, nothing more sent


def test_an_empty_listing_gives_an_empty_list_after_the_listing_only(
    client: Client, http: HttpMock
):
    answer_listing(http, [])

    assert client.build_all_holdings(with_dividends=True) == []
    assert sent(http) == [LISTING]


def test_accounts_without_positions_give_an_empty_list_after_their_positions(
    client: Client, http: HttpMock
):
    answer_listing(http, accounts())
    for number in (A, B, C):
        answer_positions(http, number, [])

    assert client.build_all_holdings(with_dividends=True) == []
    assert sent(http) == [LISTING, *positions_reads(A), *positions_reads(B), *positions_reads(C)]


def test_a_deactivated_account_is_covered_like_any_other(client: Client, http: HttpMock):
    record = by_state("active")[0]
    answer_listing(http, [account(A), edited(account(B), deactivated=True)])
    answer_positions(http, A, [])
    answer_positions(http, B, positions([record], B))
    answer_portfolio(http, B)
    answer_instruments(http, [record])
    answer_quotes(http, [record])
    answer_fundamentals(http, [record])

    [holding] = client.build_all_holdings()

    assert holding.account_number == B
